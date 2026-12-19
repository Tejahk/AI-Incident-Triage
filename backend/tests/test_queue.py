import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.core.config import get_settings
from app.main import create_app
from app.migrations.__main__ import migrate
from app.telemetry.models import Batch
from app.telemetry.queue import QueueFull, RateLimited, enqueue, job_status, monitor, process_one, rate_limit, requeue
from app.telemetry.storage import EventConflict, connect, store_batch
from test_telemetry import REAL, SIM, event, settings

URL = "/api/telemetry/ingest/async"


class OverloadTests(unittest.TestCase):
    def test_retryable_errors(self):
        app = create_app()
        app.dependency_overrides[get_settings] = settings
        client = TestClient(app)
        self.addCleanup(client.close)
        headers = {"Authorization": f"Bearer {REAL}"}
        for exc, status in [(RateLimited(), 429), (PoolTimeout(), 503)]:
            with patch("app.api.telemetry.rate_limit", side_effect=exc):
                res = client.post(URL, json={"events": [event()]}, headers=headers)
                self.assertEqual(res.status_code, status)
                self.assertEqual(res.headers["retry-after"], "1")
        with patch("app.api.telemetry.rate_limit"), patch("app.api.telemetry.enqueue", side_effect=QueueFull):
            self.assertEqual(client.post(URL, json={"events": [event()]}, headers=headers).status_code, 503)
        app.state.ingest_inflight = settings().ingest_concurrency
        self.assertEqual(client.post(URL, json={"events": [event()]}, headers=headers).status_code, 503)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requires real PostgreSQL")
class QueueTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings()
        migrate(self.cfg)
        self.source = "queue-" + uuid4().hex
        self.addCleanup(self.clean)

    def clean(self):
        # Tests use a dedicated DB. Retire only jobs belonging to this test.
        with connect(self.cfg) as conn:
            jobs = conn.execute("SELECT DISTINCT job_id FROM telemetry_identities WHERE source=%s AND job_id IS NOT NULL", (self.source,)).fetchall()
            conn.execute("DELETE FROM telemetry_events WHERE source=%s", (self.source,))
            conn.execute("DELETE FROM telemetry_identities WHERE source=%s", (self.source,))
            for (job,) in jobs:
                row = conn.execute("DELETE FROM ingestion_jobs WHERE id=%s RETURNING state,event_count,byte_count", (job,)).fetchone()
                if row and row[0] != "completed":
                    conn.execute("UPDATE ingestion_capacity SET jobs=jobs-1,events=events-%s,bytes=bytes-%s WHERE singleton", row[1:])

    def batch(self, **kwargs):
        return Batch.model_validate({"events": [event(source=self.source, **kwargs)]})

    def test_concurrent_idempotency_cross_path_and_monitor(self):
        batch = self.batch()
        with ThreadPoolExecutor(max_workers=4) as ex:
            results = list(ex.map(lambda _: enqueue(self.cfg,"real",batch), range(4)))
        self.assertEqual(sum(r["queued"] for r in results), 1)
        self.assertEqual(sum(r["duplicates"] for r in results), 3)
        self.assertEqual(len({tuple(r["job_ids"]) for r in results}), 1)
        job = UUID(results[0]["job_ids"][0])
        self.assertIsNone(job_status(self.cfg,"simulated",job))
        self.assertEqual(job_status(self.cfg,"real",job)["state"], "pending")
        changed = self.batch(event_id=str(batch.events[0].event_id), message="different")
        with self.assertRaises(EventConflict):
            store_batch(self.cfg,"real",changed)
        self.assertEqual(store_batch(self.cfg,"real",batch), (1,0))
        self.assertTrue(process_one(self.cfg))
        self.assertEqual(job_status(self.cfg,"real",job)["state"], "completed")
        self.assertEqual(store_batch(self.cfg,"real",batch), (0,1))
        self.assertEqual(monitor(self.cfg,"real")["global_outstanding"]["jobs"], 0)

    def test_capacity_rejection_rolls_back_reservations(self):
        cfg = self.cfg.model_copy(update={"queue_max_jobs":1})
        enqueue(cfg,"real",self.batch())
        other = self.batch()
        with self.assertRaises(QueueFull):
            enqueue(cfg,"real",other)
        self.assertTrue(process_one(cfg))
        self.assertEqual(enqueue(cfg,"real",other)["queued"],1)
        self.assertTrue(process_one(cfg))

    def test_dead_letter_retains_payload_and_replays(self):
        cfg = self.cfg.model_copy(update={"worker_max_attempts":1})
        job = UUID(enqueue(cfg,"real",self.batch())["job_ids"][0])
        with patch("app.telemetry.queue.persist", side_effect=RuntimeError):
            self.assertTrue(process_one(cfg))
        self.assertEqual(job_status(cfg,"real",job)["state"], "dead")
        with connect(cfg) as conn:
            self.assertIsNotNone(conn.execute("SELECT payload FROM ingestion_jobs WHERE id=%s",(job,)).fetchone()[0])
        self.assertEqual(monitor(cfg,"real")["global_outstanding"]["jobs"],1)
        self.assertTrue(requeue(cfg,job))
        self.assertTrue(process_one(cfg))
        self.assertEqual(job_status(cfg,"real",job)["state"],"completed")

    def test_skip_locked_and_rollback_recovers_job(self):
        job = UUID(enqueue(self.cfg,"real",self.batch())["job_ids"][0])
        with connect(self.cfg) as conn:
            conn.execute("SELECT id FROM ingestion_jobs WHERE id=%s FOR UPDATE",(job,))
            self.assertFalse(process_one(self.cfg))
            conn.rollback()
        self.assertTrue(process_one(self.cfg))

    def test_http_async_receipt_and_origin_isolation(self):
        app = create_app()
        app.dependency_overrides[get_settings] = settings
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {REAL}"}
            payload = {"events": [event(source=self.source)]}
            res = client.post(URL, json=payload, headers=headers)
            self.assertEqual(res.status_code,202)
            job = res.json()["job_ids"][0]
            self.assertEqual(client.post(URL,json=payload,headers=headers).json()["duplicates"],1)
            self.assertEqual(client.get(f"/api/telemetry/jobs/{job}",headers={"Authorization":f"Bearer {SIM}"}).status_code,404)
            self.assertTrue(process_one(self.cfg))
            self.assertEqual(client.get(f"/api/telemetry/jobs/{job}",headers=headers).json()["state"],"completed")
            self.assertEqual(client.get("/api/telemetry/monitor",headers=headers).json()["origin"],"real")

    def test_shared_rate_limit(self):
        cfg = self.cfg.model_copy(update={"ingest_rate_per_second":1})
        rejected = 0
        for _ in range(5):
            try:
                rate_limit(cfg,"simulated")
            except RateLimited:
                rejected += 1
        self.assertGreater(rejected, 0)
        with connect(cfg) as conn:
            conn.execute("DELETE FROM ingestion_rate WHERE origin='simulated'")
