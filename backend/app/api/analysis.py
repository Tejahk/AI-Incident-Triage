"""Operator-only analysis endpoints; inference is queued, never executed by API."""
import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.operations import Context, IncidentId, Cursor, Limit, call
from app.analysis import storage

router = APIRouter(prefix="/api/ops/incidents", tags=["analysis"])
AnalysisId = Annotated[int, Path(ge=1, le=9223372036854775807)]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Literal["accepted", "rejected"]
    notes: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]


@router.get("/{incident_id}/analyses")
def history(incident_id: IncidentId, context: Context, before: Cursor=None, limit: Limit=10):
    return call(storage.history,*context,incident_id,before,limit)


@router.post("/{incident_id}/analyses", status_code=202)
def enqueue(incident_id: IncidentId, context: Context):
    try:
        return call(storage.enqueue,*context,incident_id)
    except storage.Disabled:
        raise HTTPException(403,"Analysis disabled for this origin") from None
    except storage.QueueFull:
        raise HTTPException(429,"Analysis queue temporarily full",headers={"Retry-After":"10"}) from None


@router.post("/{incident_id}/analyses/{analysis_id}/review")
async def review(incident_id: IncidentId, analysis_id: AnalysisId, context: Context, request: Request):
    if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json" or request.headers.get("content-encoding","identity").lower()!="identity":
        raise HTTPException(415,"Expected uncompressed application/json")
    body = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body)+len(chunk)>8192:
                    raise HTTPException(413,"Review body too large")
                body.extend(chunk)
        change = Review.model_validate_json(body)
        if "\x00" in change.notes:
            raise ValueError
    except TimeoutError:
        raise HTTPException(408,"Request body timeout") from None
    except (ValidationError,ValueError):
        raise HTTPException(422,"Invalid review") from None
    return await run_in_threadpool(call,storage.review,*context,incident_id,analysis_id,change.decision,change.notes)
