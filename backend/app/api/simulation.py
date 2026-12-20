"""Simulated operators only. Bounded server-authored telemetry."""
import asyncio

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError
from psycopg_pool import PoolTimeout, TooManyRequests
from starlette.concurrency import run_in_threadpool

from app.api.operations import Context
from app.incidents.operations import NotFound, InvalidTransition
from app.simulation.service import Change, change, list_runs
from app.telemetry.queue import RateLimited, QueueFull
from app.telemetry.storage import EventConflict

router = APIRouter(prefix="/api/ops", tags=["simulation"])


def only_simulated(context):
    cfg, origin = context
    if origin != "simulated":
        raise HTTPException(403, "Simulator requires simulated operator credentials")
    return cfg


def execute(fn, *args):
    try:
        return fn(*args)
    except NotFound:
        raise HTTPException(404, "Simulation run not found") from None
    except (InvalidTransition, EventConflict):
        raise HTTPException(409, "Conflicting simulation request") from None
    except RateLimited:
        raise HTTPException(429, "Simulator rate limit; retry later", headers={"Retry-After":"10"}) from None
    except (QueueFull, psycopg.Error, PoolTimeout, TooManyRequests):
        raise HTTPException(503, "Simulator temporarily unavailable", headers={"Retry-After":"1"}) from None


@router.get("/simulations")
def simulations(context: Context):
    return execute(list_runs, only_simulated(context))


@router.post("/simulate", status_code=202)
async def simulate(request: Request, response: Response, context: Context):
    cfg = only_simulated(context)
    if (request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
            or request.headers.get("content-encoding", "identity").lower() != "identity"):
        raise HTTPException(415, "Expected uncompressed application/json")
    body = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body) + len(chunk) > 2048:
                    raise HTTPException(413, "Simulation request too large")
                body.extend(chunk)
        command = Change.model_validate_json(body)
    except TimeoutError:
        raise HTTPException(408, "Request body timeout") from None
    except ValidationError:
        raise HTTPException(422, "Invalid simulation request") from None
    result = await run_in_threadpool(execute, change, cfg, command)
    if command.action == "reset":
        response.status_code = 200
    return result
