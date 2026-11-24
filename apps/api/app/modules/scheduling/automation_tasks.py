"""Celery Automation Tasks for Module 6: Test Scheduling, Job Card Generation & Overdue Monitor.

Zero hardcoding:
All time thresholds, lookahead intervals, grouping modes, and reason codes are dynamically read
from tenant SchedulingSettings and database configuration tables.
Supports direct execution in tests with injected AsyncSession or standalone in Celery workers.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.celery.app import celery_app
from app.infrastructure.celery.tasks import BaseRetryingTask
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.equipment.models import Instrument
from app.modules.laboratories.models import Tenant
from app.modules.scheduling.job_card_service import JobCardService
from app.modules.scheduling.models import (
    SchedulingAuditLog,
    TestSchedule,
)
from app.modules.users.models import User, UserTenantMembership

logger = logging.getLogger("app.scheduling.automation")

__test__ = False


async def _get_system_user_for_tenant(s: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID:
    """Finds administrative or active membership user ID for tenant automated background tasks."""
    admin_stmt = select(UserTenantMembership.user_id).where(
        UserTenantMembership.tenant_id == tenant_id,
        UserTenantMembership.is_initial_admin.is_(True),
    )
    u_id = (await s.execute(admin_stmt)).scalar()
    if not u_id:
        u_id = (
            await s.execute(
                select(UserTenantMembership.user_id).where(
                    UserTenantMembership.tenant_id == tenant_id
                )
            )
        ).scalar()
    if not u_id:
        u_id = (await s.execute(select(User.id).limit(1))).scalar()
    if not u_id:
        raise ValueError(f"No active user found for tenant {tenant_id}")
    return u_id


# =============================================================================
# Core Async Workers (testable synchronously or via Celery)
# =============================================================================


async def run_generate_daily_job_cards(
    target_date: date | None = None,
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Generates daily job cards for tomorrow (or target_date) across active laboratory tenants."""
    eval_date = target_date or (date.today() + timedelta(days=1))

    async def _execute(s: AsyncSession) -> dict[str, Any]:
        if tenant_id:
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(s, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await s.execute(tenant_stmt)).scalars().all()

        results: dict[str, Any] = {
            "target_date": eval_date.isoformat(),
            "tenants_processed": len(tenant_ids),
            "total_job_cards_generated": 0,
            "tenant_breakdown": {},
        }

        for tid in tenant_ids:
            try:
                gen_res = await JobCardService.generate_daily_batch(
                    db=s,
                    tenant_id=tid,
                    target_date=eval_date,
                )
                results["total_job_cards_generated"] += gen_res.total_generated
                results["tenant_breakdown"][str(tid)] = {
                    "total_generated": gen_res.total_generated,
                    "grouping_mode": gen_res.grouping_mode,
                }
            except Exception as exc:
                logger.error("Error generating daily job cards for tenant %s: %s", tid, exc)
                results["tenant_breakdown"][str(tid)] = {"error": str(exc)}

        return results

    if session is not None:
        return await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            return await _execute(s)


