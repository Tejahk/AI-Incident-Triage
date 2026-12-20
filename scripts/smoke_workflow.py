"""Bounded loopback-only smoke and publishable snapshot from a fresh simulated stack."""
import argparse
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import time
from uuid import uuid4


def require(condition, stage):
    if not condition:
        raise RuntimeError(stage)


def credentials(path):
    values = dict(line.split("=", 1) for line in path.read_text().splitlines()
                  if line and not line.startswith("#"))
    keys = ("TELEMETRY_SIMULATED_TOKEN", "OPS_SIMULATED_TOKEN", "OPS_REAL_TOKEN")
    tokens = [values.get(k, "") for k in keys]
    require(values.get("AI_PROVIDER") == "mock" and values.get("AI_ALLOW_REAL") == "false"
            and not any(values.get(k) for k in ("AI_API_KEY", "AI_GEMINI_API_KEY", "TELEMETRY_REAL_TOKEN"))
            and len(set(tokens)) == 3 and all(len(t) >= 32 for t in tokens), "disposable mock-only configuration")
    return tokens


def wait_for(probe, stage):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        result = probe()
        if result is not None:
            return result
        time.sleep(.35)
    raise RuntimeError(stage)


def run(port, keys):
    collector, operator, other = keys

    def request(path, token=None, body=None, *, method=None, status=200):
        # No proxies, redirects, remote destinations or credential-bearing URLs.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        headers = {"Authorization": "Bearer " + token} if token else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            conn.request(method or ("POST" if body is not None else "GET"), path,
                         body=json.dumps(body) if body is not None else None, headers=headers)
            response = conn.getresponse()
            require(response.status == status, f"HTTP {response.status}, expected {status}")
            require(response.getheader("Cache-Control") == "no-store", "API cache boundary")
            raw = response.read(1024 * 1024 + 1)
            require(len(raw) <= 1024 * 1024, "bounded response")
            return json.loads(raw)
        finally:
            conn.close()

    ops = "/api/ops"
    ingest = "/api/telemetry/ingest"
    require(request("/api/health") == {"status": "ok", "database": "connected"}, "readiness")
    require(request(ops + "/session", operator) == {"origin": "simulated"}, "simulated operator")
    require(request(ops + "/session", other) == {"origin": "real"}, "temporary other-origin operator")
    request(ops + "/session", collector, status=401)
    request(ops + "/session", status=401)
    initial = request(ops + "/summary", operator)
    require(not any(initial["incidents"].values()) and not any(initial["telemetry_last_24h"].values())
            and not any(initial["detection"].values()), "fresh disposable simulated database")
    require(not request(ops + "/telemetry?limit=1", operator)["items"], "fresh telemetry")

    trace = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    log_text = "Simulated database connection timeout"
    events = [
        dict(kind="log", source="demo-database", severity="ERROR", message=log_text,
             attributes={"trace_id": trace}),
        dict(kind="trace", source="demo-application", status="error", operation="synthetic.request",
             duration_ms=1800, trace_id=trace, span_id=uuid4().hex[:16]),
        dict(kind="metric", source="demo-application", name="http.probe.duration", unit="ms",
             value=1800, attributes={"trace_id": trace}),
    ]
    fixture = {"events": [dict(event_id=str(uuid4()), timestamp=now, **e) for e in events]}
    request(ingest, operator, fixture, status=401)
    receipt = request(ingest + "/async", collector, fixture, status=202)
    require(receipt["origin"] == "simulated" and receipt["queued"] == 3
            and receipt["duplicates"] == 0 and len(receipt["job_ids"]) == 1, "durable receipt")
    job_path = "/api/telemetry/jobs/" + receipt["job_ids"][0]

    def materialized():
        job = request(job_path, collector)
        require(job["state"] != "dead", "job dead")
        return job if job["state"] == "completed" else None
    job = wait_for(materialized, "materialization timeout")
    require(job["events"] == 3, "job event reconciliation")
    replay = request(ingest, collector, fixture)
    require(replay == {"origin": "simulated", "inserted": 0, "duplicates": 3}, "deduplicated replay")
    rows = request(ops + "/telemetry?trace_id=" + trace, operator)["items"]
    require(len(rows) == 3 and {r["origin"] for r in rows} == {"simulated"} and
            {r["payload"]["event_id"] for r in rows} == {e["event_id"] for e in fixture["events"]},
            "persisted identity reconciliation")
    by_id = {e["event_id"]: e for e in fixture["events"]}
    require(all(r["kind"] == by_id[r["payload"]["event_id"]]["kind"] and
                r["source"] == by_id[r["payload"]["event_id"]]["source"] for r in rows),
            "synthetic fixture identity")
    ids = {r["id"] for r in rows}

    def correlated():
        incidents = request(ops + "/incidents", operator)["items"]
        match = next((r for r in incidents if r["correlation_key"] == "trace:" + trace), None)
        if not match:
            return None
        detail = request(ops + "/incidents/" + str(match["id"]), operator)
        if detail["evidence_count"] != 3:
            return None
        if request(ops + "/summary", operator)["detection"]["pending"]:
            return None
        return detail
    incident = wait_for(correlated, "detector timeout")
    base = ops + "/incidents/" + str(incident["id"])
    require(incident["status"] == "open" and incident["evidence_services"] == 2, "correlated incident")
    request(base, other, status=404)
    request(base + "/analyses", other, status=404)
    history = request(base + "/analyses", operator)
    require(history["enabled"] and history["configured_provider"] == "mock" and not history["items"],
            "mock analysis only")
    require(request(base + "/workflow", operator, {"action": "assign", "assignee": "Demo analyst"})["assignee"] == "Demo analyst", "assignment")
    require(request(base + "/workflow", operator, {"action": "start"})["status"] == "in_progress", "investigation")
    queued = request(base + "/analyses", operator, method="POST", status=202)

    def analyzed():
        row = next((r for r in request(base + "/analyses", operator)["items"] if r["id"] == queued["id"]), None)
        if not row or row["status"] in ("pending", "running"):
            return None
        require(row["status"] == "completed", "analysis completed")
        return row
    analysis = wait_for(analyzed, "analysis timeout")
    result = analysis["result"]
    require(analysis["inference_kind"] == "mock" and analysis["model"] == "deterministic-mock"
            and analysis["provider_attempts"] == 0
            and analysis["input_tokens"] is None and analysis["output_tokens"] is None
            and result["decision"] == "analyzed" and len(result["hypotheses"]) == 1
            and len(result["recommendations"]) == 1 and {r["event_id"] for r in analysis["evidence"]} == ids,
            "mock evidence contract")
    for item in result["hypotheses"] + result["recommendations"]:
        require(len(item["evidence_ids"]) == 2 and set(item["evidence_ids"]) <= ids, "citations")
    notes = "Automated smoke fixture acceptance only; independent human judgment not claimed."
    review_path = base + "/analyses/" + str(analysis["id"]) + "/review"
    request(review_path, other, {"decision": "accepted", "notes": notes}, status=404)
    reviewed = request(review_path, operator, {"decision": "accepted", "notes": notes})
    require(reviewed["review_status"] == "accepted" and reviewed["review_notes"] == notes
            and reviewed["reviewer"] == "operator:simulated", "review persisted")
    request(review_path, operator, {"decision": "accepted", "notes": notes}, status=409)
    require(request(base, operator)["status"] == "in_progress", "review does not resolve incident")
    resolution = "Synthetic investigation completed by automated smoke fixture; no recovery action executed."
    resolved = request(base + "/workflow", operator, {"action": "resolve", "resolution": resolution})
    timeline = request(base + "/timeline", operator)["items"]
    require(resolved["status"] == "resolved" and {t["event_pk"] for t in timeline if t["event_pk"]} == ids
            and {"assigned", "in_progress", "resolved"} <= {t["action"] for t in timeline}, "resolution audit")
    summary = request(ops + "/summary", operator)
    require(summary["incidents"] == {"open": 0, "in_progress": 0, "resolved": 1, "critical_active": 0}
            and summary["telemetry_last_24h"] == {"log": 1, "metric": 1, "trace": 1}
            and summary["detection"] == {"pending": 0, "dead": 0}, "final summary reconciliation")
    monitor = request("/api/telemetry/monitor", collector)
    require(monitor["completed_events"] == 3 and monitor["pending_jobs"] == monitor["dead_jobs"] == 0
            and monitor["global_outstanding"] == {"jobs": 0, "events": 0, "bytes": 0}, "queue reconciliation")

    # Publish only the known synthetic run, explicit fields, and validated mock result.
    # Never export a generic database dump, API headers, keys, raw attributes or source IDs.
    observations = {"log": log_text, "trace": "Synthetic request error, 1800 ms",
                    "metric": "Synthetic HTTP probe, 1800 ms"}
    snapshot = {
        "snapshot_version": 1, "origin": "simulated", "capture": "isolated automated HTTP smoke",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary, "receipt": {"accepted": receipt["queued"], "persisted": len(rows),
                                        "duplicate_replay": replay["duplicates"], "dead_jobs": monitor["dead_jobs"]},
        "incident": {"id": incident["id"], "title": incident["title"], "severity": incident["severity"],
                     "status": resolved["status"], "assignee": resolved["assignee"],
                     "evidence_services": incident["evidence_services"], "resolution": resolution},
        "evidence": [{"id": r["id"], "kind": r["kind"], "source": r["source"],
                      "observed_at": r["observed_at"], "observation": observations[r["kind"]]} for r in sorted(rows, key=lambda row: row["id"])],
        "timeline": [{"action": t["action"], "recorded_at": t["recorded_at"],
                      "event_id": t["event_pk"]} for t in reversed(timeline)],
        "analysis": {"id": analysis["id"], "inference_kind": analysis["inference_kind"],
                     "model": analysis["model"], "provider_attempts": analysis["provider_attempts"],
                     "latency_ms": analysis["latency_ms"], "result": result,
                     "review_status": reviewed["review_status"], "review_notes": notes},
    }
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirm-disposable", action="store_true")
    args = parser.parse_args()
    if not args.confirm_disposable or not 1024 <= args.port <= 65535 or args.output.exists():
        parser.error("Use a fresh isolated loopback stack, explicit confirmation, and an unused output path")
    try:
        snapshot = run(args.port, credentials(args.env_file))
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
            f.write("\n")
    except (RuntimeError, OSError, ValueError, KeyError, http.client.HTTPException):
        # Do not print request/response data, credentials or exception strings.
        parser.exit(1, "Smoke failed; inspect the isolated stack privately. No success claimed.\n")
    print("PASS: 3/3 accepted and persisted; replay deduplicated; incident correlated, mock analyzed, review and resolution recorded; no dead/pending jobs.")


if __name__ == "__main__":
    main()
