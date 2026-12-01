"""FastAPI HTTP Router for L8.8 Report Preview & Digital Signature Capture.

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
from app.modules.reports.preview_signature_schemas import (
    LiveReportPreviewRequest,
    ReportPreviewResponse,
    ReportSignatureRecordResponse,
    SignatureConfigOptionsResponse,
    SignReportVersionRequest,
    SignReportVersionResponse,
    VerifyReportSignatureResponse,
)
from app.modules.reports.preview_signature_service import ReportPreviewSignatureService

preview_signature_router = APIRouter(tags=["Report Preview & Digital Signature"])


@preview_signature_router.get(
    "/signature-config/options",
    response_model=SignatureConfigOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Report Preview Watermarks & Signature Capture Metadata Options",
)
async def get_signature_config_options(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> SignatureConfigOptionsResponse:
    """Return dynamic watermark presets, capture modes, verification states, and eligible signatories."""
    return await ReportPreviewSignatureService.get_config_options(db=db, tenant_id=tenant_id)


@preview_signature_router.post(
    "/preview",
    response_model=ReportPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Render Non-Persistent Live HTML Report Preview",
)
async def preview_live_report(
    payload: LiveReportPreviewRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportPreviewResponse:
    """Render live HTML preview directly from job-card datasheets without persisting or consuming ULR."""
    return await ReportPreviewSignatureService.generate_live_preview(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
    )


@preview_signature_router.get(
    "/versions/{version_id}/preview",
    response_model=ReportPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview Existing Report Version HTML with Signature & Invariants",
)
async def preview_report_version(
    version_id: uuid.UUID,
    watermark_code: str | None = Query(None),
    include_draft_watermark: bool = Query(True),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportPreviewResponse:
    """Preview an existing report version including signature status and quality invariants."""
    return await ReportPreviewSignatureService.get_version_preview(
        db=db,
        tenant_id=tenant_id,
        version_id=version_id,
        watermark_code=watermark_code,
        include_draft_watermark=include_draft_watermark,
    )


@preview_signature_router.get(
    "/versions/{version_id}/signatures",
    response_model=list[ReportSignatureRecordResponse],
    status_code=status.HTTP_200_OK,
    summary="List Captured Digital Signatures on a Report Version",
)
async def list_version_signatures(
    version_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> list[ReportSignatureRecordResponse]:
    """List digital signature records captured for a report version."""
    return await ReportPreviewSignatureService.list_version_signatures(
        db=db,
        tenant_id=tenant_id,
        version_id=version_id,
    )


@preview_signature_router.post(
    "/versions/{version_id}/sign",
    response_model=SignReportVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Digitally Sign a Report Version",
)
async def sign_report_version(
    version_id: uuid.UUID,
    request: Request,
    payload: SignReportVersionRequest | None = Body(default=None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> SignReportVersionResponse:
    """Capture and cryptographically bind an authorized signatory digital signature onto a version."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return await ReportPreviewSignatureService.sign_report_version(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        version_id=version_id,
        payload=payload or SignReportVersionRequest(),
        ip_address=client_ip,
        user_agent=user_agent,
    )


@preview_signature_router.post(
    "/versions/{version_id}/verify-signature",
    response_model=VerifyReportSignatureResponse,
    status_code=status.HTTP_200_OK,
    summary="Cryptographically Verify Report Version Digital Signature",
)
async def verify_version_signature(
    version_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> VerifyReportSignatureResponse:
    """Recompute document hash and HMAC-SHA256 signature digest to verify version integrity."""
    return await ReportPreviewSignatureService.verify_version_signature(
        db=db,
        tenant_id=tenant_id,
        version_id=version_id,
    )


@preview_signature_router.get(
    "/{report_id}/preview",
    response_model=ReportPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview Current Report Version HTML with Signature Status",
)
async def preview_report(
    report_id: uuid.UUID,
    watermark_code: str | None = Query(None),
    include_draft_watermark: bool = Query(True),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportPreviewResponse:
    """Preview a report's latest version with full metadata, watermark, and signature details."""
    return await ReportPreviewSignatureService.get_version_preview(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        watermark_code=watermark_code,
        include_draft_watermark=include_draft_watermark,
    )


@preview_signature_router.post(
    "/{report_id}/sign",
    response_model=SignReportVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Digitally Sign Current Version of a Report",
)
async def sign_report(
    report_id: uuid.UUID,
    request: Request,
    payload: SignReportVersionRequest | None = Body(default=None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> SignReportVersionResponse:
    """Digitally sign the current version of a test report."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return await ReportPreviewSignatureService.sign_report_version(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        report_id=report_id,
        payload=payload or SignReportVersionRequest(),
        ip_address=client_ip,
        user_agent=user_agent,
    )
