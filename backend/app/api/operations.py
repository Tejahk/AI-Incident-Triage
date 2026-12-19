"""Operator-only API. Collector credentials cannot read or mutate records."""
import asyncio
import secrets
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Path, Response
from pydantic import ValidationError
from psycopg_pool import PoolTimeout, TooManyRequests
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings,get_settings
from app.incidents import operations as ops

router=APIRouter(prefix="/api/ops",tags=["operations"])
Limit=Annotated[int,Query(ge=1,le=100)]
Cursor=Annotated[int|None,Query(ge=1,le=9223372036854775807)]
IncidentStatus=Literal["open","in_progress","resolved"]
Kind=Literal["log","metric","trace"]


async def operations_context(request: Request,response: Response,settings: Annotated[Settings,Depends(get_settings)]):
    configured=[("real",settings.ops_real_token.get_secret_value()),("simulated",settings.ops_simulated_token.get_secret_value())]
    collectors=[settings.telemetry_real_token.get_secret_value(),settings.telemetry_simulated_token.get_secret_value()]
    scheme,_,token=request.headers.get("authorization","").partition(" ")
    origin=None
    for scope,secret in configured:
        if (scheme.lower()=="bearer" and len(secret)>=32 and secrets.compare_digest(token.encode(),secret.encode())
                and all(not other or not secrets.compare_digest(secret.encode(),other.encode()) for other in collectors+[s for o,s in configured if o!=scope])):
            origin=scope
    if origin is None:
        raise HTTPException(401,"Invalid operations credentials",headers={"WWW-Authenticate":"Bearer"})
    # Separate pool and nonwaiting bound so dashboard traffic cannot exhaust ingestion pool.
    if request.app.state.ops_inflight>=4:
        raise HTTPException(503,"Operations temporarily unavailable",headers={"Retry-After":"1"})
    response.headers["Cache-Control"]="no-store"
    request.app.state.ops_inflight+=1
    try:
        yield settings.model_copy(update={"db_pool_size":2,"ingest_concurrency":4}),origin
    finally:
        request.app.state.ops_inflight-=1


Context=Annotated[tuple,Depends(operations_context)]


def call(fn,*args):
    try:
        return fn(*args)
    except ops.NotFound:
        raise HTTPException(404,"Incident not found") from None
    except ops.InvalidTransition:
        raise HTTPException(409,"Invalid incident transition") from None
    except (psycopg.Error,PoolTimeout,TooManyRequests):
        raise HTTPException(503,"Operations temporarily unavailable",headers={"Retry-After":"1"}) from None


@router.get("/session")
def session(context: Context):
    return {"origin":context[1]}


@router.get("/summary")
def summary(context: Context):
    return call(ops.summary,*context)


@router.get("/telemetry")
def telemetry(context: Context,limit: Limit=25,before: Cursor=None,kind: Kind|None=None,
              source: Annotated[str|None,Query(max_length=100)]=None,
              q: Annotated[str|None,Query(min_length=1,max_length=100)]=None,
              trace_id: Annotated[str|None,Query(pattern=r"^[0-9a-f]{32}$")]=None):
    if any(value is not None and "\x00" in value for value in (source,q)):
        raise HTTPException(422,"Invalid search text")
    return call(ops.telemetry_page,*context,limit,before,kind,source,q,trace_id)


@router.get("/incidents")
def incidents(context: Context,limit: Limit=25,before: Cursor=None,status: IncidentStatus|None=None,severity: ops.Severity|None=None):
    return call(ops.incident_page,*context,limit,before,status,severity)


IncidentId=Annotated[int,Path(ge=1,le=9223372036854775807)]


@router.get("/incidents/{incident_id}")
def detail(incident_id: IncidentId,context: Context):
    return call(ops.incident_detail,*context,incident_id)


@router.get("/incidents/{incident_id}/timeline")
def timeline(incident_id: IncidentId,context: Context,limit: Limit=25,before: Cursor=None):
    return call(ops.timeline_page,*context,incident_id,limit,before)


@router.post("/incidents/{incident_id}/workflow")
async def workflow(incident_id: IncidentId,request: Request,context: Context):
    if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json" or request.headers.get("content-encoding","identity").lower()!="identity":
        raise HTTPException(415,"Expected uncompressed application/json")
    body=bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body)+len(chunk)>8192:
                    raise HTTPException(413,"Workflow body too large")
                body.extend(chunk)
        change=ops.Workflow.model_validate_json(body)
    except TimeoutError:
        raise HTTPException(408,"Request body timeout") from None
    except ValidationError:
        raise HTTPException(422,"Invalid workflow request") from None
    return await run_in_threadpool(call,ops.workflow,*context,incident_id,change)
