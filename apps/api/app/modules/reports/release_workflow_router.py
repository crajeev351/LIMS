"""FastAPI HTTP Router for L8.9 Report Final Approval & Release Workflow.

Mounted under reports_router (/api/v1/reports and /api/v1/lab/reports).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id as get_tenant_id,
)
from app.common.deps import (
    get_current_user_id,
    get_db,
)
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.reports.release_workflow_schemas import (
    ApproveAndReleaseReportRequest,
    RejectReportRequest,
    ReleaseQueueListResponse,
    ReleaseWorkflowMetadataResponse,
    ReportReleaseSegregationPolicy,
    ReportWorkflowHistoryResponse,
    ReportWorkflowTransitionResponse,
    SubmitForReleaseRequest,
    SubmitForSignatoryRequest,
    UpdateReleasePolicyRequest,
    WithdrawReportRequest,
)
from app.modules.reports.release_workflow_service import ReportReleaseWorkflowService

release_workflow_router = APIRouter(tags=["Report Approval & Release Workflow"])


@release_workflow_router.get(
    "/release-workflow/metadata/options",
    response_model=ReleaseWorkflowMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Report Approval & Release Workflow Metadata Options",
)
async def get_release_workflow_metadata(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReleaseWorkflowMetadataResponse:
    """Return TEST_REPORT workflow states, rejection reasons, checklist items, and segregation policy."""
    return await ReportReleaseWorkflowService.get_release_metadata_options(
        db=db,
        tenant_id=tenant_id,
    )


@release_workflow_router.put(
    "/release-workflow/policy",
    response_model=ReportReleaseSegregationPolicy,
    status_code=status.HTTP_200_OK,
    summary="Configure Laboratory Report Release Segregation Policy",
)
async def update_release_workflow_policy(
    payload: UpdateReleasePolicyRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.EDIT.value)
    ),
) -> ReportReleaseSegregationPolicy:
    """Update tenant segregation of duties & release verification settings."""
    return await ReportReleaseWorkflowService.update_release_policy(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        payload=payload,
    )


@release_workflow_router.get(
    "/release-queue",
    response_model=ReleaseQueueListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Report Approval & Release Queue",
)
async def list_release_queue(
    status_filter: str | None = Query(None, alias="status"),
    pending_only: bool = Query(False),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReleaseQueueListResponse:
    """List reports in approval/release queue with verification status and counts."""
    return await ReportReleaseWorkflowService.list_release_queue(
        db=db,
        tenant_id=tenant_id,
        status_filter=status_filter,
        pending_only=pending_only,
    )


@release_workflow_router.post(
    "/{report_id}/submit-for-signatory",
    response_model=ReportWorkflowTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Draft Report for Authorized Signatory Review",
)
async def submit_report_for_signatory(
    report_id: uuid.UUID,
    payload: SubmitForSignatoryRequest | None = Body(default=None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.CREATE.value)
    ),
) -> ReportWorkflowTransitionResponse:
    """Transition DRAFT report into PENDING_SIGNATORY state."""
    return await ReportReleaseWorkflowService.submit_for_signatory(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload or SubmitForSignatoryRequest(),
    )


@release_workflow_router.post(
    "/{report_id}/submit-for-release",
    response_model=ReportWorkflowTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Signed Report for Final Release Approval",
)
async def submit_report_for_release(
    report_id: uuid.UUID,
    payload: SubmitForReleaseRequest | None = Body(default=None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportWorkflowTransitionResponse:
    """Transition SIGNED report into PENDING_RELEASE state after verifying signature integrity."""
    return await ReportReleaseWorkflowService.submit_for_release(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload or SubmitForReleaseRequest(),
    )


@release_workflow_router.post(
    "/{report_id}/approve-release",
    response_model=ReportWorkflowTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve & Release Official Test Report (Immutable Lock)",
)
async def approve_and_release_report(
    report_id: uuid.UUID,
    request: Request,
    payload: ApproveAndReleaseReportRequest | None = Body(default=None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportWorkflowTransitionResponse:
    """Perform final approval & immutable release enforcing SoD, signature verification, and checklist."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return await ReportReleaseWorkflowService.approve_and_release(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload or ApproveAndReleaseReportRequest(),
        ip_address=client_ip,
        user_agent=user_agent,
    )


@release_workflow_router.post(
    "/{report_id}/reject",
    response_model=ReportWorkflowTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject Report Prior to Release",
)
async def reject_report(
    report_id: uuid.UUID,
    request: Request,
    payload: RejectReportRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportWorkflowTransitionResponse:
    """Reject a non-released report with catalogue reason or explanation."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return await ReportReleaseWorkflowService.reject_report(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@release_workflow_router.post(
    "/{report_id}/withdraw",
    response_model=ReportWorkflowTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Withdraw / Recall Released Report",
)
async def withdraw_report(
    report_id: uuid.UUID,
    request: Request,
    payload: WithdrawReportRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportWorkflowTransitionResponse:
    """Formally recall/withdraw a released report while preserving immutable auditor history."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return await ReportReleaseWorkflowService.withdraw_report(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@release_workflow_router.get(
    "/{report_id}/workflow-history",
    response_model=ReportWorkflowHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Complete Report Approval, Signing, Release, and Withdrawal History",
)
async def get_report_workflow_history(
    report_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportWorkflowHistoryResponse:
    """Return full chronological audit trail for a report and its versions."""
    return await ReportReleaseWorkflowService.get_workflow_history(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
    )
