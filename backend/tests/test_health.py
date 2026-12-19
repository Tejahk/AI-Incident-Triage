import os
import unittest
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.database import check_database
from app.main import create_app


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = TestClient(self.app)
        self.app.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None, db_password="test-only"
        )

    def tearDown(self):
        self.client.close()

    def test_liveness_does_not_require_database(self):
        with patch("app.api.health.check_database") as probe:
            response = self.client.get("/api/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        probe.assert_not_called()

    def test_ready_when_database_is_available(self):
        with patch("app.api.health.check_database", return_value=True):
            response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "connected"})

    def test_unready_when_database_is_unavailable(self):
        with patch("app.api.health.check_database", return_value=False):
            response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable", "database": "unavailable"})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_openapi_includes_health_routes(self):
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn("/api/health", paths)
        self.assertIn("/api/health/live", paths)


class DatabaseTests(unittest.TestCase):
    def test_missing_password_fails_without_connecting(self):
        with patch("app.core.database.psycopg.connect") as connect:
            self.assertFalse(check_database(Settings(_env_file=None, db_password="")))
        connect.assert_not_called()

    def test_connection_failure_is_not_exposed(self):
        with patch("app.core.database.psycopg.connect", side_effect=psycopg.OperationalError("private details")):
            self.assertFalse(check_database(Settings(_env_file=None, db_password="test-only")))

    def test_probe_executes_select_with_timeouts(self):
        with patch("app.core.database.psycopg.connect") as connect:
            connection = connect.return_value.__enter__.return_value
            connection.execute.return_value.fetchone.return_value = (1,)
            self.assertTrue(check_database(Settings(_env_file=None, db_password="test-only")))
            connection.execute.assert_called_once_with("SELECT 1")
            self.assertEqual(connect.call_args.kwargs["connect_timeout"], 3)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requires real PostgreSQL")
class PostgreSQLIntegrationTests(unittest.TestCase):
    def test_readiness_against_real_postgresql(self):
        with TestClient(create_app()) as client:
            response = client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "connected"})
