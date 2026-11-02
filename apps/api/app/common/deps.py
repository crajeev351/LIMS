"""Shared FastAPI dependency injection providers.

Centralizes configuration, database sessions, cache connections, and request context.
"""

from collections.abc import AsyncGenerator
from typing import Any

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import REQUEST_ID_CTX
from app.infrastructure.db.engine import get_session_factory


def get_app_settings() -> Settings:
    """Dependency provider for cached application settings."""
    return get_settings()


def get_current_request_id() -> str:
    """Dependency provider for the current request correlation ID."""
    return REQUEST_ID_CTX.get()


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Request-scoped database session dependency provider with automatic commit/rollback."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_redis_client(
    _settings: Settings = Depends(get_app_settings),
) -> AsyncGenerator[Any, None]:
    """Stub Redis client dependency provider.

    Full implementation with Redis async connection pool delivered in Level L0.5.
    """
    yield None
