"""Standalone scenario-only API. Does not mount operations or ingestion routers."""
import asyncio
import hashlib
import json
import os
import re
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from app.analysis.diagnostics import diagnostic_options
from app.analysis.evidence import snapshot
from app.analysis.provider import SYSTEM, analyze, gemini_schema, model_input
from app.public_demo.diagnostics import LOG, Progress, provider_failed
from app.public_demo.quota import PostgresQuota

# Normalize newline encoding so Windows-built demo artifacts match Linux.
FIXTURE_BYTES = (Path(__file__).parents[1] / "simulation/scenarios.json").read_text(encoding="utf-8").encode("utf-8")
FIXTURE_HASH = hashlib.sha256(FIXTURE_BYTES).hexdigest()
SCENARIOS = json.loads(FIXTURE_BYTES)
PUBLIC_ORIGIN = "https://tejahk.github.io"
MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class DemoSettings:
    key: SecretStr = field(default_factory=lambda: SecretStr(""))
    dsn: SecretStr = field(default_factory=lambda: SecretStr(""))
    enabled: bool = False
    origin: str = PUBLIC_ORIGIN
    diagnostic_only: bool = False
    ai_provider: str = "gemini"
    ai_timeout_seconds: float = 15
    ai_api_key: SecretStr = field(default_factory=lambda: SecretStr(""))

    @property
    def ai_gemini_api_key(self):
        return self.key

    def analysis_allowed(self, origin):
        return self.enabled and not self.diagnostic_only and origin == "simulated"

    @classmethod
    def from_env(cls):
        origin = os.getenv("DEMO_ALLOWED_ORIGIN", PUBLIC_ORIGIN)
        if origin != PUBLIC_ORIGIN and (not re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", origin)
                                        or int(origin.rsplit(":", 1)[1]) > 65535):
            raise RuntimeError("Invalid demo origin")
        key = SecretStr(os.getenv("DEMO_GEMINI_API_KEY", ""))
        dsn = SecretStr(os.getenv("DEMO_QUOTA_DSN", ""))
        diagnostic_only = os.getenv("DEMO_DIAGNOSTIC_ONLY") == "1"
        enabled = (not diagnostic_only and os.getenv("DEMO_FREE_TIER_CONFIRMED") == "1"
                   and bool(key.get_secret_value()) and bool(dsn.get_secret_value()))
        return cls(key=key, dsn=dsn, enabled=enabled, origin=origin, diagnostic_only=diagnostic_only)


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scenario: Literal["db_timeout", "memory_pressure", "service_cascade"]


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate")
        result[key] = value
    return result


def scenario_evidence(scenario):
    # IDs are stable 1-based fixture positions, never browser or database IDs.
    events = SCENARIOS[scenario]["events"]
    if not 1 <= len(events) <= 12:
        raise ValueError("Invalid fixture")
    evidence = snapshot([{"event_pk": index, "source": event["source"],
                          "kind": event["kind"], "payload": event}
                         for index, event in enumerate(events, 1)])
    # Bound the complete set of server-generated prompt/schema bytes; the
    # provider's existing generation config caps output at 1800 tokens.
    if len(evidence) != len(events) or len((SYSTEM + model_input(evidence)
                                           + json.dumps(gemini_schema())).encode()) > 12000:
        raise ValueError("Evidence budget exceeded")
    return evidence


def reply(status, data):
    return JSONResponse(data, status_code=status, headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    })


