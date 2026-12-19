from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.telemetry import router as telemetry_router


def create_app() -> FastAPI:
    app = FastAPI(title="Incident Triage API", version="0.2.0")
    app.include_router(health_router)
    app.include_router(telemetry_router)
    return app


app = create_app()
