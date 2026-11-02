"""Unit and integration tests for Redis client, caching layer, and rate limiter."""

import asyncio
import uuid

import pytest

from app.infrastructure.redis.cache import (
    delete_key,
    format_tenant_key,
    get_json,
    invalidate_pattern,
    set_json,
)
from app.infrastructure.redis.client import ping_redis
from app.infrastructure.redis.rate_limiter import SlidingWindowRateLimiter


@pytest.mark.asyncio
async def test_redis_connection_ping() -> None:
    """Verifies that Redis is reachable and responds to PING."""
    is_live = await ping_redis(db=0)
    assert is_live is True


@pytest.mark.asyncio
async def test_cache_json_crud_and_expiration() -> None:
    """Verifies JSON caching serialization, retrieval, and deletion."""
    test_key = f"test:cache:{uuid.uuid4()}"
    test_data = {"user_id": "usr_123", "roles": ["admin"], "active": True}

    # Set cache
    success = await set_json(test_key, test_data, ttl_seconds=60)
    assert success is True

    # Retrieve cache
    cached = await get_json(test_key)
    assert cached == test_data

    # Delete cache
    deleted = await delete_key(test_key)
    assert deleted is True

    # Retrieve deleted key
    assert await get_json(test_key) is None


@pytest.mark.asyncio
async def test_cache_tenant_namespacing_and_pattern_invalidation() -> None:
    """Verifies that tenant cache keys are properly namespaced and invalidated."""
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()

    key_a1 = format_tenant_key(tenant_a, "reports", "doc1")
    key_a2 = format_tenant_key(tenant_a, "reports", "doc2")
    key_b1 = format_tenant_key(tenant_b, "reports", "doc1")

    assert key_a1.startswith(f"tenant:{tenant_a}:reports:")
    assert key_b1.startswith(f"tenant:{tenant_b}:reports:")

    await set_json(key_a1, {"doc": 1}, ttl_seconds=60)
    await set_json(key_a2, {"doc": 2}, ttl_seconds=60)
    await set_json(key_b1, {"doc": 3}, ttl_seconds=60)

    # Invalidate Tenant A's reports only
    pattern_a = f"tenant:{tenant_a}:reports:*"
    invalidated_count = await invalidate_pattern(pattern_a)
    assert invalidated_count == 2

    # Tenant A keys are gone
    assert await get_json(key_a1) is None
    assert await get_json(key_a2) is None

    # Tenant B key remains untouched
    assert await get_json(key_b1) == {"doc": 3}

    # Cleanup
    await delete_key(key_b1)


@pytest.mark.asyncio
async def test_sliding_window_rate_limiter_blocks_and_recovers() -> None:
    """Verifies that the sliding window rate limiter blocks excess requests and recovers."""
    limiter = SlidingWindowRateLimiter(db=3)
    target_key = f"test_login:{uuid.uuid4().hex}"
    limit = 3
    window_seconds = 2

    # Request 1 -> Allowed (remaining: 2)
    res1 = await limiter.check(target_key, limit=limit, window_seconds=window_seconds)
    assert res1.allowed is True
    assert res1.remaining == 2
    assert res1.current_count == 1

    # Request 2 -> Allowed (remaining: 1)
    res2 = await limiter.check(target_key, limit=limit, window_seconds=window_seconds)
    assert res2.allowed is True
    assert res2.remaining == 1
    assert res2.current_count == 2

    # Request 3 -> Allowed (remaining: 0, limit reached)
    res3 = await limiter.check(target_key, limit=limit, window_seconds=window_seconds)
    assert res3.allowed is True
    assert res3.remaining == 0
    assert res3.current_count == 3

    # Request 4 -> BLOCKED (limit exceeded)
    res4 = await limiter.check(target_key, limit=limit, window_seconds=window_seconds)
    assert res4.allowed is False
    assert res4.remaining == 0
    assert res4.current_count == 3
    assert res4.retry_after_seconds > 0

    # Wait for the window to expire and test recovery
    await asyncio.sleep(window_seconds + 0.1)

    # Request 5 -> Allowed again (window expired and recovered)
    res5 = await limiter.check(target_key, limit=limit, window_seconds=window_seconds)
    assert res5.allowed is True
    assert res5.current_count == 1
    assert res5.remaining == 2

    # Cleanup
    await limiter.reset(target_key)
