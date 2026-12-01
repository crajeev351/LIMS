"""FastAPI HTTP Router for L8.10 Report Archival, Retention & Controlled Versioning.

Mounted under reports_router (/api/v1/reports and /api/v1/lab/reports).
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, status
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
from app.modules.reports.archival_versioning_schemas import (
    ArchivalMetadataOptionsResponse,
    ArchiveReportRequest,
    ReportArchivalStatusResponse,
    ReportRegisterListResponse,
    ReportRevisionCreateRequest,
    ReportVersionCompareResponse,
    ReportVersionHistoryResponse,
    UpdateReportRetentionRequest,
)
from app.modules.reports.archival_versioning_service import ReportArchivalVersioningService
from app.modules.reports.schemas import ReportGenerationResponse

archival_versioning_router = APIRouter(tags=["Report Archival & Versioning"])


@archival_versioning_router.get(
    "/archival/metadata/options",
    response_model=ArchivalMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Report Archival, Retention & Revision Metadata Options",
)
async def get_archival_metadata_options(
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ArchivalMetadataOptionsResponse:
    """Return dynamic retention policies, archive statuses, and controlled revision patterns."""
    return ReportArchivalVersioningService.get_metadata_options()


@archival_versioning_router.get(
    "/register",
    response_model=ReportRegisterListResponse,
    status_code=status.HTTP_200_OK,
    summary="Search & Filter Official ISO 17025 Report Register",
)
async def search_report_register(
    search: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    archive_status: str | None = Query(None),
    include_archived: bool = Query(True),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportRegisterListResponse:
    """Search test reports by ULR, report number, job card, customer, lifecycle state, and archive status."""
    return await ReportArchivalVersioningService.search_report_register(
        db=db,
        tenant_id=tenant_id,
        search=search,
        status_filter=status_filter,
        archive_status=archive_status,
        include_archived=include_archived,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )


@archival_versioning_router.get(
    "/{report_id}/versions/history",
    response_model=ReportVersionHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Controlled Revision History & Supersede Lineage",
)
async def get_report_version_history(
    report_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportVersionHistoryResponse:
    """Return complete immutable version history including superseded and archived versions."""
    return await ReportArchivalVersioningService.get_version_history(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
    )


@archival_versioning_router.get(
    "/{report_id}/versions/compare",
    response_model=ReportVersionCompareResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare Two Revisions of a Test Report Side-by-Side",
)
async def compare_report_versions(
    report_id: uuid.UUID,
    version_a_id: uuid.UUID = Query(...),
    version_b_id: uuid.UUID = Query(...),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportVersionCompareResponse:
    """Compare metadata, cryptographic hashes, and test results between two revisions."""
    return await ReportArchivalVersioningService.compare_versions(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        version_a_id=version_a_id,
        version_b_id=version_b_id,
    )


@archival_versioning_router.post(
    "/{report_id}/revise",
    response_model=ReportGenerationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Controlled Report Revision (-R1, -R2)",
)
async def create_controlled_report_revision(
    report_id: uuid.UUID,
    payload: ReportRevisionCreateRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.CREATE.value)
    ),
) -> ReportGenerationResponse:
    """Generate controlled revision preserving immutable earlier versions and requiring fresh sign-off."""
    return await ReportArchivalVersioningService.create_controlled_revision(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
    )


@archival_versioning_router.post(
    "/{report_id}/archive",
    response_model=ReportArchivalStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive or Legal-Hold Test Report",
)
async def archive_report(
    report_id: uuid.UUID,
    payload: ArchiveReportRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportArchivalStatusResponse:
    """Archive report under retention policy synchronized with linked Sample retention dates."""
    return await ReportArchivalVersioningService.archive_report(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
    )


@archival_versioning_router.put(
    "/{report_id}/retention",
    response_model=ReportArchivalStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Report Retention Policy or Legal Hold Status",
)
async def update_report_retention(
    report_id: uuid.UUID,
    payload: UpdateReportRetentionRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> ReportArchivalStatusResponse:
    """Modify report retention schedule or archive/legal-hold classification with audit log."""
    return await ReportArchivalVersioningService.update_retention(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
    )
