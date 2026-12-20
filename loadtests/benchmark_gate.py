"""Fail-closed gate for the manually triggered CI load profiles."""
import math
import re

PROFILES = {"smoke": 100, "small": 1000, "medium": 10000}
P95_LIMIT_MS = 500
ACK_PATTERN = re.compile(r"BENCH_ACK_ID=([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![0-9a-f-])")
SQL_ZERO = ("pending", "dead", "inconsistent", "global_pending_jobs",
            "global_dead_jobs", "capacity_jobs", "capacity_events", "capacity_bytes",
            "detection_pending", "detection_dead", "real_events", "analysis_jobs")


def evaluate(profile, summary, console, sql, k6_exit):
    """All required measurements must be valid; missing evidence fails the gate."""
    scheduled = PROFILES[profile]
    metrics = summary.get("metrics", {}) if isinstance(summary, dict) else {}
    metrics = metrics if isinstance(metrics, dict) else {}
    sql = sql if isinstance(sql, dict) else {}
    errors = []

    def metric(name, field, *, absent_zero=False, integral=False):
        if absent_zero and name not in metrics:
            return 0
        entry = metrics.get(name)
        values = entry.get("values") if isinstance(entry, dict) else None
        value = values.get(field) if isinstance(values, dict) else None
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (integral and int(value) != value)):
            errors.append(f"missing or invalid {name}.{field}")
            return None
        return int(value) if integral else value

    iterations = metric("iterations", "count", integral=True)
    sent = metric("ingest_sent", "count", integral=True)
    http_requests = metric("http_reqs{operation:ingest}", "count", integral=True)
    boundary_skips = metric("ingest_scheduler_boundary_skips", "count", integral=True)
    # The scheduler may invoke one no-op at the duration boundary, but the
    # actual number of ingestion HTTP requests must be exactly the budget.
    dropped = metric("dropped_iterations", "count", absent_zero=True, integral=True)
    accepted = metric("ingest_acknowledged", "count", integral=True)
    queued = metric("ingest_new_events", "count", integral=True)
    duplicates = metric("ingest_duplicate_events", "count", integral=True)
    rejected = metric("ingest_overload", "count", integral=True)
    unexpected = metric("ingest_unexpected", "count", integral=True)
    rate = metric("ingest_acceptance", "rate")
    throughput = metric("ingest_sent", "rate")
    scheduler_throughput = metric("iterations", "rate")
    accepted_throughput = metric("ingest_acknowledged", "rate")
    p95 = metric("http_req_duration{operation:ingest}", "p(95)")
    acknowledgments = ACK_PATTERN.findall(console)
    ack_set = set(acknowledgments)

    def ids(key):
        values = sql.get(key)
        if (not isinstance(values, list) or any(not isinstance(v, str) or
                not ACK_PATTERN.fullmatch("BENCH_ACK_ID=" + v) for v in values)):
            errors.append(f"missing or invalid SQL {key}")
            return None
        if len(set(values)) != len(values):
            errors.append(f"duplicate SQL {key}")
        return set(values)

    reserved_ids, materialized_ids = ids("reserved_ids"), ids("materialized_ids")
    reserved, materialized = reserved_ids or set(), materialized_ids or set()
    missing = ack_set - materialized if materialized_ids is not None else None
    unreserved = ack_set - reserved if reserved_ids is not None else None
    extra = (reserved | materialized) - ack_set if reserved_ids is not None and materialized_ids is not None else None
    for key in SQL_ZERO:
        if type(sql.get(key)) is not int or sql[key] != 0:
            errors.append(f"SQL {key} not verified zero")

    def require(condition, reason):
        if not condition:
            errors.append(reason)

    require(k6_exit == 0, "k6 did not exit successfully")
    count_verified = (sent == http_requests == scheduled and boundary_skips in (0, 1)
                      and iterations == scheduled + boundary_skips)
    require(count_verified, "scheduled request budget or scheduler accounting mismatch")
    require(dropped == 0, "dropped iterations")
    require(rate is not None and .99 < rate <= 1, "acceptance threshold not met")
    require(p95 is not None and p95 < P95_LIMIT_MS, "p95 threshold not met")
    require(unexpected == 0, "unexpected responses")
    require(duplicates == 0 and accepted == queued, "duplicate or mismatched admissions")
    require(None not in (accepted, rejected, unexpected) and
            accepted + rejected + unexpected == sent, "response counts do not reconcile")
    require(accepted is not None and sent is not None and sent > 0 and
            accepted / sent > .99 and rate is not None and
            math.isclose(rate, accepted / sent, rel_tol=1e-6), "acceptance counts do not reconcile")
    require(throughput is not None and throughput > 0 and accepted_throughput is not None
            and accepted_throughput > 0 and scheduler_throughput is not None
            and scheduler_throughput > 0, "throughput unavailable")
    require(len(acknowledgments) == len(ack_set) == accepted, "acknowledged ID audit incomplete or duplicate")
    require(reserved_ids is not None and materialized_ids is not None and
            not missing and not unreserved and not extra and reserved == materialized,
            "acknowledged, reserved and materialized ID sets differ")
    loss_verified = (accepted is not None and len(acknowledgments) == len(ack_set) == accepted
                     and materialized_ids is not None)
    return {
        "profile": profile, "scheduled": scheduled, "iterations": iterations,
        "sent": sent, "ingestion_http_requests": http_requests,
        "scheduler_boundary_skips": boundary_skips,
        "dropped_iterations": dropped if count_verified or "dropped_iterations" in metrics else None,
        "acknowledged": accepted, "new_events": queued, "duplicate_events": duplicates,
        "overload": rejected, "unexpected": unexpected, "acceptance": rate,
        "requests_per_second": throughput, "accepted_per_second": accepted_throughput,
        "scheduler_iterations_per_second": scheduler_throughput,
        "p95_ms": p95, "reserved": len(reserved) if reserved_ids is not None else None,
        "materialized": len(materialized) if materialized_ids is not None else None,
        "accepted_event_loss": len(missing) if loss_verified else None,
        "missing_accepted_ids": sorted(missing) if missing is not None else None,
        "unreserved_accepted_ids": sorted(unreserved) if unreserved is not None else None,
        "unacknowledged_ids": sorted(extra) if extra is not None else None,
        "sql_counts": {key: sql.get(key) for key in SQL_ZERO},
        "k6_exit": k6_exit, "passed": not errors, "errors": errors,
    }
