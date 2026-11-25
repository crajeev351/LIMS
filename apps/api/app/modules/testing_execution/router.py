"""FastAPI Router for Module 7 Part L7.2: Testing Execution Lifecycle & Technician Workbench.

Endpoints:
- GET  /api/v1/lab/technician/dashboard: Personalized technician workbench
- GET  /api/v1/lab/job-cards/{job_card_id}/execution-context: Scoped job card context
- POST /api/v1/lab/executions/start: Start testing execution with sample verification & equipment check
- POST /api/v1/lab/executions/{execution_id}/pause: Pause active run with reason catalogue audit
- POST /api/v1/lab/executions/{execution_id}/resume: Resume paused run
- POST /api/v1/lab/executions/{execution_id}/complete: Mark execution complete
- POST /api/v1/lab/executions/{execution_id}/raise-issue: Put execution on hold
- GET  /api/v1/lab/executions/{execution_id}: Execution details
- GET  /api/v1/lab/executions/{execution_id}/events: Append-only lifecycle progression trail
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.testing_execution.schemas import (
    ExecutionCompletePayload,
    ExecutionIssuePayload,
    ExecutionPausePayload,
    ExecutionResumePayload,
    ExecutionStartPayload,
    JobCardExecutionContextResponse,
    TechnicianDashboardSummary,
    TestExecutionEventResponse,
    TestExecutionResponse,
)
from app.modules.testing_execution.service import ExecutionService

__test__ = False

execution_router = APIRouter(
    prefix="/lab",
    tags=["Testing Execution (Module 7)"],
)


@execution_router.get(
    "/technician/dashboard",
    response_model=TechnicianDashboardSummary,
    summary="Technician Testing Workbench Dashboard",
)
async def get_technician_dashboard(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TechnicianDashboardSummary:
    """Returns personalized workbench metrics, pending queues, and active runs for the logged-in technician."""
    return await ExecutionService.get_technician_dashboard(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
    )


@execution_router.get(
    "/job-cards/{job_card_id}/execution-context",
    response_model=JobCardExecutionContextResponse,
    summary="Get Scoped Job Card Execution Context",
)
async def get_job_card_execution_context(
    job_card_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardExecutionContextResponse:
    """Retrieves execution context, pinned method/formula/template versions, and required sample checks."""
    return await ExecutionService.get_job_card_execution_context(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
        user_id=user_id,
    )


@execution_router.post(
    "/executions/start",
    response_model=TestExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start Test Execution",
)
async def start_execution(
    payload: ExecutionStartPayload,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestExecutionResponse:
    """Initiates test execution enforcing mandatory sample verification and equipment calibration readiness."""
    return await ExecutionService.start_execution(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        payload=payload,
    )


@execution_router.post(
    "/executions/{execution_id}/pause",
    response_model=TestExecutionResponse,
    summary="Pause Test Execution",
)
async def pause_execution(
    execution_id: uuid.UUID,
    payload: ExecutionPausePayload,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestExecutionResponse:
    """Pauses an active test run recording reason code and timestamp in the audit trail."""
    return await ExecutionService.pause_execution(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@execution_router.post(
    "/executions/{execution_id}/resume",
    response_model=TestExecutionResponse,
    summary="Resume Test Execution",
)
async def resume_execution(
    execution_id: uuid.UUID,
    payload: ExecutionResumePayload,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestExecutionResponse:
    """Resumes a paused test run and accumulates total pause duration."""
    return await ExecutionService.resume_execution(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@execution_router.post(
    "/executions/{execution_id}/complete",
    response_model=TestExecutionResponse,
    summary="Complete Test Execution",
)
async def complete_execution(
    execution_id: uuid.UUID,
    payload: ExecutionCompletePayload,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestExecutionResponse:
    """Marks a test run completed and prepares datasheet for final submission."""
    return await ExecutionService.complete_execution(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@execution_router.post(
    "/executions/{execution_id}/raise-issue",
    response_model=TestExecutionResponse,
    summary="Raise Issue / Put Execution On Hold",
)
async def raise_issue(
    execution_id: uuid.UUID,
    payload: ExecutionIssuePayload,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestExecutionResponse:
    """Places execution in ON_HOLD status due to an operational, specimen, or instrument impediment."""
    return await ExecutionService.raise_issue(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@execution_router.get(
    "/executions/{execution_id}",
    response_model=TestExecutionResponse,
    summary="Get Test Execution Detail",
)
async def get_execution(
    execution_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestExecutionResponse:
    """Returns execution entity details including attached event history."""
    return await ExecutionService.get_execution(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )


@execution_router.get(
    "/executions/{execution_id}/events",
    response_model=list[TestExecutionEventResponse],
    summary="Get Execution Progression Events",
)
async def get_execution_events(
    execution_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[TestExecutionEventResponse]:
    """Returns complete append-only progression history for an execution."""
    return await ExecutionService.get_execution_events(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )
