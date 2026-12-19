import os
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg_pool import PoolTimeout, TooManyRequests

from app.core.config import get_settings
from app.main import create_app
from app.migrations.__main__ import migrate
from app.telemetry.models import Batch
from app.telemetry.queue import QueueFull, RateLimited, enqueue, job_status, monitor, process_one, process_batch, rate_limit, requeue
from app.telemetry.storage import EventConflict, connect, store_batch, persist, pooled, pool_stats, prepare
from test_telemetry import REAL, SIM, event, settings

URL = "/api/telemetry/ingest/async"


class OverloadTests(unittest.TestCase):
    def test_retryable_errors(self):
        app = create_app()
        app.dependency_overrides[get_settings] = settings
        client = TestClient(app)
        self.addCleanup(client.close)
        headers = {"Authorization": f"Bearer {REAL}"}
        cases = [
            (RateLimited(), 429, "rate_limit"),
            (PoolTimeout(), 503, "pool_timeout"),
            (TooManyRequests(), 503, "pool_wait_limit"),
            (psycopg.errors.LockNotAvailable(), 503, "db_lock_timeout"),
            (psycopg.errors.DeadlockDetected(), 503, "db_deadlock"),
            (psycopg.errors.QueryCanceled(), 503, "db_statement_timeout"),
            (psycopg.OperationalError(), 503, "db_unavailable"),
            (psycopg.ProgrammingError(), 503, "db_error"),
            (UnicodeError(), 503, "storage_encoding"),
            (TimeoutError(), 408, "body_timeout"),
        ]
        for exc, status, reason in cases:
            with patch("app.api.telemetry.rate_limit", side_effect=exc):
                res = client.post(URL, json={"events": [event()]}, headers=headers)
                self.assertEqual(res.status_code, status)
                self.assertEqual(res.headers["X-Ingest-Rejection"], reason)
                if status != 408:
                    self.assertEqual(res.headers["retry-after"], "1")
        with patch("app.api.telemetry.rate_limit"), patch("app.api.telemetry.enqueue", side_effect=QueueFull):
            res = client.post(URL, json={"events": [event()]}, headers=headers)
            self.assertEqual(res.status_code, 503)
            self.assertEqual(res.headers["X-Ingest-Rejection"], "queue_capacity")
        app.state.ingest_inflight = settings().ingest_concurrency
        res = client.post(URL, json={"events": [event()]}, headers=headers)
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.headers["X-Ingest-Rejection"], "inflight_limit")
        with patch("app.api.telemetry.monitor", return_value={"origin":"real"}), patch("app.api.telemetry.pool_stats", return_value={"requests_queued":2}):
            result = client.get("/api/telemetry/monitor", headers=headers).json()["api_process"]
        self.assertEqual(set(result["origin_rejections_since_start"].values()), {1})
        self.assertEqual(result["pool"]["requests_queued"], 2)
        self.assertTrue(all(v == 0 for v in app.state.ingest_rejections.snapshot("simulated").values()))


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
            conn.execute("DELETE FROM detection_jobs WHERE event_pk IN (SELECT id FROM telemetry_events WHERE source=%s)",(self.source,))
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


    def test_bounded_bulk_worker_isolates_poison_and_retains_capacity(self):
        cfg = self.cfg.model_copy(update={"worker_max_attempts": 1})
        ids = []
        for i in range(10):
            batch = self.batch(message="poison" if i == 0 else "valid")
            origin = "simulated" if i % 2 else "real"
            ids.append((origin, UUID(enqueue(cfg, origin, batch)["job_ids"][0])))

        def fail_one(conn, origin, rows):
            if any(row["payload"]["message"] == "poison" for row in rows):
                raise RuntimeError("fixture")
            return persist(conn, origin, rows)

        with patch("app.telemetry.queue.persist", side_effect=fail_one):
            self.assertEqual(process_batch(cfg), 8)
            self.assertEqual(process_batch(cfg), 2)
        states = [job_status(cfg, origin, job)["state"] for origin, job in ids]
        self.assertEqual(states, ["dead"] + ["completed"] * 9)
        self.assertEqual(monitor(cfg,"real")["global_outstanding"]["events"], 1)
        with connect(cfg) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_events WHERE source=%s", (self.source,)).fetchone()[0], 9)
        self.assertTrue(requeue(cfg, ids[0][1]))
        self.assertEqual(process_batch(cfg), 1)
        self.assertEqual(monitor(cfg,"real")["global_outstanding"]["events"], 0)

    def test_bulk_rollback_does_not_release_accepted_jobs(self):
        enqueue(self.cfg, "real", self.batch())
        enqueue(self.cfg, "simulated", self.batch())
        # A transaction abort after persistence rolls back both writes and receipts.
        with patch("app.telemetry.queue.pooled") as mocked:
            from contextlib import contextmanager
            @contextmanager
            def aborting(settings):
                with pooled(settings) as conn:
                    yield conn
                    raise RuntimeError("abort before commit")
            mocked.side_effect = aborting
            with self.assertRaises(RuntimeError):
                process_batch(self.cfg)
        with connect(self.cfg) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_events WHERE source=%s", (self.source,)).fetchone()[0], 0)
        self.assertEqual(monitor(self.cfg,"real")["global_outstanding"]["jobs"], 2)
        self.assertEqual(process_batch(self.cfg), 2)

    def test_real_pool_saturation_is_bounded(self):
        cfg = self.cfg.model_copy(update={"db_pool_size": 1})
        with pooled(cfg):
            with self.assertRaises(PoolTimeout):
                with pooled(cfg):
                    self.fail("Second connection must not bypass the pool limit")
        stats = pool_stats(cfg)
        self.assertEqual(stats["pool_max"], 1)
        self.assertGreaterEqual(stats["requests_queued"], 1)


    def test_atomic_admission_partial_replay_exact_bytes_and_conflict(self):
        existing = self.batch(message="unicode π")
        new = self.batch(message="another 💡")
        first = enqueue(self.cfg, "real", existing)
        combined = Batch(events=existing.events + new.events)
        expected = len(json.dumps(prepare(new), ensure_ascii=True).encode())
        replay = enqueue(self.cfg, "real", combined)
        self.assertEqual((replay["queued"], replay["duplicates"]), (1, 1))
        self.assertIn(first["job_ids"][0], replay["job_ids"])
        new_job = next(j for j in replay["job_ids"] if j != first["job_ids"][0])
        with connect(self.cfg) as conn:
            payload, size = conn.execute("SELECT payload, byte_count FROM ingestion_jobs WHERE id=%s", (new_job,)).fetchone()
            self.assertEqual(size, expected)
            self.assertEqual(payload, prepare(new))
        changed = self.batch(event_id=str(existing.events[0].event_id), message="conflicting")
        extra = self.batch()
        with self.assertRaises(EventConflict):
            enqueue(self.cfg, "real", Batch(events=changed.events + extra.events))
        with connect(self.cfg) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_identities WHERE source=%s", (self.source,)).fetchone()[0], 2)
        self.assertEqual(process_batch(self.cfg), 2)

    def test_atomic_byte_limit_rollback_and_pool_mode_restored(self):
        batch = self.batch(message="x" * 2048)
        cfg = self.cfg.model_copy(update={"queue_max_bytes": 1024})
        with self.assertRaises(QueueFull):
            enqueue(cfg, "real", batch)
        with connect(cfg) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_identities WHERE source=%s", (self.source,)).fetchone()[0], 0)
        # A rejected SQL statement must not leave the pooled connection in autocommit.
        one = self.cfg.model_copy(update={"db_pool_size": 1})
        with self.assertRaises(QueueFull):
            enqueue(one.model_copy(update={"queue_max_bytes": 1024}), "real", batch)
        rate_limit(one, "real")
        with pooled(one) as conn:
            self.assertFalse(conn.autocommit)
        self.assertEqual(enqueue(one, "real", batch)["queued"], 1)
        self.assertTrue(process_one(one))

    def test_concurrent_conflicting_atomic_admissions(self):
        a = self.batch(message="first")
        b = self.batch(event_id=str(a.events[0].event_id), message="second")
        def submit(batch):
            try:
                return enqueue(self.cfg, "simulated", batch)["queued"]
            except EventConflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(submit, [a,b]))
        self.assertCountEqual(results, [1,"conflict"])
        self.assertTrue(process_one(self.cfg))
        with connect(self.cfg) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_events WHERE source=%s", (self.source,)).fetchone()[0], 1)