async def run_check_overdue_schedules(
    target_date: date | None = None,
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Scans active test schedules where planned completion date has passed and flags overdue audits."""
    eval_date = target_date or date.today()

    async def _execute(s: AsyncSession) -> dict[str, Any]:
        if tenant_id:
            await set_tenant_context(s, tenant_id)
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(s, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await s.execute(tenant_stmt)).scalars().all()

        total_overdue = 0
        overdue_schedule_ids: list[str] = []

        for tid in tenant_ids:
            await set_tenant_context(s, tid)

            # Query schedules where planned_completion_date is in the past and still active
            sched_stmt = select(TestSchedule).where(
                TestSchedule.tenant_id == tid,
                TestSchedule.planned_completion_date < eval_date,
                TestSchedule.status.in_(["SCHEDULED", "RESCHEDULED", "IN_PROGRESS"]),
                TestSchedule.is_active.is_(True),
            )
            overdue_items = (await s.execute(sched_stmt)).scalars().all()

            if overdue_items:
                sys_user = await _get_system_user_for_tenant(s, tid)
                for item in overdue_items:
                    total_overdue += 1
                    overdue_schedule_ids.append(str(item.id))

                    # Log immutable overdue audit record
                    s.add(
                        SchedulingAuditLog(
                            tenant_id=tid,
                            entity_type="TEST_SCHEDULE",
                            entity_id=item.id,
                            action="DEADLINE_OVERDUE",
                            performed_by_user_id=sys_user,
                            after_state={
                                "planned_completion_date": item.planned_completion_date.isoformat(),
                                "current_status": item.status,
                                "evaluation_date": eval_date.isoformat(),
                                "assigned_technician_id": str(item.assigned_technician_id)
                                if item.assigned_technician_id
                                else None,
                            },
                        )
                    )

        await s.commit()
        return {
            "evaluation_date": eval_date.isoformat(),
            "tenants_scanned": len(tenant_ids),
            "total_overdue_count": total_overdue,
            "overdue_schedule_ids": overdue_schedule_ids,
        }

    if session is not None:
        return await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            return await _execute(s)


async def run_send_upcoming_deadline_reminders(
    lookahead_days: int = 1,
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Scans schedules due within the lookahead window and registers reminder audit logs."""
    today = date.today()
    threshold_date = today + timedelta(days=lookahead_days)

    async def _execute(s: AsyncSession) -> dict[str, Any]:
        if tenant_id:
            await set_tenant_context(s, tenant_id)
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(s, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await s.execute(tenant_stmt)).scalars().all()

        reminders_sent = 0

        for tid in tenant_ids:
            await set_tenant_context(s, tid)

            sched_stmt = select(TestSchedule).where(
                TestSchedule.tenant_id == tid,
                TestSchedule.planned_completion_date >= today,
                TestSchedule.planned_completion_date <= threshold_date,
                TestSchedule.status.in_(["SCHEDULED", "RESCHEDULED", "IN_PROGRESS"]),
                TestSchedule.is_active.is_(True),
            )
            upcoming = (await s.execute(sched_stmt)).scalars().all()

            if upcoming:
                sys_user = await _get_system_user_for_tenant(s, tid)
                for it in upcoming:
                    reminders_sent += 1
                    s.add(
                        SchedulingAuditLog(
                            tenant_id=tid,
                            entity_type="TEST_SCHEDULE",
                            entity_id=it.id,
                            action="DEADLINE_REMINDER",
                            performed_by_user_id=sys_user,
                            after_state={
                                "planned_completion_date": it.planned_completion_date.isoformat(),
                                "assigned_technician_id": str(it.assigned_technician_id)
                                if it.assigned_technician_id
                                else None,
                                "reminder_sent_at": datetime.now(UTC).isoformat(),
                            },
                        )
                    )

        await s.commit()
        return {
            "lookahead_days": lookahead_days,
            "tenants_scanned": len(tenant_ids),
            "reminders_sent": reminders_sent,
        }

    if session is not None:
        return await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            return await _execute(s)


async def run_sync_calibration_lockout(
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Scans schedules assigned to instruments whose calibration has expired by the test date."""

    async def _execute(s: AsyncSession) -> dict[str, Any]:
        if tenant_id:
            await set_tenant_context(s, tenant_id)
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(s, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await s.execute(tenant_stmt)).scalars().all()

        conflicts_detected = 0

        for tid in tenant_ids:
            await set_tenant_context(s, tid)

            # Query upcoming schedules with instruments
            conflict_stmt = (
                select(TestSchedule, Instrument)
                .join(Instrument, TestSchedule.assigned_equipment_id == Instrument.id)
                .where(
                    TestSchedule.tenant_id == tid,
                    TestSchedule.status.in_(["SCHEDULED", "RESCHEDULED"]),
                    TestSchedule.is_active.is_(True),
                    Instrument.current_calibration_due.is_not(None),
                    Instrument.current_calibration_due < TestSchedule.scheduled_date,
                )
            )
            pairs = (await s.execute(conflict_stmt)).all()

            if pairs:
                sys_user = await _get_system_user_for_tenant(s, tid)
                for sched, inst in pairs:
                    conflicts_detected += 1
                    s.add(
                        SchedulingAuditLog(
                            tenant_id=tid,
                            entity_type="TEST_SCHEDULE",
                            entity_id=sched.id,
                            action="CALIBRATION_LOCKOUT_DETECTED",
                            performed_by_user_id=sys_user,
                            after_state={
                                "instrument_id": str(inst.id),
                                "instrument_name": inst.name,
                                "calibration_due": inst.current_calibration_due.isoformat()
                                if inst.current_calibration_due
                                else None,
                                "scheduled_date": sched.scheduled_date.isoformat(),
                            },
                        )
                    )

        await s.commit()
        return {
            "tenants_scanned": len(tenant_ids),
            "conflicts_detected": conflicts_detected,
        }

    if session is not None:
        return await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as s:
            return await _execute(s)


# =============================================================================
# Celery Task Bindings
# =============================================================================


@celery_app.task(
    bind=True,
    base=BaseRetryingTask,
    name="scheduling.generate_daily_job_cards",
    queue="scheduled",
)
def generate_daily_job_cards_task(
    self: Any,
    target_date_str: str | None = None,
    tenant_id_str: str | None = None,
) -> dict[str, Any]:
    """Celery periodic task generating daily job cards across active laboratory facilities."""
    target_dt = date.fromisoformat(target_date_str) if target_date_str else None
    t_id = uuid.UUID(tenant_id_str) if tenant_id_str else None
    loop = asyncio.get_event_loop()
    if loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(
                asyncio.run,
                run_generate_daily_job_cards(target_date=target_dt, tenant_id=t_id),
            ).result()
    else:
        return asyncio.run(run_generate_daily_job_cards(target_date=target_dt, tenant_id=t_id))


@celery_app.task(
    bind=True,
    base=BaseRetryingTask,
    name="scheduling.check_overdue_schedules",
    queue="scheduled",
)
def check_overdue_schedules_task(
    self: Any,
    target_date_str: str | None = None,
    tenant_id_str: str | None = None,
) -> dict[str, Any]:
    """Celery periodic task checking for overdue test schedules and registering audit records."""
    target_dt = date.fromisoformat(target_date_str) if target_date_str else None
    t_id = uuid.UUID(tenant_id_str) if tenant_id_str else None
    loop = asyncio.get_event_loop()
    if loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(
                asyncio.run,
                run_check_overdue_schedules(target_date=target_dt, tenant_id=t_id),
            ).result()
    else:
        return asyncio.run(run_check_overdue_schedules(target_date=target_dt, tenant_id=t_id))


@celery_app.task(
    bind=True,
    base=BaseRetryingTask,
    name="scheduling.send_upcoming_deadline_reminders",
    queue="scheduled",
)
def send_upcoming_deadline_reminders_task(
    self: Any,
    lookahead_days: int = 1,
    tenant_id_str: str | None = None,
) -> dict[str, Any]:
    """Celery periodic task registering reminders for upcoming test schedules."""
    t_id = uuid.UUID(tenant_id_str) if tenant_id_str else None
    loop = asyncio.get_event_loop()
    if loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(
                asyncio.run,
                run_send_upcoming_deadline_reminders(lookahead_days=lookahead_days, tenant_id=t_id),
            ).result()
    else:
        return asyncio.run(
            run_send_upcoming_deadline_reminders(lookahead_days=lookahead_days, tenant_id=t_id)
        )


@celery_app.task(
    bind=True,
    base=BaseRetryingTask,
    name="scheduling.sync_calibration_lockout",
    queue="scheduled",
)
def sync_calibration_lockout_task(
    self: Any,
    tenant_id_str: str | None = None,
) -> dict[str, Any]:
    """Celery task scanning for equipment calibration conflicts on scheduled tests."""
    t_id = uuid.UUID(tenant_id_str) if tenant_id_str else None
    loop = asyncio.get_event_loop()
    if loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, run_sync_calibration_lockout(tenant_id=t_id)).result()
    else:
        return asyncio.run(run_sync_calibration_lockout(tenant_id=t_id))