def create_app(config=None, quota=None):
    cfg = config or DemoSettings.from_env()
    gate = quota if quota is not None else PostgresQuota(cfg.dsn.get_secret_value())

    @asynccontextmanager
    async def lifespan(_app):
        if cfg.diagnostic_only:
            # No keys, DSNs, paths, exception contents or evidence in these logs.
            LOG.info("public_demo mode=probe stage=runtime python=%d.%d.%d psycopg=%s libpq=%d implementation=%s",
                     *sys.version_info[:3], psycopg.__version__, psycopg.pq.version(), psycopg.pq.__impl__)
            progress = Progress(mode="probe")
            try:
                snapshots = [scenario_evidence(scenario) for scenario in SCENARIOS]
                progress.report()
                progress.stage = "evidence_sufficiency"
                progress.report("ok" if all(diagnostic_options(evidence) for evidence in snapshots)
                                else "local_abstention")
            except Exception as exc:
                progress.failed(exc)
            if not cfg.dsn.get_secret_value():
                Progress(mode="probe", stage="configuration").report("missing_quota_dsn")
            else:
                await gate.probe()
        yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[cfg.origin],
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                       allow_credentials=False, max_age=300)
    busy = asyncio.Lock()

    @app.get("/v1/ready")
    async def readiness(request: Request):
        # Lightweight process readiness only: no database, quota or model I/O.
        if request.headers.get("origin") != cfg.origin:
            return reply(403, {"error": "origin_denied"})
        if request.query_params:
            return reply(400, {"error": "invalid_request"})
        if not cfg.enabled or cfg.diagnostic_only:
            return reply(503, {"error": "disabled"})
        return reply(200, {"status": "ready"})

    @app.post("/v1/analyze")
    async def inference(request: Request):
        # Origin is an additional browser check, not authentication or bot protection.
        if request.headers.get("origin") != cfg.origin:
            return reply(403, {"error": "origin_denied"})
        if request.query_params:
            return reply(400, {"error": "invalid_request"})
        if not cfg.enabled or cfg.diagnostic_only:
            return reply(503, {"error": "disabled"})
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json" or request.headers.get("content-encoding", "identity").lower() != "identity":
            return reply(415, {"error": "invalid_content_type"})
        if busy.locked():
            return reply(429, {"error": "busy"})
        async with busy:
            try:
                async with asyncio.timeout(3):
                    body = bytearray()
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > 256:
                            return reply(413, {"error": "body_too_large"})
                        body.extend(chunk)
                    parsed = ScenarioRequest.model_validate(json.loads(body, object_pairs_hook=unique_object))
            except (ValueError, ValidationError, UnicodeError, TimeoutError, ClientDisconnect):
                return reply(400, {"error": "invalid_request"})
            progress = Progress()

            def log_provider_failure(category, status, attempts):
                provider_failed(parsed.scenario, category, status, attempts)

            try:
                evidence = scenario_evidence(parsed.scenario)
                progress.stage = "evidence_sufficiency"
                async with asyncio.timeout(23):
                    if not diagnostic_options(evidence):
                        progress.stage = "local_abstention"
                        result = await analyze(cfg, "gemini", MODEL, evidence, "simulated", max_attempts=1,
                                               on_failure=log_provider_failure)
                    else:
                        progress.stage = "quota_admission"
                        async with gate.admit(progress) as code:
                            if code != "allowed":
                                return reply(429, {"error": code if code in {"busy", "quota_exhausted", "rate_limited"} else "busy"})
                            progress.stage = "provider_analysis"
                            result = await analyze(cfg, "gemini", MODEL, evidence, "simulated", max_attempts=1,
                                                   on_failure=log_provider_failure)
                progress.stage = "response_validation"
                if result.status == "failed" or result.result is None:
                    code = result.error if result.error in {"provider_quota_exhausted", "invalid_structured_output", "provider_timeout"} else "provider_unavailable"
                    return reply(503, {"error": code})
                return reply(200, {"scenario": parsed.scenario, "fixture_hash": FIXTURE_HASH,
                                   "inference_kind": result.kind, "status": result.status,
                                   "result": result.result, "evidence": evidence,
                                   "model": result.model, "latency_ms": result.latency_ms,
                                   "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                                   "provider_attempts": result.attempts})
            except Exception as exc:
                # Only fixed stage/category/SQLSTATE; never raw exception details.
                progress.failed(exc)
                return reply(503, {"error": "unavailable"})
    return app


app = create_app()
