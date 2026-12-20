import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import get_settings, Settings
from app.main import create_app


class DeploymentSecurityTests(unittest.TestCase):
    def test_shared_operator_collector_token_cannot_authorize_either_role(self):
        common = "c" * 40
        for role in ("ops_real_token", "ops_simulated_token"):
            app = create_app()
            cfg = Settings(_env_file=None, telemetry_simulated_token=common, **{role: common})
            app.dependency_overrides[get_settings] = lambda: cfg
            with TestClient(app) as client, patch("app.api.telemetry.rate_limit") as limit:
                headers = {"Authorization": "Bearer " + common}
                denied = client.post("/api/telemetry/ingest", json={}, headers=headers)
                self.assertEqual(denied.status_code, 401)
                self.assertEqual(client.get("/api/ops/session", headers=headers).status_code, 401)
                limit.assert_not_called()

    def test_duplicate_auth_headers_and_error_cache_policy(self):
        app = create_app()
        token = "s" * 40
        cfg = Settings(_env_file=None, telemetry_simulated_token=token, ops_simulated_token="o"*40)
        app.dependency_overrides[get_settings] = lambda: cfg
        with TestClient(app) as client:
            for path, method, value in (("/api/telemetry/ingest", "POST", token),
                                         ("/api/ops/session", "GET", "o"*40)):
                response = client.request(method, path, headers=[
                    ("Authorization", "Bearer " + value), ("Authorization", "Bearer " + value)])
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
            self.assertEqual(client.get("/api/missing").headers["cache-control"], "no-store")
