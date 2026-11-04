"""FastAPI Router for Super Admin Scheduled Job Health, Observability, and Manual Triggering."""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.licenses.lifecycle_service import get_license_lifecycle_service
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.lifecycle_service import get_subscription_lifecycle_service
from app.modules.super_admin.job_observability import get_job_observability_service
from app.modules.super_admin.jobs_schemas import (
    JobHealthResponse,
    JobRunTriggerRequest,
    JobRunTriggerResponse,
)
from app.modules.super_admin.permissions import require_permission

logger = logging.getLogger("app.jobs.router")

jobs_router = APIRouter(prefix="/super-admin/jobs", tags=["Super Admin - Jobs & Automation"])


async def _ensure_default_jobs_registered() -> None:
    """Ensures core scheduled lifecycle jobs are populated in the observability registry."""
    obs = get_job_observability_service()
    await obs.register_job(
        job_name="subscriptions.check_expiries",
        display_name="Subscription Expiry Enforcement",
        schedule="Every 1 Hour (0 * * * *)",
        description="Scans active subscriptions, marks expired ones, appends events, and invalidates gatekeeper caches.",
        queue="scheduled",
    )
    await obs.register_job(
        job_name="subscriptions.send_renewal_reminders",
        display_name="Subscription Renewal Reminders",
        schedule="Daily at 01:00 UTC (0 1 * * *)",
        description="Dispatches deduplicated 30-day and 7-day renewal reminder notices to laboratory administrators.",
        queue="scheduled",
    )
    await obs.register_job(
        job_name="licenses.check_activation_deadlines",
        display_name="License Activation Deadline Enforcement",
        schedule="Every 1 Hour (30 * * * *)",
        description="Marks unredeemed activation keys past their deadline cutoff as permanently EXPIRED.",
        queue="scheduled",
    )
    await obs.register_job(
        job_name="licenses.send_activation_deadline_reminders",
        display_name="Activation Deadline Reminders",
        schedule="Daily at 02:00 UTC (0 2 * * *)",
        description="Sends warning notices to registered emails for activation keys approaching cutoff deadline.",
        queue="scheduled",
    )


@jobs_router.get(
    "/health",
    response_model=JobHealthResponse,
    summary="Get scheduled jobs health and execution observability summary",
)
async def get_jobs_health(
    admin: PlatformAdmin = Depends(require_permission("system:view")),
) -> Any:
    """Returns execution status, failure counts, metrics, and schedules for all automated platform jobs."""
    await _ensure_default_jobs_registered()
    obs = get_job_observability_service()
    summary = await obs.get_job_health_summary()
    return summary


@jobs_router.post(
    "/{job_name}/run",
    response_model=JobRunTriggerResponse,
    summary="Manually trigger a scheduled job execution with optional simulated clock",
)
async def run_scheduled_job(
    job_name: str,
    payload: JobRunTriggerRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    admin: PlatformAdmin = Depends(require_permission("system:view")),
) -> Any:
    """Manually executes a scheduled job, optionally injecting a simulated time-travel clock."""
    await _ensure_default_jobs_registered()
    obs = get_job_observability_service()
    clock = payload.simulated_clock if payload else None

    sub_service = get_subscription_lifecycle_service()
    lic_service = get_license_lifecycle_service()

    import time

    start_time = time.perf_counter()
    clock_iso = clock.isoformat() if clock else None
    await obs.record_execution_start(job_name)

    try:
        if job_name == "subscriptions.check_expiries":
            result = await sub_service.check_subscription_expiries(db, clock=clock)
        elif job_name == "subscriptions.send_renewal_reminders":
            result = await sub_service.send_renewal_reminders(db, clock=clock)
        elif job_name == "licenses.check_activation_deadlines":
            result = await lic_service.check_license_activation_deadlines(db, clock=clock)
        elif job_name == "licenses.send_activation_deadline_reminders":
            result = await lic_service.send_activation_deadline_reminders(db, clock=clock)
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown scheduled job: '{job_name}'.",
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

        return JobRunTriggerResponse(
            job_name=job_name,
            status="SUCCESS",
            message=f"Scheduled job '{job_name}' completed successfully.",
            result=result,
        )
    except HTTPException:
        raise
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
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Execution of job '{job_name}' failed: {error_msg}",
        ) from exc
