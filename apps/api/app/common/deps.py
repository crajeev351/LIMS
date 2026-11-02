"""Shared FastAPI dependency injection providers.

Centralizes configuration, database sessions, cache connections, and request context.
"""

from collections.abc import AsyncGenerator
from typing import Any

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.core.logging import REQUEST_ID_CTX


def get_app_settings() -> Settings:
    """Dependency provider for cached application settings."""
    return get_settings()


def get_current_request_id() -> str:
    """Dependency provider for the current request correlation ID."""
    return REQUEST_ID_CTX.get()


async def get_db_session(
    _settings: Settings = Depends(get_app_settings),
) -> AsyncGenerator[Any, None]:
    """Stub database session dependency provider.

    Full implementation with SQLAlchemy async session and RLS context delivered in Level L0.4.
    """
    yield None


async def get_redis_client(
    _settings: Settings = Depends(get_app_settings),
) -> AsyncGenerator[Any, None]:
    """Stub Redis client dependency provider.

    Full implementation with Redis async connection pool delivered in Level L0.5.
    """
    yield None
