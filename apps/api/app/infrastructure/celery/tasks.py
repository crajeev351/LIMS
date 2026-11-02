"""Celery Task Definitions and Resilient Base Task Classes.

Provides:
- BaseRetryingTask: Implements automatic exponential backoff with randomized jitter.
- Harmless heartbeat verification tasks across all dedicated application queues.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from celery import Task

logger = logging.getLogger("app.celery.tasks")


class BaseRetryingTask(Task):
    """Base Celery task enforcing resilient retry with exponential backoff and jitter."""

    autoretry_for = (Exception,)
    retry_backoff = True
    retry_backoff_max = 600  # Max 10 minutes between retries
    retry_jitter = True  # Jitter prevents thundering herd
    max_retries = 3
    acks_late = True


def register_tasks(app: Any) -> None:
    """Registers standard heartbeat tasks on the given Celery application instance."""

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_default",
        queue="default",
    )
    def heartbeat_default(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'default' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info("[Heartbeat] Queue 'default' active at %s (task_id: %s)", now, self.request.id)
        return {"status": "ok", "queue": "default", "timestamp": now}

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_reports",
        queue="reports",
    )
    def heartbeat_reports(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'reports' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info("[Heartbeat] Queue 'reports' active at %s (task_id: %s)", now, self.request.id)
        return {"status": "ok", "queue": "reports", "timestamp": now}

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_notifications",
        queue="notifications",
    )
    def heartbeat_notifications(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'notifications' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info(
            "[Heartbeat] Queue 'notifications' active at %s (task_id: %s)", now, self.request.id
        )
        return {"status": "ok", "queue": "notifications", "timestamp": now}

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_billing",
        queue="billing",
    )
    def heartbeat_billing(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'billing' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info("[Heartbeat] Queue 'billing' active at %s (task_id: %s)", now, self.request.id)
        return {"status": "ok", "queue": "billing", "timestamp": now}

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_ai",
        queue="ai",
    )
    def heartbeat_ai(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'ai' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info("[Heartbeat] Queue 'ai' active at %s (task_id: %s)", now, self.request.id)
        return {"status": "ok", "queue": "ai", "timestamp": now}

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="app.infrastructure.celery.tasks.heartbeat_scheduled",
        queue="scheduled",
    )
    def heartbeat_scheduled(self: Task) -> dict[str, str]:
        """Verification heartbeat running on the 'scheduled' queue."""
        now = datetime.now(UTC).isoformat()
        logger.info(
            "[Heartbeat] Queue 'scheduled' active at %s (task_id: %s)", now, self.request.id
        )
        return {"status": "ok", "queue": "scheduled", "timestamp": now}
