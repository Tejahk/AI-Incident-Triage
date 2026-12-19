"""Bounded database-only comparison; run against an isolated, disposable loopback DB.

Run from backend with PYTHONPATH=. using its virtual environment.
This drills 400 single-event admissions and then drains the backlog with two threads.
It does not measure HTTP or sustained producer/worker overlap.
"""
import json
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

from app.core.config import get_settings
from app.telemetry import queue, storage
from app.telemetry.models import Batch


def main():
    cfg = get_settings()
    if (os.getenv("CONFIRM_AUTHORIZED") != "YES" or cfg.db_host not in {"127.0.0.1", "localhost", "::1"}
            or cfg.ingest_rate_per_second < 500):
        raise SystemExit("Requires explicit authorization, isolated loopback test DB, and rate >= 500")
    if queue.monitor(cfg, "simulated")["global_outstanding"]["jobs"]:
        raise SystemExit("Test queue must be empty; never run against a live deployment")
    source = "diagnostics-" + uuid4().hex
    count = 400
    samples = {"admission": Counter(), "drain": Counter()}
    phase = "admission"
    stop = threading.Event()
    sampler_errors = []

    def sample():
        try:
            with storage.connect(cfg) as conn:
                conn.autocommit = True
                while not stop.is_set():
                    rows = conn.execute("""
                        SELECT wait_event, query FROM pg_stat_activity
                        WHERE datname=current_database() AND wait_event_type='Lock'
                          AND pid<>pg_backend_pid()
                    """).fetchall()
                    for wait, query in rows:
                        table = next((t for t in ("ingestion_rate", "ingestion_capacity",
                            "telemetry_identities", "ingestion_jobs", "telemetry_events")
                            if t in query), "other")
                        samples[phase][f"{table}:{wait}"] += 1
                    stop.wait(.01)
        except Exception as exc:
            sampler_errors.append(type(exc).__name__)

    def submit(_):
        batch = Batch.model_validate({"events": [{
            "kind": "log", "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": source, "event_id": str(uuid4()), "severity": "INFO",
            "message": "Simulated database profile",
        }]})
        queue.rate_limit(cfg, "simulated")
        return queue.enqueue(cfg, "simulated", batch)["queued"]

    def drain(_):
        n = 0
        while True:
            jobs = queue.process_batch(cfg) if hasattr(queue, "process_batch") else int(queue.process_one(cfg))
            if not jobs:
                return n
            n += jobs

    thread = threading.Thread(target=sample)
    thread.start()
    try:
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=16) as executor:
            accepted = sum(executor.map(submit, range(count)))
        admission_seconds = time.perf_counter() - start
        phase = "drain"
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=2) as executor:
            completed = sum(executor.map(drain, range(2)))
        drain_seconds = time.perf_counter() - start
    finally:
        stop.set()
        thread.join()
    if sampler_errors:
        raise RuntimeError("Lock sampler failed")
    with storage.connect(cfg) as conn:
        materialized = conn.execute("SELECT count(*) FROM telemetry_events WHERE origin='simulated' AND source=%s",
                                    (source,)).fetchone()[0]
    if not accepted == completed == materialized == count:
        raise RuntimeError("Reconciliation failed")
    # Support running this identical probe against the pre-optimization checkpoint.
    pool = [storage.pool_stats(cfg)] if hasattr(storage, "pool_stats") else [p.get_stats() for p in storage._pools.values()]
    print(json.dumps({
        "source": source, "jobs": count, "admission_seconds": admission_seconds,
        "admission_jobs_per_s": count/admission_seconds, "drain_seconds": drain_seconds,
        "drain_jobs_per_s": count/drain_seconds, "admission_lock_samples": dict(samples["admission"]),
        "drain_lock_samples": dict(samples["drain"]), "pool_stats": pool, "materialized": materialized,
    }))


if __name__ == "__main__":
    main()
