from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.database import check_database

router = APIRouter(prefix="/api/health", tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["connected", "unavailable"]


@router.get("/live", response_model=Liveness)
def liveness(response: Response) -> Liveness:
    response.headers["Cache-Control"] = "no-store"
    return Liveness()


@router.get("", response_model=Readiness, responses={503: {"model": Readiness}})
def readiness(
    response: Response, settings: Annotated[Settings, Depends(get_settings)]
) -> Readiness:
    response.headers["Cache-Control"] = "no-store"
    if check_database(settings):
        return Readiness(status="ok", database="connected")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(status="unavailable", database="unavailable")
