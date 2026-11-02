"""Pytest shared test fixtures and lifecycle hooks."""

from collections.abc import AsyncGenerator

import pytest

from app.infrastructure.db.engine import close_engine
from app.infrastructure.redis.client import close_redis_clients


@pytest.fixture(autouse=True)
async def reset_database_engine() -> AsyncGenerator[None, None]:
    """Ensures database engine and connection pools are properly disposed per test.

    This prevents asyncpg 'Event loop is closed' errors caused by pytest-asyncio
    cycling event loops across individual test functions.
    """
    yield
    await close_engine()
    await close_redis_clients()
