"""Bounded loopback HTTP diagnostic: 1,000 simulated requests at nominal 500/s.

Run with backend venv, PYTHONPATH=backend and dedicated local PostgreSQL settings.
Requires two API processes on 18000/18001 and two worker processes.
No external targets or retries; use only on disposable authorized infrastructure.
"""
import concurrent.futures
import http.client
import json
import os
import statistics
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

from app.core.config import get_settings
from app.telemetry.storage import connect

PORTS = (18000, 18001)
COUNT = 1000
RATE = 500
CLIENT_THREADS = 64


def main():
    cfg = get_settings()
    token = os.environ.get("TELEMETRY_SIMULATED_TOKEN", "")
    if (os.getenv("CONFIRM_AUTHORIZED") != "YES" or cfg.db_host not in {"localhost", "127.0.0.1", "::1"}
            or len(token) < 32):
        raise SystemExit("Explicit authorization, isolated loopback DB and simulated credential required")
    source = "concurrency-" + uuid4().hex
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    local = threading.local()
    samples = Counter()
    stop = threading.Event()
    sampler_errors = []

    def monitor(port):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", "/api/telemetry/monitor", headers=headers)
            res = conn.getresponse()
            body = json.loads(res.read())
            if res.status != 200 or body.get("origin") != "simulated":
                raise RuntimeError("Monitor/simulated credential preflight failed")
            return body
        finally:
            conn.close()

    before = [monitor(port) for port in PORTS]
    if any(x["global_outstanding"]["jobs"] for x in before):
        raise RuntimeError("Queue must be empty")

    def sample():
        try:
            with connect(cfg) as conn:
                conn.autocommit = True
                while not stop.is_set():
                    for wait, query in conn.execute("""
                        SELECT wait_event, query FROM pg_stat_activity
                        WHERE datname=current_database() AND wait_event_type='Lock'
                            AND pid<>pg_backend_pid()
                    """).fetchall():
                        table = next((t for t in ("admit_telemetry_batch", "ingestion_rate", "ingestion_capacity",
                            "telemetry_identities", "ingestion_jobs", "telemetry_events") if t in query), "other")
                        samples[f"{table}:{wait}"] += 1
                    stop.wait(.01)
        except Exception as exc:
            sampler_errors.append(type(exc).__name__)

    def send(i):
        port = PORTS[i % 2]
        if not hasattr(local, "connections"):
            local.connections = {}
        if port not in local.connections:
            local.connections[port] = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn = local.connections[port]
        started = time.perf_counter()
        body = json.dumps({"events": [{"event_id": str(uuid4()), "source": source,
            "timestamp": datetime.now(timezone.utc).isoformat(), "kind": "log",
            "severity": "INFO", "message": "Simulated concurrency profile"}]})
        conn.request("POST", "/api/telemetry/ingest/async", body, headers)
        res = conn.getresponse()
        data = res.read()
        if res.status == 202:
            receipt = json.loads(data)
            if receipt["origin"] != "simulated" or receipt["queued"] != 1:
                raise RuntimeError("Invalid receipt")
        return res.status, res.getheader("X-Ingest-Rejection", "unclassified"), (time.perf_counter()-started)*1000

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        start = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=CLIENT_THREADS) as pool:
            futures = []
            for i in range(COUNT):
                wait = start + i/RATE - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                futures.append(pool.submit(send, i))
            results = [f.result() for f in futures]
        elapsed = time.perf_counter()-start
    finally:
        stop.set()
        sampler.join()
    if sampler_errors:
        raise RuntimeError("Lock sampler failed")
    statuses = Counter(status for status, _, _ in results)
    reasons = Counter(reason for status, reason, _ in results if status in (429,503))
    latencies = [ms for _, _, ms in results]
    for _ in range(120):
        after = [monitor(port) for port in PORTS]
        if not after[0]["global_outstanding"]["jobs"]:
            break
        time.sleep(.25)
    else:
        raise RuntimeError("Drain did not complete")
    # Obtain a *fresh* SQL snapshot after observing empty outstanding capacity.
    with connect(cfg) as conn:
        reserved, materialized, dead, inconsistent = conn.execute("""
            SELECT count(*), count(e.id), count(*) FILTER (WHERE j.state='dead'),
                   count(*) FILTER (WHERE j.state='completed' AND e.id IS NULL)
            FROM telemetry_identities i LEFT JOIN telemetry_events e USING (origin,source,event_id)
            LEFT JOIN ingestion_jobs j ON j.id=i.job_id
            WHERE i.origin='simulated' AND i.source=%s
        """, (source,)).fetchone()
    if not reserved == materialized == statuses[202] or dead or inconsistent:
        raise RuntimeError(f"Reconciliation failed: source={source}, statuses={dict(statuses)}, reserved={reserved}, materialized={materialized}, dead={dead}, inconsistent={inconsistent}")
    pool_deltas = []
    for old, new in zip(before, after):
        a, b = old["api_process"]["pool"], new["api_process"]["pool"]
        pool_deltas.append({k: b.get(k,0)-a.get(k,0) for k in
                            ("requests_num","requests_queued","requests_wait_ms","requests_errors")})
    print(json.dumps({"source":source,"requests":COUNT,"nominal_rate":RATE,
        "elapsed_seconds":elapsed,"requests_per_second":COUNT/elapsed,"statuses":statuses,
        "rejections":reasons,"accepted_p95_ms":statistics.quantiles(
            [ms for status,_,ms in results if status==202],n=100,method="inclusive")[94] if statuses[202] >= 2 else None,
        "all_p95_ms":statistics.quantiles(latencies,n=100,method="inclusive")[94],
        "materialized":materialized,"reserved":reserved,"dead":dead,"inconsistent":inconsistent,"lock_samples":samples,
        "pool_deltas":pool_deltas,"outstanding":after[0]["global_outstanding"]}))


if __name__ == "__main__":
    main()
