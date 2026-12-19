from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.telemetry.storage import close_pools
from app.telemetry.diagnostics import RejectionCounters

from app.api.health import router as health_router
from app.api.telemetry import router as telemetry_router
from app.api.operations import router as operations_router
from app.api.analysis import router as analysis_router


@asynccontextmanager
async def lifespan(app):
    yield
    close_pools()


def create_app() -> FastAPI:
    app = FastAPI(title="Incident Triage API", version="0.4.0", lifespan=lifespan)
    app.state.ingest_inflight = 0
    app.state.ops_inflight = 0
    app.state.ingest_rejections = RejectionCounters()
    app.include_router(health_router)
    app.include_router(telemetry_router)
    app.include_router(operations_router)
    app.include_router(analysis_router)

    return app


app = create_app()
