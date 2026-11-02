"""Tests for Celery application configuration, routing, retry policies, and idempotency."""

import uuid

import pytest

from app.infrastructure.celery.app import celery_app
from app.infrastructure.celery.idempotency import (
    TaskAlreadyExecutedError,
    task_idempotency_guard,
)
from app.infrastructure.celery.tasks import BaseRetryingTask


def test_celery_queue_definitions() -> None:
    """Verifies that all 6 required queues are properly configured."""
    expected_queues = {"default", "reports", "notifications", "billing", "ai", "scheduled"}
    configured_queues = {q.name for q in celery_app.conf.task_queues}
    assert expected_queues == configured_queues


def test_celery_fault_tolerance_and_timeout_invariants() -> None:
    """Verifies Celery execution hardening settings (acks_late, timeouts, prefetch)."""
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_time_limit == 300  # 5 minutes hard kill
    assert conf.task_soft_time_limit == 240  # 4 minutes soft timeout
    assert conf.result_expires == 86400  # 24 hours


def test_celery_task_routing() -> None:
    """Verifies that tasks are routed to their designated queues."""
    routes = celery_app.conf.task_routes
    assert routes["app.infrastructure.celery.tasks.heartbeat_default"]["queue"] == "default"
    assert routes["app.infrastructure.celery.tasks.heartbeat_reports"]["queue"] == "reports"
    assert (
        routes["app.infrastructure.celery.tasks.heartbeat_notifications"]["queue"]
        == "notifications"
    )
    assert routes["app.infrastructure.celery.tasks.heartbeat_billing"]["queue"] == "billing"
    assert routes["app.infrastructure.celery.tasks.heartbeat_ai"]["queue"] == "ai"
    assert routes["app.infrastructure.celery.tasks.heartbeat_scheduled"]["queue"] == "scheduled"


def test_celery_base_retrying_task_policy() -> None:
    """Verifies retry policy configuration on BaseRetryingTask."""
    assert BaseRetryingTask.retry_backoff is True
    assert BaseRetryingTask.retry_jitter is True
    assert BaseRetryingTask.max_retries == 3
    assert BaseRetryingTask.acks_late is True


def test_task_idempotency_guard_lifecycle() -> None:
    """Verifies that the idempotency helper prevents duplicate execution."""
    unique_key = f"task_{uuid.uuid4().hex}"

    # First execution -> Should acquire lock and execute
    executed_first = False
    with task_idempotency_guard(unique_key, ttl_seconds=60) as allowed:
        assert allowed is True
        executed_first = True
    assert executed_first is True

    # Second execution with same key -> Should be blocked as duplicate
    with task_idempotency_guard(unique_key, ttl_seconds=60) as allowed:
        assert allowed is False

    # Second execution with raise_on_duplicate=True -> Should raise TaskAlreadyExecutedError
    with pytest.raises(TaskAlreadyExecutedError):
        with task_idempotency_guard(unique_key, ttl_seconds=60, raise_on_duplicate=True):
            pass
