"""Diagnostics use fixed categories and cannot reserve quota or call Gemini."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

import psycopg
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.public_demo.diagnostics import classify
from app.public_demo.main import DemoSettings, PUBLIC_ORIGIN, create_app
from app.public_demo.quota import PostgresQuota, STARTUP_OPTIONS

SECRET = "synthetic-password-and-key-test-canary"
DSN = f"host=example.invalid user=demo_runtime password={SECRET}"


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.cfg = DemoSettings(key=SecretStr(SECRET), dsn=SecretStr(DSN), enabled=True)
        self.quota = PostgresQuota(DSN)

    def post(self, client):
        return client.post("/v1/analyze", headers={"Origin": PUBLIC_ORIGIN}, json={"scenario": "db_timeout"})

    def test_safe_connection_categories(self):
        cases = {
            "unsupported startup parameter in options": "startup_option",
            "channel binding required but not supported": "channel_binding",
            "certificate verify failed": "tls_verification",
            "connection timeout expired": "connection_timeout",
            "password authentication failed": "authentication",
            "failed to resolve host": "name_resolution",
            "connection refused": "connection_refused",
            "invalid connection option": "invalid_connection_config",
            "unknown message": "database_error",
        }
        for message, category in cases.items():
            with self.subTest(category=category):
                self.assertEqual(classify(psycopg.OperationalError(f"{message}: {SECRET}"), "db_connect"),
                                 (category, "none"))
        self.assertEqual(classify(psycopg.errors.InsufficientPrivilege(SECRET), "quota_reservation"),
                         ("permission_denied", "42501"))
        self.assertEqual(classify(TimeoutError(SECRET), "db_connect"), ("deadline_exceeded", "none"))

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    @patch("psycopg.AsyncConnection.connect", new_callable=AsyncMock)
    def test_connection_failure_logs_stage_and_keeps_security_options(self, connect, sender):
        connect.side_effect = psycopg.OperationalError(f"certificate verify failed {DSN}")
        with self.assertLogs("uvicorn.error", level="WARNING") as logs:
            response = self.post(TestClient(create_app(self.cfg, self.quota)))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"error": "unavailable"})
        self.assertIn("mode=request stage=db_connect category=tls_verification sqlstate=none", logs.output[0])
        self.assertNotIn(SECRET, str(logs.output) + response.text)
        self.assertNotIn("example.invalid", str(logs.output) + response.text)
        connect.assert_awaited_once_with(DSN, autocommit=True, connect_timeout=5,
                                         options=STARTUP_OPTIONS, sslmode="verify-full",
                                         sslrootcert="system", channel_binding="require")
        sender.assert_not_awaited()

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    @patch("psycopg.AsyncConnection.connect", new_callable=AsyncMock)
    def test_lock_and_reservation_failures_are_distinguished(self, connect, sender):
        for stage, error in (("advisory_lock", psycopg.errors.LockNotAvailable(SECRET)),
                             ("quota_reservation", psycopg.errors.InsufficientPrivilege(SECRET))):
            with self.subTest(stage=stage):
                conn = Mock(execute=AsyncMock(), close=AsyncMock())
                cursor = Mock(fetchone=AsyncMock(return_value=(True,)))
                conn.execute.side_effect = [error] if stage == "advisory_lock" else [cursor, error]
                connect.return_value = conn
                with self.assertLogs("uvicorn.error", level="WARNING") as logs:
                    response = self.post(TestClient(create_app(self.cfg, self.quota)))
                self.assertEqual(response.json(), {"error": "unavailable"})
                self.assertIn(f"stage={stage}", logs.output[0])
                self.assertNotIn(SECRET, str(logs.output) + response.text)
                conn.close.assert_awaited_once()
        sender.assert_not_awaited()

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    @patch("app.public_demo.main.scenario_evidence", side_effect=ValueError(SECRET))
    def test_evidence_failure_precedes_admission(self, evidence, sender):
        with patch.object(self.quota, "admit") as admit, self.assertLogs("uvicorn.error", level="WARNING") as logs:
            response = self.post(TestClient(create_app(self.cfg, self.quota)))
        self.assertEqual(response.json(), {"error": "unavailable"})
        self.assertIn("stage=evidence_preparation category=invalid_input_or_configuration", logs.output[0])
        self.assertNotIn(SECRET, str(logs.output) + response.text)
        admit.assert_not_called()
        sender.assert_not_awaited()

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_diagnostic_mode_disables_inference_even_with_confirmation(self, sender):
        with patch.dict(os.environ, {"DEMO_DIAGNOSTIC_ONLY": "1", "DEMO_FREE_TIER_CONFIRMED": "1",
                                     "DEMO_GEMINI_API_KEY": SECRET, "DEMO_QUOTA_DSN": DSN}, clear=True):
            cfg = DemoSettings.from_env()
        self.assertFalse(cfg.enabled)
        # Defense in depth even if config is constructed explicitly as enabled.
        cfg = DemoSettings(key=cfg.key, dsn=cfg.dsn, enabled=True, diagnostic_only=True)
        with patch.object(self.quota, "probe", new_callable=AsyncMock) as probe, \
                patch.object(self.quota, "admit") as admit, self.assertLogs("uvicorn.error", level="INFO") as logs:
            with TestClient(create_app(cfg, self.quota)) as client:
                self.assertEqual(self.post(client).json(), {"error": "disabled"})
                self.assertEqual(self.post(client).status_code, 503)
        probe.assert_awaited_once()
        admit.assert_not_called()
        sender.assert_not_awaited()
        self.assertIn("stage=evidence_sufficiency category=ok", "\n".join(logs.output))
        self.assertNotIn(SECRET, str(logs.output))

    @patch("psycopg.AsyncConnection.connect", new_callable=AsyncMock)
    def test_startup_option_comparison_is_read_only_with_identical_tls(self, connect):
        conn = Mock(execute=AsyncMock(), close=AsyncMock(), pgconn=Mock(ssl_in_use=True))
        def cursor(*values):
            return Mock(fetchone=AsyncMock(return_value=values))
        conn.execute.side_effect = [None, None, None, cursor(True), cursor(True, True), cursor(False, False), cursor(True), cursor(True)]
        connect.side_effect = [psycopg.OperationalError(f"unsupported startup parameter in options: {SECRET}"), conn]
        with self.assertLogs("uvicorn.error", level="INFO") as logs:
            asyncio.run(self.quota.probe())
        self.assertEqual(connect.await_count, 2)
        first, second = (call.kwargs for call in connect.await_args_list)
        self.assertEqual(first, {**second, "options": STARTUP_OPTIONS})
        self.assertEqual(second, {"autocommit": True, "connect_timeout": 5, "options": "", "sslmode": "verify-full",
                                  "sslrootcert": "system", "channel_binding": "require"})
        sql = [call.args[0] for call in conn.execute.await_args_list]
        self.assertEqual(sql[:3], ["BEGIN READ ONLY", "SET LOCAL statement_timeout = 2500", "SET LOCAL lock_timeout = 1000"])
        self.assertTrue(all(statement.startswith("SELECT ") for statement in sql[3:]))
        self.assertNotIn("SELECT demo_quota.reserve()", sql)
        conn.close.assert_awaited_once()
        self.assertIn("mode=probe stage=db_connect category=startup_option", "\n".join(logs.output))
        self.assertIn("mode=probe_without_startup_options stage=complete category=ok", "\n".join(logs.output))
        self.assertNotIn(SECRET, str(logs.output))

    @patch("psycopg.AsyncConnection.connect", new_callable=AsyncMock)
    def test_probe_does_not_retry_authentication_failure(self, connect):
        connect.side_effect = psycopg.OperationalError(f"password authentication failed: {SECRET}")
        with self.assertLogs("uvicorn.error", level="INFO") as logs:
            asyncio.run(self.quota.probe())
        connect.assert_awaited_once()
        self.assertIn("mode=probe stage=db_connect category=authentication", "\n".join(logs.output))
        self.assertNotIn(SECRET, str(logs.output))
