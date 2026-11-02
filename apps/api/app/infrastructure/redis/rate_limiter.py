"""Atomic Sliding-Window Rate Limiter using Redis Sorted Sets (ZSET).

Architecture & Security:
- High-precision sliding log: Eliminates 2x burst vulnerability in fixed counters.
- Atomic evaluation: Pipelined commands prevent race conditions in concurrent auth.
- Strict isolation: Defaults to Redis DB 3 (`ratelimit`), isolated from cache/broker.
- Clean recovery: Expired request timestamps are automatically evicted before evaluation.
"""

import time
import uuid
from dataclasses import dataclass

from app.infrastructure.redis.client import get_redis_client


@dataclass(frozen=True)
class RateLimitResult:
    """Encapsulates the decision and state of a rate-limiting check."""

    allowed: bool
    limit: int
    current_count: int
    remaining: int
    retry_after_seconds: float
    reset_after_seconds: float


# Atomic Lua script for sliding window rate limiting
SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_start = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member_id = ARGV[4]
local ttl = tonumber(ARGV[5])

redis.call('ZREMRANGEBYSCORE', key, 0, window_start)
local current_count = redis.call('ZCARD', key)

if current_count < limit then
    redis.call('ZADD', key, now, member_id)
    redis.call('EXPIRE', key, ttl)
    return {1, current_count + 1, limit - (current_count + 1), 0}
else
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local oldest_ts = 0
    if #oldest >= 2 then
        oldest_ts = tonumber(oldest[2])
    else
        oldest_ts = window_start
    end
    return {0, current_count, 0, tostring(oldest_ts)}
end
"""


class SlidingWindowRateLimiter:
    """Sliding-window rate limiter utilizing Redis sorted sets with atomic Lua execution."""

    def __init__(self, db: int = 3) -> None:
        self.db = db

    async def check(
        self,
        key: str,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult:
        """Evaluates whether an action is permitted within the sliding time window.

        Args:
            key: Rate-limiting target identifier (e.g. `login:ip:1.2.3.4` or `act:key:1234`).
            limit: Maximum allowed requests permitted within the window.
            window_seconds: Duration of the rolling window in seconds.

        Returns:
            RateLimitResult containing access decision, remaining capacity, and retry metadata.
        """
        client = get_redis_client(db=self.db)
        namespaced_key = f"ratelimit:{key.strip()}"
        now = time.time()
        window_start = now - window_seconds
        member_id = f"{now:.6f}_{uuid.uuid4().hex[:8]}"
        ttl = int(window_seconds) + 5

        result = await client.eval(
            SLIDING_WINDOW_LUA,
            1,
            namespaced_key,
            str(now),
            str(window_start),
            str(limit),
            member_id,
            str(ttl),
        )

        allowed = bool(result[0] == 1)
        count = int(result[1])
        remaining = int(result[2])

        if allowed:
            return RateLimitResult(
                allowed=True,
                limit=limit,
                current_count=count,
                remaining=remaining,
                retry_after_seconds=0.0,
                reset_after_seconds=float(window_seconds),
            )

        oldest_ts = float(result[3]) if result[3] else window_start
        retry_after = max(0.1, round((oldest_ts + window_seconds) - now, 2))
        return RateLimitResult(
            allowed=False,
            limit=limit,
            current_count=count,
            remaining=0,
            retry_after_seconds=retry_after,
            reset_after_seconds=retry_after,
        )

    async def reset(self, key: str) -> None:
        """Manually clears the rate-limiting history for a key (e.g. after successful 2FA)."""
        client = get_redis_client(db=self.db)
        namespaced_key = f"ratelimit:{key.strip()}"
        await client.delete(namespaced_key)
