import asyncio
import secrets
from uuid import UUID
from typing import Annotated

import psycopg
from psycopg_pool import PoolTimeout, TooManyRequests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.telemetry.models import Batch
from app.telemetry.storage import EventConflict, store_batch, pool_stats
from app.telemetry.queue import QueueFull, RateLimited, enqueue, rate_limit, job_status, monitor

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])
MAX_BODY_BYTES = 256 * 1024


def authenticate(request: Request, settings: Settings) -> str:
    real = settings.telemetry_real_token.get_secret_value()
    simulated = settings.telemetry_simulated_token.get_secret_value()
    if real and simulated and secrets.compare_digest(real.encode(), simulated.encode()):
        raise HTTPException(503, "Telemetry authentication misconfigured")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        for origin, configured in (("real", real), ("simulated", simulated)):
            if len(configured) >= 32 and secrets.compare_digest(token.encode(), configured.encode()):
                return origin
    raise HTTPException(401, "Invalid collector credentials", headers={"WWW-Authenticate": "Bearer"})


def overloaded():
    return HTTPException(503, "Ingestion temporarily unavailable", headers={"Retry-After": "1"})


def rejection(request, origin, reason, status=503, detail="Ingestion temporarily unavailable"):
    request.app.state.ingest_rejections.record(origin, reason)
    headers = {"X-Ingest-Rejection": reason}
    if status in (429, 503):
        headers["Retry-After"] = "1"
    return HTTPException(status, detail, headers=headers)


async def handle_ingest(request, settings, queued):
    origin = authenticate(request, settings)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise HTTPException(415, "Compressed requests are not supported")
    # Nonwaiting per-process admission; bound body buffering and DB waiters.
    if request.app.state.ingest_inflight >= settings.ingest_concurrency:
        raise rejection(request, origin, "inflight_limit")
    request.app.state.ingest_inflight += 1
    try:
        await run_in_threadpool(rate_limit, settings, origin)
        body = bytearray()
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    raise HTTPException(413, "Telemetry batch too large")
                body.extend(chunk)
        try:
            batch = Batch.model_validate_json(body)
        except ValidationError:
            raise HTTPException(422, "Invalid telemetry batch") from None
        if queued:
            return await run_in_threadpool(enqueue, settings, origin, batch)
        inserted, duplicates = await run_in_threadpool(store_batch, settings, origin, batch)
        return {"origin": origin, "inserted": inserted, "duplicates": duplicates}
    except RateLimited:
        raise rejection(request, origin, "rate_limit", 429, "Collector rate limit exceeded") from None
    except PoolTimeout:
        raise rejection(request, origin, "pool_timeout") from None
    except TooManyRequests:
        raise rejection(request, origin, "pool_wait_limit") from None
    except QueueFull:
        raise rejection(request, origin, "queue_capacity") from None
    except psycopg.errors.LockNotAvailable:
        raise rejection(request, origin, "db_lock_timeout") from None
    except psycopg.errors.DeadlockDetected:
        raise rejection(request, origin, "db_deadlock") from None
    except psycopg.errors.QueryCanceled:
        raise rejection(request, origin, "db_statement_timeout") from None
    except psycopg.OperationalError:
        raise rejection(request, origin, "db_unavailable") from None
    except psycopg.Error:
        raise rejection(request, origin, "db_error") from None
    except UnicodeError:
        raise rejection(request, origin, "storage_encoding") from None
    except TimeoutError:
        raise rejection(request, origin, "body_timeout", 408, "Request body timeout") from None
    except EventConflict:
        raise HTTPException(409, "Event ID already exists with different payload") from None
    finally:
        request.app.state.ingest_inflight -= 1


@router.post("/ingest")
async def ingest(request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    return await handle_ingest(request, settings, False)


@router.post("/ingest/async", status_code=202)
async def ingest_async(request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    return await handle_ingest(request, settings, True)


@router.get("/jobs/{job_id}")
def get_job(job_id: UUID, request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    origin = authenticate(request, settings)
    try:
        job = job_status(settings, origin, job_id)
    except (PoolTimeout, TooManyRequests, psycopg.Error):
        raise overloaded() from None
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/monitor")
def get_monitor(request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    origin = authenticate(request, settings)
    try:
        result = monitor(settings, origin)
        result["api_process"] = {
            "origin_rejections_since_start": request.app.state.ingest_rejections.snapshot(origin),
            "inflight": request.app.state.ingest_inflight,
            "pool": pool_stats(settings),
        }
        return result
    except (PoolTimeout, TooManyRequests, psycopg.Error):
        raise overloaded() from None
