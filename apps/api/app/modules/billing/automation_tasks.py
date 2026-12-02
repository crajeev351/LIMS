"""Celery Beat & Async Automation Workers for Module 9 Part L9.14."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.celery.app import celery_app
from app.infrastructure.celery.idempotency import task_idempotency_guard
from app.infrastructure.celery.tasks import BaseRetryingTask
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.billing.automation_service import (
    BillingAutomationService,
    get_default_system_actor_id,
)
from app.modules.laboratories.models import Tenant

logger = logging.getLogger("app.billing.automation")

__test__ = False


async def _resolve_target_tenants(
    db: AsyncSession,
    tenant_id: uuid.UUID | None,
) -> list[uuid.UUID]:
    if tenant_id is not None:
        return [tenant_id]
    await set_super_admin_context(db, True)
    return list((await db.scalars(select(Tenant.id).where(Tenant.is_active.is_(True)))).all())


async def _execute_with_idempotency(
    job_name: str,
    idempotency_key: str,
    worker_fn: Any,
) -> dict[str, Any]:
    """Run async worker under Redis task_idempotency_guard (fails open only on offline Redis)."""
    try:
        with task_idempotency_guard(idempotency_key=idempotency_key) as acquired:
            if not acquired:
                return {"status": "SKIPPED_DUPLICATE", "idempotency_key": idempotency_key}
            res = await worker_fn()
            return {"status": "EXECUTED", "idempotency_key": idempotency_key, **res}
    except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError) as exc:
        logger.warning(
            "Redis unavailable for idempotency on %s (%s); executing directly.", job_name, exc
        )
        res = await worker_fn()
        return {"status": "EXECUTED_NO_REDIS", "idempotency_key": idempotency_key, **res}


async def run_check_quotation_expiries(
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
    clock: datetime | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    eval_dt = clock or datetime.now(UTC)
    eff_key = (
        idempotency_key or f"billing:quote-expiry:{tenant_id or 'all'}:{eval_dt.date().isoformat()}"
    )

    async def _run_db(s: AsyncSession) -> dict[str, Any]:
        tids = await _resolve_target_tenants(s, tenant_id)
        warnings = 0
        expired = 0
        for tid in tids:
            actor = await get_default_system_actor_id(s, tid)
            res = await BillingAutomationService.run_quotation_expiry_sweep(
                s, tid, clock=eval_dt, actor_user_id=actor
            )
            warnings += res.warnings_sent
            expired += res.expired_count
        return {"tenants_processed": len(tids), "warnings_sent": warnings, "expired_count": expired}

    async def _dispatch() -> dict[str, Any]:
        if session is not None:
            return await _run_db(session)
        factory = get_session_factory()
        async with factory() as s:
            out = await _run_db(s)
            await s.commit()
            return out

    return await _execute_with_idempotency("check_quotation_expiries", eff_key, _dispatch)


async def run_overdue_reminders_task(
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
    clock: datetime | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    eval_dt = clock or datetime.now(UTC)
    eff_key = (
        idempotency_key or f"billing:overdue-rem:{tenant_id or 'all'}:{eval_dt.date().isoformat()}"
    )

    async def _run_db(s: AsyncSession) -> dict[str, Any]:
        tids = await _resolve_target_tenants(s, tenant_id)
        reminders = 0
        escalations = 0
        for tid in tids:
            actor = await get_default_system_actor_id(s, tid)
            res = await BillingAutomationService.run_overdue_ageing_and_reminders(
                s, tid, clock=eval_dt, actor_user_id=actor
            )
            reminders += res.reminders_sent
            escalations += res.escalations_sent
        return {
            "tenants_processed": len(tids),
            "reminders_sent": reminders,
            "escalations_sent": escalations,
            "balance_mutated": False,
        }

    async def _dispatch() -> dict[str, Any]:
        if session is not None:
            return await _run_db(session)
        factory = get_session_factory()
        async with factory() as s:
            out = await _run_db(s)
            await s.commit()
            return out

    return await _execute_with_idempotency("send_overdue_reminders", eff_key, _dispatch)


async def run_reconcile_gateway_webhooks(
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
    clock: datetime | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    eval_dt = clock or datetime.now(UTC)
    eff_key = (
        idempotency_key
        or f"billing:gw-recon:{tenant_id or 'all'}:{eval_dt.strftime('%Y-%m-%d-%H')}"
    )

    async def _run_db(s: AsyncSession) -> dict[str, Any]:
        tids = await _resolve_target_tenants(s, tenant_id)
        checked = 0
        flagged = 0
        reconciled = 0
        for tid in tids:
            actor = await get_default_system_actor_id(s, tid)
            res = await BillingAutomationService.run_gateway_webhook_reconciliation(
                s, tid, clock=eval_dt, actor_user_id=actor
            )
            checked += res.checked_events
            flagged += res.flagged_unmatched
            reconciled += len(res.reconciled_ids)
        return {
            "tenants_processed": len(tids),
            "checked_events": checked,
            "flagged_unmatched": flagged,
            "reconciled_count": reconciled,
        }

    async def _dispatch() -> dict[str, Any]:
        if session is not None:
            return await _run_db(session)
        factory = get_session_factory()
        async with factory() as s:
            out = await _run_db(s)
            await s.commit()
            return out

    return await _execute_with_idempotency("reconcile_gateway_webhooks", eff_key, _dispatch)


async def run_monthly_closing_summaries(
    tenant_id: uuid.UUID | None = None,
    session: AsyncSession | None = None,
    clock: datetime | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    eval_dt = clock or datetime.now(UTC)
    eff_key = (
        idempotency_key or f"billing:monthly-close:{tenant_id or 'all'}:{eval_dt.strftime('%Y-%m')}"
    )

    async def _run_db(s: AsyncSession) -> dict[str, Any]:
        tids = await _resolve_target_tenants(s, tenant_id)
        sent = 0
        for tid in tids:
            policy = await BillingAutomationService.get_automation_policy(s, tid)
            if not policy.monthly_summary_auto_send:
                continue
            actor = await get_default_system_actor_id(s, tid)
            res = await BillingAutomationService.run_monthly_closing_summary(
                s, tid, clock=eval_dt, actor_user_id=actor
            )
            sent += res.notifications_created
        return {"tenants_processed": len(tids), "notifications_created": sent}

    async def _dispatch() -> dict[str, Any]:
        if session is not None:
            return await _run_db(session)
        factory = get_session_factory()
        async with factory() as s:
            out = await _run_db(s)
            await s.commit()
            return out

    return await _execute_with_idempotency("send_monthly_closing_summary", eff_key, _dispatch)


@celery_app.task(  # type: ignore[untyped-decorator]
    base=BaseRetryingTask,
    name="billing.check_quotation_expiries",
    queue="billing",
)
def check_quotation_expiries_task(tenant_id_str: str | None = None) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    return asyncio.run(run_check_quotation_expiries(tenant_id=tid))


@celery_app.task(  # type: ignore[untyped-decorator]
    base=BaseRetryingTask,
    name="billing.send_overdue_reminders",
    queue="billing",
)
def send_overdue_reminders_task(tenant_id_str: str | None = None) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    return asyncio.run(run_overdue_reminders_task(tenant_id=tid))


@celery_app.task(  # type: ignore[untyped-decorator]
    base=BaseRetryingTask,
    name="billing.reconcile_gateway_webhooks",
    queue="billing",
)
def reconcile_gateway_webhooks_task(tenant_id_str: str | None = None) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    return asyncio.run(run_reconcile_gateway_webhooks(tenant_id=tid))


@celery_app.task(  # type: ignore[untyped-decorator]
    base=BaseRetryingTask,
    name="billing.send_monthly_closing_summary",
    queue="billing",
)
def send_monthly_closing_summary_task(tenant_id_str: str | None = None) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    return asyncio.run(run_monthly_closing_summaries(tenant_id=tid))
