"""Celery Background and Scheduled Automation Tasks for Module 2 User Management."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.modules.users.automation_service import get_user_automation_service

logger = logging.getLogger("app.users.tasks")


async def _run_process_invitation_expiries(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for checking and enforcing invitation expirations."""
    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    factory = get_session_factory()
    async with factory() as session:
        service = get_user_automation_service()
        return await service.process_invitation_expiries(session, clock=clock)


async def _run_send_invitation_reminders(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for sending invitation reminders expiring within 24 hours."""
    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    factory = get_session_factory()
    async with factory() as session:
        service = get_user_automation_service()
        return await service.send_invitation_reminders(session, clock=clock)


async def _run_cleanup_idle_sessions(clock_iso: str | None = None) -> dict[str, Any]:
    """Async execution body for evicting idle and expired browser/device sessions."""
    clock = datetime.fromisoformat(clock_iso).astimezone(UTC) if clock_iso else None
    factory = get_session_factory()
    async with factory() as session:
        service = get_user_automation_service()
        return await service.cleanup_idle_sessions(session, clock=clock)


async def _run_send_suspension_notice(
    tenant_id_str: str,
    membership_id_str: str,
    is_suspended: bool,
    reason: str | None = None,
) -> bool:
    """Async execution body for sending suspension/reactivation notification email."""
    factory = get_session_factory()
    async with factory() as session:
        service = get_user_automation_service()
        return await service.send_suspension_notice(
            session=session,
            tenant_id=uuid.UUID(tenant_id_str),
            membership_id=uuid.UUID(membership_id_str),
            is_suspended=is_suspended,
            reason=reason,
        )


# ------------------------------------------------------------------------------
# Celery Tasks
# ------------------------------------------------------------------------------


@celery_app.task(
    bind=True,
    name="users.process_invitation_expiry",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def process_invitation_expiry_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Hourly periodic task marking past-deadline pending invitations as EXPIRED."""
    return asyncio.run(_run_process_invitation_expiries(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="users.send_invitation_reminders",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def send_invitation_reminders_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Daily periodic task sending invitation expiration warning reminders to invitees."""
    return asyncio.run(_run_send_invitation_reminders(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="users.cleanup_idle_sessions",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def cleanup_idle_sessions_task(self, clock_iso: str | None = None) -> dict[str, Any]:
    """Periodic task evicting idle and expired user sessions according to security policy."""
    return asyncio.run(_run_cleanup_idle_sessions(clock_iso=clock_iso))


@celery_app.task(
    bind=True,
    name="users.send_suspension_notice",
    queue="notifications",
    max_retries=3,
    default_retry_delay=30,
)
def send_suspension_notice_task(
    self,
    tenant_id: str,
    membership_id: str,
    is_suspended: bool,
    reason: str | None = None,
) -> bool:
    """Dispatches account status change email notice to affected employee."""
    return asyncio.run(
        _run_send_suspension_notice(
            tenant_id_str=tenant_id,
            membership_id_str=membership_id,
            is_suspended=is_suspended,
            reason=reason,
        )
    )
