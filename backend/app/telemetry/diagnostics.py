"""Fixed-cardinality, in-process counters; clients aggregate response reasons across replicas."""
from collections import Counter
from threading import Lock

REASONS = (
    "rate_limit", "inflight_limit", "pool_timeout", "pool_wait_limit",
    "queue_capacity", "db_lock_timeout", "db_deadlock", "db_statement_timeout",
    "db_unavailable", "db_error", "storage_encoding", "body_timeout",
)


class RejectionCounters:
    def __init__(self):
        self._counts = {"real": Counter(), "simulated": Counter()}
        self._lock = Lock()

    def record(self, origin, reason):
        if reason not in REASONS:
            raise ValueError("Unknown rejection reason")
        with self._lock:
            self._counts[origin][reason] += 1

    def snapshot(self, origin):
        with self._lock:
            return {reason: self._counts[origin][reason] for reason in REASONS}
