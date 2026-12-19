import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app
from app.migrations.__main__ import migrate
from app.telemetry.storage import connect

REAL = "r" * 40
SIM = "s" * 40
URL = "/api/telemetry/ingest"


def event(kind="log", **values):
    data = {"event_id": str(uuid4()), "timestamp": "2026-12-19T15:00:00+05:30",
            "source": " test-host ", "kind": kind}
    data.update({
        "log": {"message": " actual observation ", "severity": "warning"},
        "metric": {"name": "disk.used", "unit": "percent", "value": 12.5},
        "trace": {"trace_id": "A" * 32, "span_id": "B" * 16,
                  "operation": "http.probe", "duration_ms": 2.5, "status": "ok"},
    }[kind])
    data.update(values)
    return data


def settings():
    return Settings(telemetry_real_token=REAL, telemetry_simulated_token=SIM)


class ClientMixin:
    def setUp(self):
        app = create_app()
        app.dependency_overrides[get_settings] = settings
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def post(self, events, token=REAL):
        return self.client.post(URL, json={"events": events},
                                headers={"Authorization": f"Bearer {token}"})


class APITests(ClientMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        limiter = patch("app.api.telemetry.rate_limit")
        limiter.start()
        self.addCleanup(limiter.stop)

    @patch("app.api.telemetry.store_batch", return_value=(3, 0))
    def test_normalization_and_server_assigned_origin(self, store):
        res = self.post([event(), event("metric"), event("trace")])
        self.assertEqual(res.json(), {"origin": "real", "inserted": 3, "duplicates": 0})
        batch = store.call_args.args[2]
        self.assertEqual(batch.events[0].severity, "WARN")
        self.assertEqual(batch.events[0].source, "test-host")
        self.assertEqual(batch.events[0].timestamp.isoformat(), "2026-12-19T09:30:00+00:00")
        self.assertEqual(batch.events[2].trace_id, "a" * 32)
        self.assertEqual(self.post([event()], SIM).json()["origin"], "simulated")

    @patch("app.api.telemetry.store_batch")
    def test_unauthorized_and_origin_spoof(self, store):
        self.assertEqual(self.post([event()], "wrong").status_code, 401)
        self.assertEqual(self.post([event(origin="simulated")]).status_code, 422)
        store.assert_not_called()

    @patch("app.api.telemetry.store_batch")
    def test_invalid_batches(self, store):
        for events in [[], [event() for _ in range(101)], [event(timestamp="2026-12-19T12:00:00")],
                       [event("metric", value="12.5")], [event("trace", duration_ms=-1)],
                       [event("trace", trace_id="0" * 32)], [event(message="x" * 4097)]]:
            self.assertEqual(self.post(events).status_code, 422)
        store.assert_not_called()

    @patch("app.api.telemetry.store_batch")
    def test_size_and_content_type(self, store):
        headers = {"Authorization": f"Bearer {REAL}", "Content-Type": "application/json"}
        self.assertEqual(self.client.post(URL, content=b"x" * (256 * 1024 + 1), headers=headers).status_code, 413)
        self.assertEqual(self.client.post(URL, content=b"{}", headers={"Authorization": f"Bearer {REAL}"}).status_code, 415)
        store.assert_not_called()

    def test_identical_credentials_fail_closed(self):
        self.client.app.dependency_overrides[get_settings] = lambda: Settings(
            telemetry_real_token=REAL, telemetry_simulated_token=REAL)
        self.assertEqual(self.post([event()]).status_code, 503)

    def test_blank_credentials_fail_closed(self):
        self.client.app.dependency_overrides[get_settings] = lambda: Settings(
            telemetry_real_token="", telemetry_simulated_token="")
        self.assertEqual(self.post([event()]).status_code, 401)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requires real PostgreSQL")
class StorageTests(ClientMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        migrate(settings())
        self.source = "test-" + uuid4().hex
        self.addCleanup(self.clean)

    def clean(self):
        with connect(settings()) as conn:
            conn.execute("DELETE FROM detection_jobs WHERE event_pk IN (SELECT id FROM telemetry_events WHERE source=%s)",(self.source,))
            conn.execute("DELETE FROM telemetry_events WHERE source = %s", (self.source,))
            conn.execute("DELETE FROM telemetry_identities WHERE source = %s", (self.source,))

    def test_persistence_idempotent_migration_duplicates_and_conflict(self):
        events = [event(k, source=self.source) for k in ("log", "metric", "trace")]
        self.assertEqual(self.post(events).json()["inserted"], 3)
        self.assertEqual(self.post(events + [events[0]]).json()["duplicates"], 4)
        self.assertEqual(self.post(events, SIM).json()["inserted"], 3)
        changed = dict(events[0], message="changed")
        new = event(source=self.source)
        self.assertEqual(self.post([new, changed]).status_code, 409)
        migrate(settings())
        with connect(settings()) as conn:
            rows = conn.execute("SELECT origin, kind FROM telemetry_events WHERE source = %s", (self.source,)).fetchall()
            self.assertEqual(len(rows), 6)
            self.assertEqual({row[0] for row in rows}, {"real", "simulated"})
            self.assertEqual(conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 4)
