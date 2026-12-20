from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders

from app.telemetry.storage import close_pools
from app.telemetry.diagnostics import RejectionCounters

from app.api.health import router as health_router
from app.api.telemetry import router as telemetry_router
from app.api.operations import router as operations_router
from app.api.analysis import router as analysis_router
from app.api.simulation import router as simulation_router


@asynccontextmanager
async def lifespan(app):
    yield
    close_pools()


class PrivateApiResponses:
    """No cache for API data or errors, without buffering streaming bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)

        async def private_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        return await self.app(scope, receive, private_send)


def create_app() -> FastAPI:
    app = FastAPI(title="Incident Triage API", version="0.7.0", lifespan=lifespan)
    app.add_middleware(PrivateApiResponses)
    app.state.ingest_inflight = 0
    app.state.ops_inflight = 0
    app.state.ingest_rejections = RejectionCounters()
    app.include_router(health_router)
    app.include_router(telemetry_router)
    app.include_router(operations_router)
    app.include_router(analysis_router)
    app.include_router(simulation_router)

    return app


app = create_app()
