"""Conservative diagnostic leads from minimized, unordered observations.

A lead names an observed problem family, never a proven underlying cause.
The input has no timestamps, dependency topology or span relationships.
"""

POLICY_VERSION = "diagnostic-leads-v1"
UNCERTAINTY = (
    "High uncertainty: diagnostic indicators suggest possible contributors only. "
    "The snapshot establishes neither root cause, dependency links nor event ordering. "
    "Independent human verification is required."
)
ABSTENTION = "The available diagnostic observations do not support a responsible hypothesis."
INSUFFICIENT = (
    "Insufficient discriminating diagnostic evidence. Collect corroborating component "
    "or resource observations before proposing a root cause."
)

# Fixed, bounded diagnostic families and read-only verification steps.
FAMILIES = {
    "database": ("Possible database connectivity or latency degradation",
                 "Inspect database connectivity and latency measurements."),
    "disk": ("Possible storage capacity pressure",
             "Inspect storage utilization and capacity trends."),
    "memory": ("Possible memory pressure or exhaustion",
               "Inspect memory utilization and resource limits."),
    "upstream": ("Possible upstream availability degradation",
                 "Inspect dependency health and availability measurements."),
    "auth": ("Possible authentication or authorization failure",
             "Inspect access failure patterns and approved policy configuration."),
    "connection": ("Possible connection establishment failure",
                   "Inspect connectivity and service listening status."),
}


def families(row):
    if row["kind"] == "metric":
        if row.get("name") == "disk.used" and row.get("unit") == "percent" and row["value"] >= 90:
            return {"disk"}
        if row.get("name") == "memory.used" and row.get("unit") == "percent" and row["value"] >= 90:
            return {"memory"}
        return set()
    if row["kind"] != "log" or row["severity"] not in ("ERROR", "FATAL"):
        return set()
    signals = set(row["signals"])
    result = {family for signal, family in (
        ("disk_pressure", "disk"), ("memory_pressure", "memory"),
        ("upstream_error", "upstream"), ("authentication_failure", "auth"),
    ) if signal in signals}
    if "database" in signals and signals & {"timeout", "connection_refused"}:
        result.add("database")
    elif "connection_refused" in signals:
        result.add("connection")
    # Generic timeout, generic error, and duration alone are symptoms.
    return result


def symptom(row):
    return (
        row["kind"] == "trace" and (row["status"] == "error" or row["duration_ms"] >= 1000)
        or row["kind"] == "metric" and row.get("name") == "http.probe.duration"
        and row.get("unit") == "ms" and row["value"] >= 1000
    )


def diagnostic_options(evidence):
    """One bounded, citation-specific option per supported diagnostic family.

    Require a family-specific indicator and another anomalous observation.
    Repeated measurements/logs of a single kind from one service are not
    independent by themselves. A generic failure can corroborate local
    degradation, not a cause. For explicitly dependency-related indicators,
    an incident-linked cross-service failure is also context, not a proven link.
    Event IDs are opaque; sorting only makes selection reproducible.
    """
    rows = sorted(evidence, key=lambda r: r["event_id"])
    labels = [(r, families(r)) for r in rows]
    options = []
    for family, (cause, action) in FAMILIES.items():
        pairs = []
        for anchor, observed in labels:
            if family not in observed:
                continue
            for other, other_families in labels:
                if anchor["event_id"] == other["event_id"]:
                    continue
                same_service = anchor["service"] == other["service"]
                same_family = family in other_families
                if same_family:
                    if same_service and anchor["kind"] == other["kind"]:
                        continue
                elif not symptom(other) or not (same_service or family in {"database", "upstream"}):
                    continue
                # Prefer family-specific corroboration and local context.
                pairs.append((not same_family, not same_service, anchor["event_id"], other["event_id"]))
        if not pairs:
            continue
        generic, _, anchor_id, other_id = min(pairs)
        ids = sorted([anchor_id, other_id])
        reasoning = (
            "One cited observation contains a family-specific diagnostic indicator; "
            "the other shows a failure or elevated latency."
            if generic else
            "Separate cited observations contain indicators of this diagnostic family."
        ) + " They do not establish a causal link or event sequence."
        options.append({
            "hypothesis": {"cause": cause, "reasoning": reasoning,
                           "uncertainty": "high", "evidence_ids": ids},
            "recommendation": {"action": action,
                               "rationale": "Verify this possible contributor with independent evidence before considering recovery.",
                               "evidence_ids": ids},
        })
    return options
