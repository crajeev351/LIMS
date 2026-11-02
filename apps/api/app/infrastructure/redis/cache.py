"""Tenant-aware Redis Caching Layer.

Enforces structured key prefixes to ensure data isolation between tenants,
provides JSON serialization/deserialization, and non-blocking key pattern invalidation.
"""

import json
import logging
import uuid
from typing import Any

from app.infrastructure.redis.client import get_redis_client

logger = logging.getLogger("app.cache")


def format_tenant_key(tenant_id: uuid.UUID | str, namespace: str, key: str) -> str:
    """Constructs a strictly namespaced tenant cache key: tenant:{tenant_id}:{namespace}:{key}."""
    return f"tenant:{str(tenant_id).strip()}:{namespace.strip()}:{key.strip()}"


def format_platform_key(namespace: str, key: str) -> str:
    """Constructs a platform-level cache key: platform:{namespace}:{key}."""
    return f"platform:{namespace.strip()}:{key.strip()}"


async def get_json(key: str, db: int = 0) -> Any | None:
    """Retrieves and deserializes a JSON cached value."""
    client = get_redis_client(db=db)
    raw = await client.get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except Exception as exc:
        logger.warning("Failed to parse cached JSON for key '%s': %s", key, exc)
        return None


async def set_json(key: str, value: Any, ttl_seconds: int = 300, db: int = 0) -> bool:
    """Serializes and caches a Python object as JSON with a mandatory TTL."""
    client = get_redis_client(db=db)
    serialized = json.dumps(value)
    result = await client.set(key, serialized, ex=ttl_seconds)
    return bool(result)


async def delete_key(key: str, db: int = 0) -> bool:
    """Deletes a single key from Redis."""
    client = get_redis_client(db=db)
    deleted_count = await client.delete(key)
    return deleted_count > 0


async def invalidate_pattern(pattern: str, db: int = 0) -> int:
    """Non-blocking invalidation of keys matching pattern using SCAN iterator."""
    client = get_redis_client(db=db)
    count = 0
    keys_to_delete: list[str] = []

    async for key in client.scan_iter(match=pattern, count=100):
        keys_to_delete.append(key)
        if len(keys_to_delete) >= 100:
            deleted = await client.delete(*keys_to_delete)
            count += deleted
            keys_to_delete.clear()

    if keys_to_delete:
        deleted = await client.delete(*keys_to_delete)
        count += deleted

    logger.debug("Invalidated %d keys matching pattern '%s'", count, pattern)
    return count
