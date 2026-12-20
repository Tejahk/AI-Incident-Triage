"""Synthetic fixtures only; none are measured benchmark results."""
import copy
import unittest
from uuid import UUID

from benchmark_gate import SQL_ZERO, evaluate


class GateTests(unittest.TestCase):
    def setUp(self):
        self.ids = [str(UUID(int=i)) for i in range(1, 101)]
        self.sql = {**dict.fromkeys(SQL_ZERO, 0), "reserved_ids": self.ids,
                    "materialized_ids": self.ids.copy()}
        self.summary = {"metrics": {
            "iterations": {"values": {"count": 100, "rate": 10}},
            "ingest_acknowledged": {"values": {"count": 100, "rate": 10}},
            "ingest_new_events": {"values": {"count": 100}},
            "ingest_duplicate_events": {"values": {"count": 0}},
            "ingest_overload": {"values": {"count": 0}},
            "ingest_unexpected": {"values": {"count": 0}},
            "ingest_acceptance": {"values": {"rate": 1}},
            "http_req_duration{operation:ingest}": {"values": {"p(95)": 123}},
        }}
        self.console = "\n".join('level=info msg="BENCH_ACK_ID=' + i + '"' for i in self.ids)

    def gate(self, exit_code=0):
        return evaluate("smoke", self.summary, self.console, self.sql, exit_code)

    def test_pass_with_omitted_zero_drop_metric(self):
        report = self.gate()
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["accepted_event_loss"], 0)
        self.assertEqual(report["dropped_iterations"], 0)

    def test_loss_detected_even_when_counts_match(self):
        self.sql["materialized_ids"][-1] = str(UUID(int=999))
        result = self.gate()
        self.assertFalse(result["passed"])
        self.assertEqual(result["accepted_event_loss"], 1)
        self.assertEqual(result["missing_accepted_ids"], [self.ids[-1]])

    def test_incomplete_ack_audit_does_not_claim_no_loss(self):
        self.console = self.console.rpartition("\n")[0]
        report = self.gate()
        self.assertFalse(report["passed"])
        self.assertIsNone(report["accepted_event_loss"])

    def test_absent_sql_or_summary_fails_closed(self):
        self.sql = {}
        report = self.gate()
        self.assertFalse(report["passed"])
        self.assertIsNone(report["accepted_event_loss"])
        self.assertIsNone(report["materialized"])
        self.summary = {}
        report = self.gate()
        self.assertFalse(report["passed"])
        self.assertIsNone(report["dropped_iterations"])

    def test_threshold_failures(self):
        original = copy.deepcopy(self.summary)
        for name, field, value in (
            ("iterations", "count", 99),
            ("dropped_iterations", "count", 1),
            ("ingest_acceptance", "rate", .99),
            ("ingest_unexpected", "count", 1),
            ("http_req_duration{operation:ingest}", "p(95)", 500),
            ("iterations", "rate", 0),
            ("ingest_duplicate_events", "count", 1),
        ):
            with self.subTest(name=name, field=field):
                self.summary = copy.deepcopy(original)
                self.summary["metrics"].setdefault(name, {"values": {}})["values"][field] = value
                self.assertFalse(self.gate()["passed"])

    def test_any_nonzero_sql_blocker_stops_progression(self):
        for key in SQL_ZERO:
            with self.subTest(key=key):
                self.sql[key] = 1
                self.assertFalse(self.gate()["passed"])
                self.sql[key] = 0

    def test_k6_failure_is_not_overridden_by_sql_success(self):
        self.assertFalse(self.gate(exit_code=99)["passed"])


if __name__ == "__main__":
    unittest.main()
