"""Async Redis Client Connection Management with Connection Pooling.

Provides managed connection pools for application cache (DB 0), rate limiting (DB 3),
and temporary state (DB 4), with automated connection recycling and graceful disposal.
"""

import logging
import urllib.parse
from collections.abc import AsyncGenerator

import redis.asyncio as aioredis
from redis.asyncio.connection import ConnectionPool

from app.core.config import Settings, get_settings

logger = logging.getLogger("app.redis")

_pools: dict[int, ConnectionPool] = {}
_clients: dict[int, aioredis.Redis] = {}


def get_redis_pool(db: int = 0, settings: Settings | None = None) -> ConnectionPool:
    """Returns or creates a singleton ConnectionPool for the requested logical database."""
    global _pools
    if db not in _pools:
        app_settings = settings or get_settings()
        url = app_settings.redis_url.get_secret_value()
        parsed = urllib.parse.urlparse(url)
        # Avoid Windows IPv6 resolution latency by normalizing localhost to 127.0.0.1
        hostname = "127.0.0.1" if parsed.hostname in ("localhost", None) else parsed.hostname
        port = f":{parsed.port}" if parsed.port else ""
        auth = ""
        if parsed.password:
            user = f"{parsed.username}:" if parsed.username else ":"
            auth = f"{user}{parsed.password}@"
        clean_url = f"{parsed.scheme}://{auth}{hostname}{port}/{db}"
        _pools[db] = ConnectionPool.from_url(
            clean_url,
            max_connections=20,
            decode_responses=True,
            socket_timeout=5.0,
            socket_connect_timeout=5.0,
        )
    return _pools[db]


def get_redis_client(db: int = 0) -> aioredis.Redis:
    """Returns an async Redis client for the requested logical database index."""
    global _clients
    if db not in _clients:
        pool = get_redis_pool(db=db)
        _clients[db] = aioredis.Redis(connection_pool=pool)
    return _clients[db]


async def close_redis_clients() -> None:
    """Gracefully closes all Redis connection pools and clients on application shutdown."""
    global _clients, _pools
    for db, client in list(_clients.items()):
        try:
            await client.aclose()
        except Exception as exc:
            logger.warning("Error closing Redis client for DB %d: %s", db, exc)
    _clients.clear()

    for db, pool in list(_pools.items()):
        try:
            await pool.disconnect()
        except Exception as exc:
            logger.warning("Error disconnecting Redis pool for DB %d: %s", db, exc)
    _pools.clear()
    logger.info("All Redis connection pools closed.")


async def ping_redis(db: int = 0) -> bool:
    """Verifies Redis responsiveness with a lightweight PING command."""
    try:
        client = get_redis_client(db=db)
        response = await client.ping()
        return bool(response)
    except Exception as exc:
        logger.warning("Redis health check failed for DB %d: %s", db, exc)
        return False


async def get_redis_dependency() -> AsyncGenerator[aioredis.Redis, None]:
    """FastAPI request dependency yielding the primary application cache client."""
    client = get_redis_client(db=0)
    yield client
