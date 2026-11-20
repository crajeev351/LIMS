"""Shared FastAPI dependency injection providers.

Centralizes configuration, database sessions, cache connections, and request context.
"""

import uuid
from collections.abc import AsyncGenerator

import redis.asyncio as aioredis
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import REQUEST_ID_CTX
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.redis.client import get_redis_client as get_redis_instance
from app.infrastructure.storage.service import S3StorageService, get_storage_service
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)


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


async def get_redis_client() -> AsyncGenerator[aioredis.Redis, None]:
    """Request-scoped Redis client dependency provider (DB 0: Application Cache)."""
    client = get_redis_instance(db=0)
    yield client


def get_storage() -> S3StorageService:
    """Dependency provider for S3-compatible object storage service."""
    return get_storage_service()


# Backward-compatible convenience aliases
get_db = get_db_session


async def get_current_tenant_id(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
) -> uuid.UUID:
    """Dependency provider for current tenant ID from authenticated context."""
    return context.membership.tenant_id


async def get_current_user_id(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
) -> uuid.UUID:
    """Dependency provider for current user ID from authenticated context."""
    return context.user.id
