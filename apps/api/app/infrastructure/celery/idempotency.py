"""Celery Task Idempotency & Deduplication Helper.

Architecture:
In distributed task queues with `task_acks_late = True`, tasks may occasionally be
redelivered if a worker terminates abnormally. To guarantee at-most-once processing
semantics, tasks must enforce idempotency.

This module provides a Redis-backed lock and execution record (DB 4: temp/locks) ensuring
that redundant or duplicate task executions with identical parameters are safely bypassed.
"""

import logging
from collections.abc import Generator
from contextlib import contextmanager

import redis

from app.core.config import get_settings

logger = logging.getLogger("app.celery.idempotency")

_sync_redis_client: redis.Redis | None = None


def get_sync_redis_client(db: int = 4) -> redis.Redis:
    """Returns a synchronous Redis client for Celery worker processes."""
    global _sync_redis_client
    if _sync_redis_client is None:
        settings = get_settings()
        # Connect to DB 4 for temporary locks and idempotency records
        url = settings.redis_url.get_secret_value()
        _sync_redis_client = redis.Redis.from_url(
            url,
            db=db,
            decode_responses=True,
            socket_timeout=5.0,
        )
    return _sync_redis_client


class TaskAlreadyExecutedError(Exception):
    """Raised when a task with the given idempotency key was already completed."""


@contextmanager
def task_idempotency_guard(
    idempotency_key: str,
    ttl_seconds: int = 3600,
    raise_on_duplicate: bool = False,
) -> Generator[bool, None, None]:
    """Guards task execution against duplicate runs using Redis SETNX.

    Args:
        idempotency_key: Unique identifier representing the task payload/entity.
        ttl_seconds: Lock and completion record TTL (default: 1 hour).
        raise_on_duplicate: Whether to raise an exception or simply yield False on duplicates.

    Yields:
        bool: True if this invocation acquired the execution lock; False if duplicate.
    """
    client = get_sync_redis_client(db=4)
    redis_key = f"idempotency:{idempotency_key.strip()}"

    # Atomically acquire lock using NX (Not eXists)
    acquired = client.set(redis_key, "PROCESSING", nx=True, ex=ttl_seconds)

    if not acquired:
        current_state = client.get(redis_key)
        logger.warning(
            "Task with idempotency key '%s' was already received (state: %s). Bypassing.",
            idempotency_key,
            current_state,
        )
        if raise_on_duplicate:
            raise TaskAlreadyExecutedError(
                f"Task with idempotency key '{idempotency_key}' is already {current_state}."
            )
        yield False
        return

    try:
        yield True
        # Mark as COMPLETED upon successful execution
        client.set(redis_key, "COMPLETED", ex=ttl_seconds)
    except Exception:
        # On failure, release lock so legitimate retries can re-execute
        client.delete(redis_key)
        raise
