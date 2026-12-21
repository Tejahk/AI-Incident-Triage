"""Scenario-only API tests. Provider calls are always stubbed."""
import asyncio
import json
import os
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

import psycopg
import httpx2
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.analysis.provider import ProviderError, mock
from app.public_demo.main import (DemoSettings, FIXTURE_HASH, MODEL, PUBLIC_ORIGIN,
                                  create_app, scenario_evidence)
from app.public_demo.quota import PostgresQuota
from app.public_demo.diagnostics import provider_failed


KEY = "AIza" + "fixture-secret-not-a-real-key"
HEADERS = {"Origin": PUBLIC_ORIGIN}
PATH = "/v1/analyze"


class Gate:
    def __init__(self, code="allowed"):
        self.code, self.calls = code, 0

    @asynccontextmanager
    async def admit(self, progress=None):
        self.calls += 1
        yield self.code


class PublicDemoTests(unittest.TestCase):
    def setUp(self):
        self.cfg = DemoSettings(key=SecretStr(KEY), enabled=True)
        self.gate = Gate()
        self.client = TestClient(create_app(self.cfg, self.gate))

    def post(self, scenario="db_timeout"):
        return self.client.post(PATH, json={"scenario": scenario}, headers=HEADERS)

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_ready_is_quota_free_exact_origin_and_no_cache(self, sender):
        for _ in range(3):
            result = self.client.get("/v1/ready", headers=HEADERS)
            self.assertEqual((result.status_code, result.json()), (200, {"status": "ready"}))
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(result.headers["access-control-allow-origin"], PUBLIC_ORIGIN)
            self.assertNotIn("access-control-allow-credentials", result.headers)
        for origin in (None, "null", "https://untrusted.example", PUBLIC_ORIGIN + ".evil"):
            result = self.client.get("/v1/ready", headers={"Origin": origin} if origin else {})
            self.assertEqual(result.status_code, 403)
            self.assertNotIn("access-control-allow-origin", result.headers)
        self.assertEqual(self.client.get("/v1/ready?prompt=private", headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/ready", headers=HEADERS).status_code, 405)
        for cfg in (DemoSettings(), DemoSettings(enabled=True, diagnostic_only=True)):
            self.assertEqual(TestClient(create_app(cfg, self.gate)).get("/v1/ready", headers=HEADERS).json(),
                             {"error": "disabled"})
        self.assertEqual(self.gate.calls, 0)
        sender.assert_not_awaited()

    def test_handled_provider_failures_log_only_fixed_category_and_status(self):
        real_client = httpx2.AsyncClient
        cases = [
            (401, "provider_http_error", 401, "provider_unavailable"),
            (503, "provider_http_error", 503, "provider_unavailable"),
            (429, "provider_quota_exhausted", 429, "provider_quota_exhausted"),
            ("malformed", "invalid_response", 200, "provider_unavailable"),
            ("refused", "incomplete_or_refused", 200, "provider_unavailable"),
            ("structured", "invalid_structured_output", 200, "invalid_structured_output"),
            ("timeout", "provider_timeout", "none", "provider_timeout"),
            ("transport", "provider_transport", "none", "provider_unavailable"),
        ]
        for mode, category, upstream_status, public_error in cases:
            with self.subTest(mode=mode):
                calls = []
                def handler(request):
                    calls.append(request)
                    if mode == "timeout":
                        raise httpx2.ReadTimeout(KEY)
                    if mode == "transport":
                        raise httpx2.ConnectError(KEY)
                    if mode == "malformed":
                        return httpx2.Response(200, text=KEY)
                    if mode == "refused":
                        return httpx2.Response(200, json={"promptFeedback": {"blockReason": KEY}})
                    if mode == "structured":
                        return httpx2.Response(200, json={"modelVersion": MODEL, "candidates": [
                            {"finishReason": "STOP", "content": {"parts": [{"text": KEY}]}}]})
                    return httpx2.Response(mode, json={"error": KEY})
                def factory(**kwargs):
                    return real_client(transport=httpx2.MockTransport(handler), **kwargs)
                before = self.gate.calls
                with patch("app.analysis.provider.httpx2.AsyncClient", side_effect=factory), \
                        self.assertLogs("uvicorn.error", level="WARNING") as captured:
                    result = self.post("memory_pressure")
                self.assertEqual((result.status_code, result.json()), (503, {"error": public_error}))
                self.assertEqual(len(calls), 1)
                self.assertEqual(self.gate.calls, before + 1)
                self.assertEqual(len(captured.output), 1)
                self.assertIn(f"stage=provider_result scenario=memory_pressure category={category} provider_http_status={upstream_status} attempts=1", captured.output[0])
                self.assertNotIn(KEY, result.text + captured.output[0])

    def test_provider_diagnostics_reject_arbitrary_values(self):
        with self.assertLogs("uvicorn.error", level="WARNING") as captured:
            provider_failed(KEY, KEY, KEY, KEY)
        self.assertIn("scenario=unknown category=unknown_provider_failure provider_http_status=none attempts=unknown", captured.output[0])
        self.assertNotIn(KEY, captured.output[0])

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_predefined_evidence_and_validated_provider_contract(self, sender):
        for scenario in ("db_timeout", "memory_pressure", "service_cascade"):
            evidence = scenario_evidence(scenario)
            self.assertEqual([row["event_id"] for row in evidence], list(range(1, 8)))
            self.assertNotIn("Simulated", json.dumps(evidence))
            sender.return_value = {
                "candidates": [{"finishReason":"STOP", "content":{"parts":[{"text":mock(evidence)}]}}],
                "modelVersion": MODEL, "usageMetadata":{"promptTokenCount":182,"candidatesTokenCount":233},
            }
            response = self.post(scenario)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.headers["access-control-allow-origin"], PUBLIC_ORIGIN)
            data = response.json()
            self.assertEqual((data["fixture_hash"], data["scenario"], data["inference_kind"], data["provider_attempts"]),
                             (FIXTURE_HASH, scenario, "model", 1))
            self.assertEqual(data["input_tokens"], 182)
            self.assertEqual(data["output_tokens"], 233)
            self.assertEqual(data["evidence"], evidence)
            for entry in [*data["result"]["hypotheses"], *data["result"]["recommendations"]]:
                self.assertTrue(set(entry["evidence_ids"]) <= set(range(1, 8)))
            _, endpoint, body, headers = sender.await_args.args
            self.assertEqual(endpoint, f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent")
            self.assertEqual(headers, {"x-goog-api-key":KEY})
            self.assertEqual(body["generationConfig"]["maxOutputTokens"],1800)
            self.assertNotIn("tools",body)
            self.assertNotIn(KEY,json.dumps(body))
            self.assertNotIn(KEY,response.text)
        self.assertEqual(sender.await_count,3)
        self.assertEqual(self.gate.calls,3)

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_malformed_and_unauthorized_never_reserve_or_infer(self, sender):
        for payload in ({}, {"scenario":"unknown"}, {"scenario":"db_timeout","prompt":"secret"},
                        {"scenario":"db_timeout","telemetry":[]}, {"scenario":1}, ["db_timeout"]):
            self.assertEqual(self.client.post(PATH,json=payload,headers=HEADERS).status_code,400)
        self.assertEqual(self.client.post(PATH,content='{"scenario":"db_timeout","scenario":"memory_pressure"}',
                             headers={**HEADERS,"Content-Type":"application/json"}).status_code,400)
        self.assertEqual(self.client.post(PATH,content=b"{"*257,headers={**HEADERS,"Content-Type":"application/json"}).status_code,413)
        self.assertEqual(self.client.post(PATH,content="not json",headers=HEADERS).status_code,415)
        self.assertEqual(self.client.post(PATH,json={"scenario":"db_timeout"},headers={**HEADERS,"Content-Encoding":"gzip"}).status_code,415)
        for origin in ("https://evil.example", "null", PUBLIC_ORIGIN+".evil.example"):
            self.assertEqual(self.client.post(PATH,json={"scenario":"db_timeout"},headers={"Origin":origin}).status_code,403)
        self.assertEqual(self.client.post(PATH,json={"scenario":"db_timeout"}).status_code,403)
        self.assertEqual(self.client.post(PATH+"?prompt=private",json={"scenario":"db_timeout"},headers=HEADERS).status_code,400)
        self.assertEqual(self.client.get("/api/ops/session").status_code,404)
        self.assertEqual(self.client.post("/api/telemetry/ingest",json={}).status_code,404)
        self.assertEqual(self.client.get("/docs").status_code,404)
        self.assertEqual(self.client.options(PATH,headers={"Origin":"https://evil.example","Access-Control-Request-Method":"POST"}).status_code,400)
        self.assertEqual(self.gate.calls,0)
        sender.assert_not_awaited()

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_outage_quota_invalid_output_and_secrets_fail_closed(self, sender):
        for reason in ("busy","quota_exhausted","rate_limited"):
            self.gate.code=reason
            self.assertEqual(self.post().json(),{"error":reason})
        sender.assert_not_awaited()
        self.gate.code="allowed"
        sender.side_effect=ProviderError("provider_timeout",retryable=True)
        self.assertEqual(self.post().json(),{"error":"provider_timeout"})
        sender.assert_awaited_once()
        sender.side_effect=None
        malicious=json.loads(mock(scenario_evidence("db_timeout")))
        malicious["hypotheses"][0]["reasoning"]=KEY
        sender.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(malicious)}]}}],"modelVersion":MODEL}
        result=self.post()
        self.assertEqual(result.status_code,503)
        self.assertEqual(result.json(),{"error":"invalid_structured_output"})
        self.assertNotIn(KEY,result.text)
        sender.return_value["modelVersion"]=KEY
        self.assertNotIn(KEY,self.post().text)
        disabled=TestClient(create_app(DemoSettings(),self.gate))
        self.assertEqual(disabled.post(PATH,json={"scenario":"db_timeout"},headers=HEADERS).json(),{"error":"disabled"})

    @patch("app.analysis.provider.post_json", new_callable=AsyncMock)
    def test_quota_storage_failure_does_not_call_provider(self,sender):
        class Broken:
            @asynccontextmanager
            async def admit(self, progress=None):
                raise RuntimeError(KEY)
                yield "allowed"
        client=TestClient(create_app(self.cfg,Broken()))
        response=client.post(PATH,json={"scenario":"db_timeout"},headers=HEADERS)
        self.assertEqual(response.json(),{"error":"unavailable"})
        sender.assert_not_awaited()

    def test_concurrent_http_requests_cannot_double_admit(self):
        async def exercise():
            entered, release = asyncio.Event(), asyncio.Event()
            async def delayed(*args, **kwargs):
                entered.set()
                await release.wait()
                return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":mock(scenario_evidence("db_timeout"))}]}}],"modelVersion":MODEL}
            transport=httpx2.ASGITransport(app=create_app(self.cfg,self.gate))
            async with httpx2.AsyncClient(transport=transport,base_url="http://test") as client:
                with patch("app.analysis.provider.post_json",side_effect=delayed) as sender:
                    first=asyncio.create_task(client.post(PATH,json={"scenario":"db_timeout"},headers=HEADERS))
                    try:
                        await asyncio.wait_for(entered.wait(),timeout=2)
                        second=await client.post(PATH,json={"scenario":"memory_pressure"},headers=HEADERS)
                        self.assertEqual(second.status_code,429)
                        self.assertEqual(second.json(),{"error":"busy"})
                        self.assertEqual(self.gate.calls,1)
                        readiness = await client.get("/v1/ready", headers=HEADERS)
                        self.assertEqual(readiness.status_code, 200)
                        self.assertEqual(self.gate.calls, 1)
                    finally:
                        release.set()
                    self.assertEqual((await first).status_code,200)
                    sender.assert_awaited_once()
        asyncio.run(exercise())

    @patch("app.analysis.provider.post_json",new_callable=AsyncMock)
    def test_insufficient_evidence_abstains_without_quota_or_provider(self,sender):
        ambiguous=[{"event_id":1,"kind":"trace","service":"service-1","status":"error","duration_ms":1400},
                   {"event_id":2,"kind":"trace","service":"service-2","status":"error","duration_ms":1500}]
        with patch("app.public_demo.main.scenario_evidence",return_value=ambiguous):
            response=self.post()
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertEqual((data["status"],data["inference_kind"],data["provider_attempts"]),("abstained","none",0))
        self.assertEqual(data["result"]["hypotheses"],[])
        self.assertEqual(self.gate.calls,0)
        sender.assert_not_awaited()

    def test_config_requires_explicit_free_tier_confirmation(self):
        with patch.dict(os.environ,{"DEMO_GEMINI_API_KEY":KEY,"DEMO_QUOTA_DSN":"test"},clear=True):
            self.assertFalse(DemoSettings.from_env().enabled)
        with patch.dict(os.environ,{"DEMO_FREE_TIER_CONFIRMED":"1"},clear=True):
            self.assertFalse(DemoSettings.from_env().enabled)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION")=="1","requires disposable PostgreSQL")
