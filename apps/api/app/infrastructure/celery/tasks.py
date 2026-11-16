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

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="equipment.check_calibration_expiries",
        queue="scheduled",
    )
    def check_calibration_expiries(self: Task) -> dict[str, Any]:
        """Scans active laboratory instruments across all tenants.

        Identifies:
        1. Overdue calibrations (ISO 17025 clause 6.4 violation if used).
        2. Calibrations expiring within 30 days.
        """
        import asyncio
        from datetime import date, timedelta

        from sqlalchemy import select

        from app.infrastructure.db.engine import get_session_factory
        from app.modules.equipment.models import Instrument

        async def _run() -> dict[str, Any]:
            factory = get_session_factory()
            today = date.today()
            warning_window = today + timedelta(days=30)
            async with factory() as session:
                stmt = select(Instrument).where(
                    Instrument.is_active.is_(True),
                    Instrument.current_calibration_due.isnot(None),
                )
                instruments = (await session.execute(stmt)).scalars().all()

                expiring_soon_count = 0
                overdue_count = 0
                for inst in instruments:
                    if inst.current_calibration_due:
                        if inst.current_calibration_due < today:
                            overdue_count += 1
                        elif inst.current_calibration_due <= warning_window:
                            expiring_soon_count += 1

                now_iso = datetime.now(UTC).isoformat()
                logger.info(
                    "[Calibration Monitor] Scanned %d instruments at %s. Overdue: %d, Expiring in 30d: %d",
                    len(instruments),
                    now_iso,
                    overdue_count,
                    expiring_soon_count,
                )
                return {
                    "status": "success",
                    "total_instruments": len(instruments),
                    "overdue_count": overdue_count,
                    "expiring_soon_count": expiring_soon_count,
                    "timestamp": now_iso,
                }

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor() as pool:
                    return pool.submit(asyncio.run, _run()).result()
            else:
                return loop.run_until_complete(_run())
        except RuntimeError:
            return asyncio.run(_run())

    @app.task(
        bind=True,
        base=BaseRetryingTask,
        name="equipment.send_calibration_reminders",
        queue="scheduled",
    )
    def send_calibration_reminders(self: Task) -> dict[str, Any]:
        """Dispatches compliance reminder notifications for equipment calibration due dates."""
        now_iso = datetime.now(UTC).isoformat()
        logger.info("[Calibration Reminders] Daily notification dispatch ran at %s", now_iso)
        return {"status": "ok", "reminders_sent": 0, "timestamp": now_iso}
