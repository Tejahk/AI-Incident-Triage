"""Data minimization: no free-form telemetry, identifiers or operator notes leave storage."""
import json
import re

# Only server-controlled labels can be sent. Raw log text is never included.
SIGNALS = {
    "timeout": r"\b(?:timed?\s*out|timeout)\b",
    "connection_refused": r"\bconnection refused\b",
    "database": r"\b(?:database|postgres(?:ql)?|sql)\b",
    "memory_pressure": r"\b(?:out of memory|oom)\b",
    "disk_pressure": r"\b(?:disk full|no space left)\b",
    "upstream_error": r"\b(?:upstream|bad gateway|service unavailable)\b",
    "authentication_failure": r"\b(?:authentication failed|unauthorized|access denied)\b",
}
METRICS = {("disk.used", "percent"), ("http.probe.duration", "ms")}


def snapshot(rows):
    """Return at most 20 bounded, pseudonymized records with genuine event PKs."""
    services = {}
    result = []
    for row in rows[:20]:
        payload = row["payload"]
        service = payload.get("attributes", {}).get("service.name") or row["source"]
        alias = services.setdefault(service, f"service-{len(services)+1}")
        item = {"event_id": row["event_pk"], "service": alias, "kind": row["kind"]}
        if row["kind"] == "log":
            item["severity"] = payload["severity"]
            item["signals"] = [label for label, pattern in SIGNALS.items()
                               if re.search(pattern, payload["message"], re.IGNORECASE)]
        elif row["kind"] == "trace":
            item.update(status=payload["status"], duration_ms=payload["duration_ms"])
        elif (payload["name"], payload["unit"]) in METRICS:
            item.update(name=payload["name"], unit=payload["unit"], value=payload["value"])
        else:
            continue
        result.append(item)
    return result


def sufficient(evidence):
    """Require distinct observations and at least one meaningful anomaly.

    Repeated identical records do not by themselves establish a cause.
    """
    def signature(row):
        features = {k: v for k, v in row.items() if k != "event_id"}
        if "signals" in features:
            features["signals"] = sorted(set(features["signals"]))
        return json.dumps(features, sort_keys=True, separators=(",", ":"))
    distinct = {signature(row) for row in evidence}
    anomaly = any(
        (r["kind"] == "log" and r["severity"] in ("ERROR", "FATAL") and r["signals"])
        or (r["kind"] == "trace" and (r["status"] == "error" or r["duration_ms"] >= 1000))
        or (r.get("name") == "disk.used" and r["value"] >= 90)
        or (r.get("name") == "http.probe.duration" and r["value"] >= 1000)
        for r in evidence
    )
    return len(distinct) >= 2 and anomaly
