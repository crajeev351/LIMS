"""Celery Scheduled Background Tasks for Subscriptions and License Lifecycle Automation.

All tasks are bound to the 'scheduled' queue and managed by Celery Beat:
1. check_subscription_expiries_task: Marks expired subscriptions and evicts gatekeeper cache.
2. send_renewal_reminders_task: Sends 30-day and 7-day renewal reminder notices.
3. check_license_activation_deadlines_task: Marks unredeemed keys past cutoff as EXPIRED.
4. send_activation_deadline_reminders_task: Dispatches activation deadline warnings.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.modules.licenses.lifecycle_service import get_license_lifecycle_service
from app.modules.subscriptions.lifecycle_service import get_subscription_lifecycle_service
from app.modules.super_admin.job_observability import get_job_observability_service

logger = logging.getLogger("app.subscriptions.scheduled_tasks")


async def _run_check_subscription_expiries(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for checking and enforcing subscription expiries."""
    obs = get_job_observability_service()
    job_name = "subscriptions.check_expiries"
    await obs.record_execution_start(job_name)

    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    start_time = time.perf_counter()

    try:
        factory = get_session_factory()
        async with factory() as session:
            service = get_subscription_lifecycle_service()
            result = await service.check_subscription_expiries(session, clock=clock)

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        await obs.record_execution_completion(
            job_name=job_name,
            status="SUCCESS",
            duration_ms=duration_ms,
            items_processed=result.get("items_processed", 0),
            items_affected=result.get("items_affected", 0),
            clock_simulated=clock_iso,
        )
        return result
    except Exception as exc:
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        await obs.record_execution_completion(
            job_name=job_name,
            status="FAILED",
            duration_ms=duration_ms,
            error=error_msg,
            clock_simulated=clock_iso,
        )
        logger.exception("Error executing '%s': %s", job_name, error_msg)
        raise


async def _run_send_renewal_reminders(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for sending 30-day and 7-day renewal reminder notices."""
    obs = get_job_observability_service()
    job_name = "subscriptions.send_renewal_reminders"
    await obs.record_execution_start(job_name)

    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    start_time = time.perf_counter()

    try:
        factory = get_session_factory()
        async with factory() as session:
            service = get_subscription_lifecycle_service()
            result = await service.send_renewal_reminders(session, clock=clock)

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        await obs.record_execution_completion(
            job_name=job_name,
            status="SUCCESS",
            duration_ms=duration_ms,
            items_processed=result.get("items_processed", 0),
            items_affected=result.get("items_affected", 0),
            clock_simulated=clock_iso,
        )
        return result
    except Exception as exc:
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        await obs.record_execution_completion(
            job_name=job_name,
            status="FAILED",
            duration_ms=duration_ms,
            error=error_msg,
            clock_simulated=clock_iso,
        )
        logger.exception("Error executing '%s': %s", job_name, error_msg)
        raise


async def _run_check_license_activation_deadlines(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for checking unredeemed activation key deadlines."""
    obs = get_job_observability_service()
    job_name = "licenses.check_activation_deadlines"
    await obs.record_execution_start(job_name)

    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    start_time = time.perf_counter()

    try:
        factory = get_session_factory()
        async with factory() as session:
            service = get_license_lifecycle_service()
            result = await service.check_license_activation_deadlines(session, clock=clock)

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        await obs.record_execution_completion(
            job_name=job_name,
            status="SUCCESS",
            duration_ms=duration_ms,
            items_processed=result.get("items_processed", 0),
            items_affected=result.get("items_affected", 0),
            clock_simulated=clock_iso,
        )
        return result
    except Exception as exc:
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        await obs.record_execution_completion(
            job_name=job_name,
            status="FAILED",
            duration_ms=duration_ms,
            error=error_msg,
            clock_simulated=clock_iso,
        )
        logger.exception("Error executing '%s': %s", job_name, error_msg)
        raise


async def _run_send_activation_deadline_reminders(
    clock_iso: str | None = None,
    days_ahead: int = 3,
) -> dict[str, Any]:
    """Async execution body for dispatching activation deadline reminders."""
    obs = get_job_observability_service()
    job_name = "licenses.send_activation_deadline_reminders"
    await obs.record_execution_start(job_name)

    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    start_time = time.perf_counter()

    try:
        factory = get_session_factory()
        async with factory() as session:
            service = get_license_lifecycle_service()
            result = await service.send_activation_deadline_reminders(
                session, clock=clock, days_ahead=days_ahead
            )

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        await obs.record_execution_completion(
            job_name=job_name,
            status="SUCCESS",
            duration_ms=duration_ms,
            items_processed=result.get("items_processed", 0),
            items_affected=result.get("items_affected", 0),
            clock_simulated=clock_iso,
        )
        return result
    except Exception as exc:
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        await obs.record_execution_completion(
            job_name=job_name,
            status="FAILED",
            duration_ms=duration_ms,
            error=error_msg,
            clock_simulated=clock_iso,
        )
        logger.exception("Error executing '%s': %s", job_name, error_msg)
        raise


@celery_app.task(
    bind=True,
    name="subscriptions.check_expiries",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def check_subscription_expiries_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Hourly periodic task checking active subscriptions and marking expired ones."""
    return asyncio.run(_run_check_subscription_expiries(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="subscriptions.send_renewal_reminders",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def send_renewal_reminders_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Daily periodic task sending 30-day and 7-day subscription renewal reminder notices."""
    return asyncio.run(_run_send_renewal_reminders(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="licenses.check_activation_deadlines",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def check_license_activation_deadlines_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Hourly periodic task marking unredeemed single-use licenses past deadline as EXPIRED."""
    return asyncio.run(_run_check_license_activation_deadlines(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="licenses.send_activation_deadline_reminders",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def send_activation_deadline_reminders_task(
    self, clock_iso: str | None = None, days_ahead: int = 3
) -> dict[str, Any]:
    """Daily periodic task sending activation deadline reminders to registered administrators."""
    return asyncio.run(
        _run_send_activation_deadline_reminders(clock_iso=clock_iso, days_ahead=days_ahead)
    )