class PersistentQuotaTests(unittest.TestCase):
    def test_atomic_rolling_quota_and_restart_isolation(self):
        from app.core.config import Settings
        cfg=Settings()
        owner=make_conninfo(host=cfg.db_host,port=cfg.db_port,dbname=cfg.db_name,user=cfg.db_user,password=cfg.db_password.get_secret_value())
        with psycopg.connect(owner,autocommit=True) as conn:
            conn.execute((Path(__file__).parents[1]/"app/public_demo/quota.sql").read_text())
            conn.execute("CREATE ROLE demo_quota_test LOGIN PASSWORD 'disposable-only-role'")
            conn.execute("GRANT USAGE ON SCHEMA demo_quota TO demo_quota_test")
            conn.execute("GRANT EXECUTE ON FUNCTION demo_quota.reserve() TO demo_quota_test")
        def cleanup():
            with psycopg.connect(owner,autocommit=True) as conn:
                conn.execute("DROP SCHEMA demo_quota CASCADE")
                conn.execute("DROP ROLE demo_quota_test")
        self.addCleanup(cleanup)
        runtime=make_conninfo(owner,user="demo_quota_test",password="disposable-only-role")

        # Readiness must not connect to the ledger or reserve an admission.
        ready_client = TestClient(create_app(DemoSettings(enabled=True), PostgresQuota(runtime, secure=False)))
        for _ in range(6):
            self.assertEqual(ready_client.get("/v1/ready", headers=HEADERS).status_code, 200)

        # The exact read-only probe uses the least-privileged role, not the
        # owner. It must leave the ledger empty and release the session lock.
        with self.assertLogs("uvicorn.error", level="INFO") as logs:
            asyncio.run(PostgresQuota(runtime, secure=False).probe())
        self.assertIn("mode=probe stage=complete category=ok", "\n".join(logs.output))
        with psycopg.connect(owner, autocommit=True) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM demo_quota.admissions").fetchone()[0], 0)

        async def reserve():
            async with PostgresQuota(runtime,secure=False).admit() as result:
                return result

        async def exercise():
            # Distinct connection instances contend on the same durable state.
            results=await asyncio.gather(*(reserve() for _ in range(8)))
            self.assertEqual(results.count("allowed"),1)
            self.assertTrue(set(results)<={"allowed","busy","rate_limited"})
            self.assertEqual(await reserve(),"rate_limited")
            # Probe must also leave an existing durable reservation untouched.
            with psycopg.connect(owner, autocommit=True) as conn:
                before = conn.execute("SELECT admitted_at FROM demo_quota.admissions").fetchall()
            with self.assertLogs("uvicorn.error", level="INFO") as logs:
                await PostgresQuota(runtime, secure=False).probe()
            self.assertIn("mode=probe stage=complete category=ok", "\n".join(logs.output))
            with psycopg.connect(owner, autocommit=True) as conn:
                self.assertEqual(conn.execute("SELECT admitted_at FROM demo_quota.admissions").fetchall(), before)
            # Move reservations back in the disposable fixture to exercise rolling
            # windows without sleeping or altering any production limits.
            with psycopg.connect(owner,autocommit=True) as conn:
                conn.execute("UPDATE demo_quota.admissions SET admitted_at=admitted_at-interval '61 seconds'")
            try:
                async with PostgresQuota(runtime,secure=False).admit() as code:
                    self.assertEqual(code,"allowed")
                    self.assertEqual(await reserve(),"busy")
                    with self.assertLogs("uvicorn.error", level="INFO") as logs:
                        await PostgresQuota(runtime, secure=False).probe()
                    self.assertIn("mode=probe stage=advisory_lock category=busy", "\n".join(logs.output))
                    self.assertNotIn("stage=complete", "\n".join(logs.output))
                    raise RuntimeError("simulated service crash")
            except RuntimeError:
                pass
            self.assertEqual(await reserve(),"rate_limited")
            for _ in range(3):
                with psycopg.connect(owner,autocommit=True) as conn:
                    conn.execute("UPDATE demo_quota.admissions SET admitted_at=admitted_at-interval '61 seconds'")
                self.assertEqual(await reserve(),"allowed")
            self.assertEqual(await reserve(),"quota_exhausted")
            with psycopg.connect(owner,autocommit=True) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM demo_quota.admissions").fetchone()[0],5)
                conn.execute("UPDATE demo_quota.admissions SET admitted_at=admitted_at-interval '24 hours'")
            self.assertEqual(await reserve(),"allowed")
        asyncio.run(exercise())
        with psycopg.connect(runtime,autocommit=True) as conn:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                conn.execute("DELETE FROM demo_quota.admissions")
