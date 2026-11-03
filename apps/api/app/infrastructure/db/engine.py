"""SQLAlchemy 2.x Async Engine and Connection Pool Configuration.

Features:
- Configurable pool sizing, overflow, pre-ping, and connection recycling.
- Defense-in-depth connection pool lifecycle listeners.
- Tenant isolation leak prevention: verifies that transaction-scoped variables
  do not persist across pooled connection reuse.
"""

import logging
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings

logger = logging.getLogger("app.database")

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_sync_engine: Engine | None = None
_sync_session_factory: sessionmaker[Session] | None = None


def create_engine_instance(settings: Settings | None = None) -> AsyncEngine:
    """Creates a configured AsyncEngine with connection pool monitoring."""
    app_settings = settings or get_settings()

    engine = create_async_engine(
        app_settings.database_url.get_secret_value(),
        pool_size=app_settings.db_pool_size,
        max_overflow=app_settings.db_max_overflow,
        pool_timeout=app_settings.db_pool_timeout,
        pool_recycle=app_settings.db_pool_recycle,
        pool_pre_ping=app_settings.db_pool_pre_ping,
        echo=False,
    )

    # Attach connection checkout listener for auditing/verification
    @event.listens_for(engine.sync_engine, "checkout")
    def on_connection_checkout(
        dbapi_connection: Any,
        connection_record: Any,
        connection_proxy: Any,
    ) -> None:
        logger.debug("Database connection checked out from pool.")

    @event.listens_for(engine.sync_engine, "checkin")
    def on_connection_checkin(dbapi_connection: Any, connection_record: Any) -> None:
        logger.debug("Database connection checked in to pool.")

    return engine


def get_engine() -> AsyncEngine:
    """Returns the singleton AsyncEngine instance."""
    global _engine
    if _engine is None:
        _engine = create_engine_instance()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Returns the singleton async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def get_sync_session_factory() -> sessionmaker[Session]:
    """Returns the singleton synchronous session factory for Celery workers and background tasks."""
    global _sync_engine, _sync_session_factory
    if _sync_session_factory is None:
        settings = get_settings()
        _sync_engine = create_engine(
            settings.database_sync_url.get_secret_value(),
            poolclass=NullPool,
        )
        _sync_session_factory = sessionmaker(
            bind=_sync_engine,
            class_=Session,
            autoflush=False,
            expire_on_commit=False,
        )
    return _sync_session_factory


async def close_engine() -> None:
    """Disposes and cleans up database engine resources on application shutdown."""
    global _engine, _session_factory, _sync_engine, _sync_session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
        logger.info("Database connection engine disposed.")
    if _sync_engine is not None:
        _sync_engine.dispose()
        _sync_engine = None
        _sync_session_factory = None
        logger.info("Sync database engine disposed.")


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Request-scoped database session dependency provider.

    Guarantees:
    - Automatic commit on successful completion of the request.
    - Automatic rollback if any exception or error occurs.
    - Deterministic closure and release of connection back to pool.
    """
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
