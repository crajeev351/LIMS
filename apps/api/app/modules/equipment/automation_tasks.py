"""Celery Periodic Automation Tasks for Equipment Calibration and Maintenance."""

import asyncio
import logging
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select

from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.equipment.models import Instrument, InstrumentMaintenanceLog

logger = logging.getLogger("app.equipment.tasks")


async def run_check_calibration_expiries(
    lookahead_days: int = 30,
    tenant_id: uuid.UUID | None = None,
    session: Any = None,
) -> dict[str, Any]:
    """Scans all active laboratory equipment for calibration deadlines within lookahead window or overdue."""
    today = date.today()
    threshold = today + timedelta(days=lookahead_days)

    async def _execute(s: Any) -> tuple[int, int]:
        if tenant_id:
            await set_tenant_context(s, tenant_id)
        else:
            await set_super_admin_context(s)

        # Expiring within window
        expiring_stmt = select(func.count(Instrument.id)).where(
            Instrument.is_active.is_(True),
            Instrument.current_calibration_due.is_not(None),
            Instrument.current_calibration_due >= today,
            Instrument.current_calibration_due <= threshold,
        )
        if tenant_id:
            expiring_stmt = expiring_stmt.where(Instrument.tenant_id == tenant_id)
        expiring = (await s.execute(expiring_stmt)).scalar() or 0

        # Already overdue
        overdue_stmt = select(func.count(Instrument.id)).where(
            Instrument.is_active.is_(True),
            Instrument.current_calibration_due.is_not(None),
            Instrument.current_calibration_due < today,
        )
        if tenant_id:
            overdue_stmt = overdue_stmt.where(Instrument.tenant_id == tenant_id)
        overdue = (await s.execute(overdue_stmt)).scalar() or 0
        return expiring, overdue

    if session is not None:
        expiring_count, overdue_count = await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            expiring_count, overdue_count = await _execute(s)

    logger.info(
        "[Calibration Scan] Found %d expiring within %d days, %d overdue instruments.",
        expiring_count,
        lookahead_days,
        overdue_count,
    )

    return {
        "status": "success",
        "lookahead_days": lookahead_days,
        "expiring_count": expiring_count,
        "overdue_count": overdue_count,
        "scan_date": str(today),
    }


async def run_check_maintenance_schedules(
    lookahead_days: int = 7,
    tenant_id: uuid.UUID | None = None,
    session: Any = None,
) -> dict[str, Any]:
    """Scans for upcoming or overdue preventive equipment maintenance schedules."""
    today = date.today()
    threshold = today + timedelta(days=lookahead_days)

    async def _execute(s: Any) -> int:
        if tenant_id:
            await set_tenant_context(s, tenant_id)
        else:
            await set_super_admin_context(s)

        stmt = select(func.count(InstrumentMaintenanceLog.id)).where(
            InstrumentMaintenanceLog.next_scheduled_date.is_not(None),
            InstrumentMaintenanceLog.next_scheduled_date <= threshold,
        )
        if tenant_id:
            stmt = stmt.where(InstrumentMaintenanceLog.tenant_id == tenant_id)
        return (await s.execute(stmt)).scalar() or 0

    if session is not None:
        count = await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            count = await _execute(s)

    logger.info(
        "[Maintenance Scan] Found %d instruments due for maintenance within %d days.",
        count,
        lookahead_days,
    )

    return {
        "status": "success",
        "lookahead_days": lookahead_days,
        "upcoming_maintenance_count": count,
        "scan_date": str(today),
    }


@celery_app.task(
    bind=True,
    name="equipment.check_calibration_expiries",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def check_calibration_expiries_task(self, lookahead_days: int = 30) -> dict[str, Any]:
    """Daily periodic task scanning instruments for imminent or overdue calibration expiry."""
    return asyncio.run(run_check_calibration_expiries(lookahead_days=lookahead_days))


@celery_app.task(
    bind=True,
    name="equipment.check_maintenance_schedules",
    queue="scheduled",
    max_retries=2,
    default_retry_delay=60,
)
def check_maintenance_schedules_task(self, lookahead_days: int = 7) -> dict[str, Any]:
    """Weekly periodic task scanning instruments for scheduled preventive maintenance."""
    return asyncio.run(run_check_maintenance_schedules(lookahead_days=lookahead_days))
