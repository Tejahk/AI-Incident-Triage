"""Run only against a newly created disposable PostgreSQL test database."""
import os
from pathlib import Path
import unittest
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_CI_DB_TEST") == "1", "requires disposable PostgreSQL")
class ReconciliationTests(unittest.TestCase):
    def test_snapshot_pending_materialized_and_dead(self):
        from datetime import datetime, timezone
        from app.core.config import Settings
        from app.migrations.__main__ import migrate
        from app.telemetry.models import Batch
        from app.telemetry.queue import enqueue, process_batch
        from app.telemetry.storage import connect, close_pools

        cfg = Settings(ai_provider="disabled")
        migrate(cfg)
        self.addCleanup(close_pools)
        source = "load-ci-sql-" + uuid4().hex
        sql = (Path(__file__).parents[1] / "sql" / "ci-reconcile.sql").read_text().replace(":'source'", "%s")

        def snapshot():
            with connect(cfg) as conn:
                return conn.execute(sql, (source, source)).fetchone()[0]

        def admit():
            event_id = str(uuid4())
            batch = Batch.model_validate({"events": [{"kind": "log", "event_id": event_id,
                "timestamp": datetime.now(timezone.utc).isoformat(), "source": source,
                "message": "Simulated CI SQL fixture", "severity": "INFO"}]})
            result = enqueue(cfg, "simulated", batch)
            self.assertEqual(result["queued"], 1)
            return event_id, result["job_ids"][0]

        first, _ = admit()
        pending = snapshot()
        self.assertEqual(pending["reserved_ids"], [first])
        self.assertEqual(pending["materialized_ids"], [])
        self.assertEqual(pending["pending"], 1)
        self.assertEqual(pending["capacity_jobs"], 1)
        self.assertTrue(process_batch(cfg))
        persisted = snapshot()
        self.assertEqual(persisted["materialized_ids"], [first])
        for key in ("pending", "dead", "inconsistent", "capacity_jobs", "capacity_events",
                    "capacity_bytes", "detection_pending", "detection_dead", "real_events", "analysis_jobs"):
            self.assertEqual(persisted[key], 0, key)
        second, job = admit()
        with connect(cfg) as conn:
            conn.execute("UPDATE ingestion_jobs SET state='dead' WHERE id=%s", (job,))
        dead = snapshot()
        self.assertEqual(set(dead["reserved_ids"]), {first, second})
        self.assertEqual(dead["materialized_ids"], [first])
        self.assertEqual(dead["dead"], 1)
        self.assertEqual(dead["global_dead_jobs"], 1)
        self.assertEqual(dead["inconsistent"], 1)


if __name__ == "__main__":
    unittest.main()
