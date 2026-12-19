import secrets
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.telemetry.models import Batch
from app.telemetry.storage import EventConflict, store_batch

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


@router.post("/ingest")
async def ingest(request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    origin = authenticate(request, settings)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise HTTPException(415, "Compressed requests are not supported")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Telemetry batch too large")
        body.extend(chunk)
    try:
        batch = Batch.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid telemetry batch") from None
    try:
        inserted, duplicates = await run_in_threadpool(store_batch, settings, origin, batch)
    except EventConflict:
        raise HTTPException(409, "Event ID already exists with different payload") from None
    except (psycopg.Error, UnicodeError):
        raise HTTPException(503, "Telemetry storage unavailable") from None
    return {"origin": origin, "inserted": inserted, "duplicates": duplicates}
