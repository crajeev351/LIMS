"""FastAPI HTTP Router for L8.13 ISO/IEC 17025 Audit Trail & Compliance Export.

Mounted under `reports_router` (`/api/v1/reports` and `/api/v1/lab/reports`).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id as get_tenant_id
from app.common.deps import get_current_user_id, get_db
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.reports.audit_schemas import (
    AuditExportMetadataOptionsResponse,
    ReportAuditTrailResponse,
)
from app.modules.reports.audit_service import ReportAuditService

audit_export_router = APIRouter(tags=["ISO 17025 Audit Trail & Compliance Export"])


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@audit_export_router.get(
    "/audit-export/metadata/options",
    response_model=AuditExportMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get ISO 17025 Audit Export Metadata Options",
)
async def get_audit_export_metadata_options(
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> AuditExportMetadataOptionsResponse:
    """Return dynamic L8.13 export formats, categories, and SHA-256 hash chain configuration."""
    return ReportAuditService.get_metadata_options()


@audit_export_router.get(
    "/{report_id}/audit-trail",
    response_model=ReportAuditTrailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Full ISO 17025 Audit Trail for Test Report",
)
async def get_report_audit_trail(
    report_id: uuid.UUID,
    include_snapshots: bool = Query(False),
    category: str | None = Query(None),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportAuditTrailResponse:
    """Aggregate complete sample-to-release traceability with cumulative SHA-256 hash chain."""
    return await ReportAuditService.build_report_audit_trail(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        include_snapshots=include_snapshots,
        category_filter=category,
    )


@audit_export_router.get(
    "/{report_id}/audit-export",
    status_code=status.HTTP_200_OK,
    summary="Export Tamper-Evident ISO 17025 Audit Dossier (JSON / CSV)",
)
async def export_report_audit_trail(
    report_id: uuid.UUID,
    request: Request,
    export_format: str = Query("json", alias="format"),
    include_snapshots: bool = Query(True),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> Response:
    """Download hash-chained ISO/IEC 17025 compliance bundle as JSON or CSV."""
    (
        payload_bytes,
        media_type,
        filename,
        bundle_sha,
        tail_hash,
    ) = await ReportAuditService.export_report_audit_trail(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        export_format=export_format,
        include_snapshots=include_snapshots,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Audit-Bundle-SHA256": bundle_sha,
            "X-Audit-Tail-Hash": tail_hash,
            "Cache-Control": "no-store",
        },
    )
