"""Data minimization: no free-form telemetry, identifiers or operator notes leave storage."""
import re

from app.analysis.diagnostics import diagnostic_options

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
METRICS = {("memory.used", "percent"), ("disk.used", "percent"), ("http.probe.duration", "ms")}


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
    """Require at least one corroborated diagnostic lead, not merely anomalies."""
    return bool(diagnostic_options(evidence))
