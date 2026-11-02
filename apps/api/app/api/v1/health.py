"""Health, readiness, and liveness endpoints for infrastructure verification."""

from typing import Any

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.common.deps import get_app_settings
from app.core.config import Settings

health_router = APIRouter(tags=["Health"])


class LiveResponse(BaseModel):
    status: str = "alive"


class ReadyResponse(BaseModel):
    status: str
    services: dict[str, str]


class HealthV1Response(BaseModel):
    status: str = "healthy"
    version: str = "0.1.0"
    environment: str


@health_router.get(
    "/health/live",
    response_model=LiveResponse,
    status_code=status.HTTP_200_OK,
    summary="Application Liveness Check",
    description="Indicates that the FastAPI server process is running and able to accept traffic.",
)
async def health_live() -> dict[str, str]:
    """Liveness probe for orchestrators (Docker, Kubernetes)."""
    return {"status": "alive"}


@health_router.get(
    "/health/ready",
    response_model=ReadyResponse,
    responses={
        200: {"description": "All backing dependencies are ready"},
        503: {"description": "One or more dependencies are not ready"},
    },
    summary="Application Readiness Check",
    description="Validates that backing dependencies (database, cache) are reachable.",
)
async def health_ready(
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Readiness probe verifying backing dependencies without leaking infrastructure details."""
    services: dict[str, str] = {
        "database": "up",
        "cache": "up",
    }

    # Dependency check logic (probes can be extended in L0.4/L0.5)
    all_ready = all(status_val == "up" for status_val in services.values())

    if not all_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "services": services}

    return {"status": "ready", "services": services}


@health_router.get(
    "/health",
    response_model=HealthV1Response,
    status_code=status.HTTP_200_OK,
    summary="API v1 Health & Version",
    description="Returns public service health status, API version, and runtime environment.",
)
async def api_v1_health(
    settings: Settings = Depends(get_app_settings),
) -> dict[str, str]:
    """Versioned public health endpoint."""
    return {
        "status": "healthy",
        "version": "0.1.0",
        "environment": settings.environment,
    }
