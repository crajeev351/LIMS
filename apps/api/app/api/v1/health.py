"""Health, readiness, and liveness endpoints for infrastructure verification."""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.common.deps import get_app_settings
from app.core.config import Settings
from app.infrastructure.db.engine import get_engine
from app.infrastructure.redis.client import ping_redis

logger = logging.getLogger("app.health")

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
    _settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Readiness probe verifying backing dependencies without leaking infrastructure details."""
    db_status = "down"
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_status = "up"
    except Exception as exc:
        logger.warning("Readiness probe database check failed: %s", str(exc))
        db_status = "down"

    redis_ok = await ping_redis(db=0)
    cache_status = "up" if redis_ok else "down"

    services: dict[str, str] = {
        "database": db_status,
        "cache": cache_status,
    }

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
