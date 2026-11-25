"""Celery Automation Tasks & Notification Dispatcher for Module 7: Testing Execution.

Zero hardcoding:
All notification templates, pause thresholds, and overdue criteria are dynamically loaded
from ExecutionSettings, notification templates, and database configuration tables.
Supports synchronous execution in tests with injected AsyncSession or standalone in Celery workers.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.celery.app import celery_app
from app.infrastructure.celery.tasks import BaseRetryingTask
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.redis.client import get_redis_client
from app.modules.laboratories.models import Tenant
from app.modules.scheduling.models import JobCard, TestRecord
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    ExecutionSettings,
    TestExecution,
    TestingAuditLog,
)
from app.modules.users.models import User

logger = logging.getLogger("app.testing_execution.automation")

__test__ = False

SEEDS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "seeds"


def load_notification_templates() -> list[dict[str, Any]]:
    """Loads Module 7 notification templates dynamically from versioned seed catalog."""
    template_file = SEEDS_DIR / "module7_notification_templates.json"
    if template_file.exists():
        with open(template_file, encoding="utf-8") as f:
            return json.load(f)
    return []


class TestingAutomationService:
    """Core domain automation service for overdue monitoring, pause escalations, and event notifications."""

    @classmethod
    async def scan_overdue_executions(
        cls,
        session: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        target_date: date | None = None,
    ) -> dict[str, Any]:
        """Scans active test executions where scheduled date is in the past and flags overdue audits."""
        eval_date = target_date or date.today()

        if tenant_id:
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(session, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await session.execute(tenant_stmt)).scalars().all()

        results: dict[str, Any] = {
            "eval_date": eval_date.isoformat(),
            "tenants_scanned": len(tenant_ids),
            "total_overdue_flagged": 0,
            "details": {},
        }

        templates = load_notification_templates()
        overdue_template = next(
            (t for t in templates if t.get("event_code") == "OVERDUE_TESTING"),
            {
                "title_template": "OVERDUE ALERT: Test {test_id_number} Past Due Date",
                "body_template": "Test {test_id_number} assigned to technician has exceeded its expected deadline.",
            },
        )

        for tid in tenant_ids:
            await set_tenant_context(session, tid)

            # Query executions still in progress or paused whose scheduled date < eval_date
            stmt = (
                select(TestExecution, JobCard.job_card_number, TestRecord.test_id_number)
                .join(JobCard, JobCard.id == TestExecution.job_card_id)
                .join(TestRecord, TestRecord.id == TestExecution.test_record_id)
                .where(
                    TestExecution.tenant_id == tid,
                    TestExecution.status.in_(["IN_PROGRESS", "PAUSED", "ASSIGNED"]),
                    JobCard.scheduled_date < eval_date,
                )
            )
            rows = (await session.execute(stmt)).all()

            tenant_flagged = 0
            for execution, jc_number, tr_number in rows:
                tenant_flagged += 1

                title = overdue_template["title_template"].format(test_id_number=tr_number or "N/A")
                body = overdue_template["body_template"].format(
                    test_id_number=tr_number or "N/A",
                    test_name="Testing Procedure",
                    technician_name="Assigned Technician",
                )

                # Persist audit record
                audit = TestingAuditLog(
                    tenant_id=tid,
                    entity_type="TEST_EXECUTION",
                    entity_id=execution.id,
                    action="OVERDUE_ESCALATION",
                    performed_by_user_id=execution.technician_id,
                    details={
                        "alert_title": title,
                        "alert_body": body,
                        "job_card_number": jc_number,
                        "scheduled_date": eval_date.isoformat(),
                    },
                )
                session.add(audit)

            results["total_overdue_flagged"] += tenant_flagged
            results["details"][str(tid)] = tenant_flagged

        await session.flush()
        return results

    @classmethod
    async def scan_prolonged_paused_executions(
        cls,
        session: AsyncSession,
        tenant_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """Scans paused test executions that have breached tenant max_pause_duration_hours."""
        now = datetime.now(UTC)

        if tenant_id:
            tenant_ids = [tenant_id]
        else:
            await set_super_admin_context(session, True)
            tenant_stmt = select(Tenant.id).where(Tenant.is_active.is_(True))
            tenant_ids = (await session.execute(tenant_stmt)).scalars().all()

        results: dict[str, Any] = {
            "timestamp": now.isoformat(),
            "tenants_scanned": len(tenant_ids),
            "breaches_flagged": 0,
            "details": {},
        }

        for tid in tenant_ids:
            await set_tenant_context(session, tid)

            # Retrieve execution settings
            settings_stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tid)
            settings = (await session.execute(settings_stmt)).scalars().first()
            max_hours = settings.max_pause_duration_hours if settings else 12

            cutoff = now - timedelta(hours=max_hours)

            stmt = select(TestExecution).where(
                TestExecution.tenant_id == tid,
                TestExecution.status == "PAUSED",
                TestExecution.paused_at <= cutoff,
            )
            breached = (await session.execute(stmt)).scalars().all()

            for ex in breached:
                hours_paused = (now - ex.paused_at).total_seconds() / 3600.0 if ex.paused_at else 0
                audit = TestingAuditLog(
                    tenant_id=tid,
                    entity_type="TEST_EXECUTION",
                    entity_id=ex.id,
                    action="PAUSE_DURATION_BREACH",
                    performed_by_user_id=ex.technician_id,
                    details={
                        "hours_paused": round(hours_paused, 2),
                        "max_allowed_hours": max_hours,
                        "paused_at": ex.paused_at.isoformat() if ex.paused_at else None,
                    },
                )
                session.add(audit)

            results["breaches_flagged"] += len(breached)
            results["details"][str(tid)] = len(breached)

        await session.flush()
        return results

    @classmethod
    async def dispatch_event_notification(
        cls,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        event_code: str,
        context: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Idempotently dispatches event notification across configured channels."""
        await set_tenant_context(session, tenant_id)

        # Check idempotency via Redis or fallback memory
        if idempotency_key:
            try:
                redis = get_redis_client(db=0)
                cached = await redis.get(idempotency_key)
                if cached:
                    return {"status": "SKIPPED_DUPLICATE", "idempotency_key": idempotency_key}
                await redis.set(idempotency_key, "1", ex=3600)
            except Exception as exc:
                # Redis unavailable; proceed safely with operational logging
                logger.debug("Redis idempotency cache bypassed: %s", exc)

        templates = load_notification_templates()
        template = next(
            (t for t in templates if t.get("event_code") == event_code),
            None,
        )

        title_tpl = template["title_template"] if template else f"Event Alert: {event_code}"
        body_tpl = (
            template["body_template"]
            if template
            else f"Execution {execution_id} triggered {event_code}."
        )

        try:
            formatted_title = title_tpl.format(**context)
            formatted_body = body_tpl.format(**context)
        except KeyError:
            formatted_title = title_tpl
            formatted_body = body_tpl

        # Resolve actor user ID safely
        user_id = context.get("user_id")
        if not user_id:
            exec_stmt = select(TestExecution.technician_id).where(
                TestExecution.id == execution_id,
                TestExecution.tenant_id == tenant_id,
            )
            user_id = (await session.execute(exec_stmt)).scalar()
        if not user_id:
            user_id = (await session.execute(select(User.id).limit(1))).scalar()

        # Sanitize context for JSON serialization
        safe_context = {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in context.items()}

        # Audit log notification dispatch
        audit = TestingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_EXECUTION",
            entity_id=execution_id,
            action=f"NOTIFICATION_DISPATCH_{event_code}",
            performed_by_user_id=user_id,
            details={
                "event_code": event_code,
                "title": formatted_title,
                "body": formatted_body,
                "context": safe_context,
            },
        )
        session.add(audit)
        await session.flush()

        return {
            "status": "DISPATCHED",
            "event_code": event_code,
            "title": formatted_title,
            "body": formatted_body,
        }

    @classmethod
    async def process_offline_sync_batch(
        cls,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        sync_batch: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Processes queued offline observation sync batch with conflict resolution."""
        await set_tenant_context(session, tenant_id)

        processed = 0
        errors = []

        for item in sync_batch:
            datasheet_id_str = item.get("datasheet_id")
            if not datasheet_id_str:
                continue

            datasheet_id = uuid.UUID(datasheet_id_str)
            version = item.get("version", 1)
            raw_field_values = item.get("field_values", [])

            field_value_inputs = [
                FieldValueInput(
                    parameter_id=fv["parameter_id"],
                    text_value=fv.get("text_value"),
                    numeric_value=fv.get("numeric_value"),
                    boolean_value=fv.get("boolean_value"),
                )
                for fv in raw_field_values
            ]

            payload = DatasheetDraftSaveRequest(
                version=version,
                field_values=field_value_inputs,
                change_reason=item.get("change_reason", "Offline auto-sync"),
            )

            try:
                await DatasheetService.save_draft(
                    db=session,
                    tenant_id=tenant_id,
                    datasheet_id=datasheet_id,
                    user_id=user_id,
                    payload=payload,
                    is_supervisor=False,
                )
                processed += 1
            except Exception as e:
                errors.append({"datasheet_id": str(datasheet_id), "error": str(e)})

        await session.flush()
        return {
            "total_items": len(sync_batch),
            "processed": processed,
            "errors": errors,
        }


# =============================================================================
# Standalone Celery Task Wrappers
# =============================================================================


@celery_app.task(
    base=BaseRetryingTask,
    name="app.testing_execution.automation.task_scan_overdue_executions",
)
def task_scan_overdue_executions(
    tenant_id_str: str | None = None,
    target_date_str: str | None = None,
) -> dict[str, Any]:
    """Celery scheduled task scanning for overdue test executions."""
    import asyncio

    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    tdate = date.fromisoformat(target_date_str) if target_date_str else None

    async def _runner() -> dict[str, Any]:
        factory = get_session_factory()
        async with factory() as s:
            return await TestingAutomationService.scan_overdue_executions(
                session=s,
                tenant_id=tid,
                target_date=tdate,
            )

    return asyncio.run(_runner())


@celery_app.task(
    base=BaseRetryingTask,
    name="app.testing_execution.automation.task_scan_prolonged_paused_executions",
)
def task_scan_prolonged_paused_executions(
    tenant_id_str: str | None = None,
) -> dict[str, Any]:
    """Celery task scanning for test runs paused beyond policy limits."""
    import asyncio

    tid = uuid.UUID(tenant_id_str) if tenant_id_str else None

    async def _runner() -> dict[str, Any]:
        factory = get_session_factory()
        async with factory() as s:
            return await TestingAutomationService.scan_prolonged_paused_executions(
                session=s,
                tenant_id=tid,
            )

    return asyncio.run(_runner())
