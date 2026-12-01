"""API Router for Test Report Generation and Management."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id as get_tenant_id
from app.common.deps import get_current_user_id, get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.modules.reports.models import TestReport, TestReportVersion
from app.modules.reports.schemas import (
    ReportAmendRequest,
    ReportGenerationRequest,
    ReportGenerationResponse,
    ReportListResponse,
    ReportReleaseRequest,
    TestReportResponse,
    TestReportVersionResponse,
)
from app.modules.reports.service import ReportGenerationService

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post(
    "/generate",
    response_model=ReportGenerationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a test report PDF for a job card",
)
async def generate_report(
    request: ReportGenerationRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ReportGenerationResponse:
    """Generate a test report PDF from a job card using a report template.

    - Allocates ULR via NumberingService (format: ULR-TC1234-2025-000123)
    - Assembles data snapshot (datasheets, equipment, deviations, formulas, samples)
    - Validates 5 quality invariants (ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTH_SIGNATORY)
    - Renders HTML via Jinja2 template
    - Generates PDF via WeasyPrint
    - Uploads PDF to S3
    - Returns TestReportVersion with PDF metadata
    """
    service = ReportGenerationService(db)

    try:
        version = await service.generate_report(
            job_card_id=request.job_card_id,
            template_id=request.template_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        return ReportGenerationResponse(
            version_id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            ulr_number=version.report.ulr_number,
            report_number=version.report.report_number,
            status=version.status,
            pdf_file_key=version.pdf_file_key,
            pdf_hash_sha256=version.pdf_hash_sha256,
            pdf_size_bytes=version.pdf_size_bytes,
            quality_invariants_validated=version.quality_invariants_validated,
            validation_errors=version.validation_errors,
            generated_at=version.generated_at,
        )
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Report generation failed: {str(e)}",
        ) from e


@router.get(
    "/",
    response_model=ReportListResponse,
    summary="List test reports for the tenant",
)
async def list_reports(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    job_card_id: uuid.UUID | None = Query(None),
    customer_id: uuid.UUID | None = Query(None),
) -> ReportListResponse:
    """List test reports with pagination and filtering."""
    from sqlalchemy import func, select
    from sqlalchemy.orm import selectinload

    stmt = select(TestReport).where(TestReport.tenant_id == tenant_id)

    if status_filter:
        stmt = stmt.where(TestReport.status == status_filter)
    if job_card_id:
        stmt = stmt.where(TestReport.job_card_id == job_card_id)
    if customer_id:
        stmt = stmt.where(TestReport.customer_id == customer_id)

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    # Paginate
    stmt = stmt.order_by(TestReport.generated_at.desc().nullslast())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    stmt = stmt.options(selectinload(TestReport.versions))

    result = await db.execute(stmt)
    reports = result.scalars().all()

    items = []
    for r in reports:
        current_version = r.versions[0] if r.versions else None
        items.append(
            TestReportResponse(
                id=r.id,
                job_card_id=r.job_card_id,
                template_id=r.template_id,
                ulr_number=r.ulr_number,
                report_number=r.report_number,
                status=r.status,
                current_version_id=r.current_version_id,
                current_version_number=current_version.version_number if current_version else None,
                generated_at=r.generated_at,
                released_at=r.released_at,
            )
        )

    return ReportListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
    )


@router.get(
    "/{report_id}",
    response_model=TestReportResponse,
    summary="Get test report by ID",
)
async def get_report(
    report_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> TestReportResponse:
    """Get a single test report with its versions."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    stmt = (
        select(TestReport)
        .where(TestReport.id == report_id, TestReport.tenant_id == tenant_id)
        .options(selectinload(TestReport.versions))
    )
    result = await db.execute(stmt)
    report = result.scalar_one_or_none()

    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")

    current_version = report.versions[0] if report.versions else None
    return TestReportResponse(
        id=report.id,
        job_card_id=report.job_card_id,
        template_id=report.template_id,
        ulr_number=report.ulr_number,
        report_number=report.report_number,
        status=report.status,
        current_version_id=report.current_version_id,
        current_version_number=current_version.version_number if current_version else None,
        generated_at=report.generated_at,
        released_at=report.released_at,
    )


@router.get(
    "/{report_id}/versions",
    response_model=list[TestReportVersionResponse],
    summary="Get all versions for a test report",
)
async def get_report_versions(
    report_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> list[TestReportVersionResponse]:
    """Get all versions for a test report."""
    from sqlalchemy import select

    stmt = (
        select(TestReportVersion)
        .where(TestReportVersion.report_id == report_id, TestReportVersion.tenant_id == tenant_id)
        .order_by(TestReportVersion.version_number.desc())
    )
    result = await db.execute(stmt)
    versions = result.scalars().all()

    return [
        TestReportVersionResponse(
            id=v.id,
            report_id=v.report_id,
            version_number=v.version_number,
            status=v.status,
            template_id=v.template_id,
            pdf_file_key=v.pdf_file_key,
            pdf_hash_sha256=v.pdf_hash_sha256,
            pdf_size_bytes=v.pdf_size_bytes,
            quality_invariants_validated=v.quality_invariants_validated,
            validation_errors=v.validation_errors,
            generated_at=v.generated_at,
            signed_at=v.signed_at,
            released_at=v.released_at,
            is_locked=v.is_locked,
        )
        for v in versions
    ]


@router.get(
    "/versions/{version_id}",
    response_model=TestReportVersionResponse,
    summary="Get a specific report version",
)
async def get_report_version(
    version_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> TestReportVersionResponse:
    """Get a specific report version by ID."""
    from sqlalchemy import select

    stmt = select(TestReportVersion).where(
        TestReportVersion.id == version_id,
        TestReportVersion.tenant_id == tenant_id,
    )
    result = await db.execute(stmt)
    version = result.scalar_one_or_none()

    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report version not found"
        )

    return TestReportVersionResponse(
        id=version.id,
        report_id=version.report_id,
        version_number=version.version_number,
        status=version.status,
        template_id=version.template_id,
        pdf_file_key=version.pdf_file_key,
        pdf_hash_sha256=version.pdf_hash_sha256,
        pdf_size_bytes=version.pdf_size_bytes,
        quality_invariants_validated=version.quality_invariants_validated,
        validation_errors=version.validation_errors,
        generated_at=version.generated_at,
        signed_at=version.signed_at,
        released_at=version.released_at,
        is_locked=version.is_locked,
    )


@router.post(
    "/{report_id}/release",
    response_model=TestReportVersionResponse,
    summary="Release a signed report version (final immutable release)",
)
async def release_report(
    report_id: uuid.UUID,
    request: ReportReleaseRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestReportVersionResponse:
    """Release a signed report version.

    Only SIGNED versions can be released. Released versions are immutable (is_locked=true).
    """
    service = ReportGenerationService(db)

    try:
        version = await service.release_report(
            report_id=report_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

        return TestReportVersionResponse(
            id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            status=version.status,
            template_id=version.template_id,
            pdf_file_key=version.pdf_file_key,
            pdf_hash_sha256=version.pdf_hash_sha256,
            pdf_size_bytes=version.pdf_size_bytes,
            quality_invariants_validated=version.quality_invariants_validated,
            validation_errors=version.validation_errors,
            generated_at=version.generated_at,
            signed_at=version.signed_at,
            released_at=version.released_at,
            is_locked=version.is_locked,
        )
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Release failed: {str(e)}",
        ) from e


@router.post(
    "/{report_id}/amend",
    response_model=ReportGenerationResponse,
    summary="Create an amendment version for a released report",
)
async def amend_report(
    report_id: uuid.UUID,
    request: ReportAmendRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ReportGenerationResponse:
    """Create an amendment version for a released report.

    Only RELEASED reports can be amended. Creates a new version with same template.
    """
    service = ReportGenerationService(db)

    try:
        version = await service.amend_report(
            report_id=report_id,
            tenant_id=tenant_id,
            user_id=user_id,
            amendment_reason=request.amendment_reason,
        )

        return ReportGenerationResponse(
            version_id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            ulr_number=version.report.ulr_number,
            report_number=version.report.report_number,
            status=version.status,
            pdf_file_key=version.pdf_file_key,
            pdf_hash_sha256=version.pdf_hash_sha256,
            pdf_size_bytes=version.pdf_size_bytes,
            quality_invariants_validated=version.quality_invariants_validated,
            validation_errors=version.validation_errors,
            generated_at=version.generated_at,
        )
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Amendment failed: {str(e)}",
        ) from e


@router.get(
    "/versions/{version_id}/pdf",
    summary="Download PDF for a report version",
)
async def download_report_pdf(
    version_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> Any:
    """Download the PDF file for a report version.

    Returns a pre-signed S3 URL for direct download.
    """
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.infrastructure.storage.service import get_storage_service

    stmt = (
        select(TestReportVersion)
        .options(selectinload(TestReportVersion.report))
        .where(
            TestReportVersion.id == version_id,
            TestReportVersion.tenant_id == tenant_id,
        )
    )
    result = await db.execute(stmt)
    version = result.scalar_one_or_none()

    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report version not found"
        )

    if not version.pdf_file_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PDF not generated for this version"
        )

    storage = get_storage_service()
    presigned_url = storage.generate_presigned_download_url(
        tenant_id=str(tenant_id),
        object_key=version.pdf_file_key,
        expires_in=3600,  # 1 hour
    )

    return {
        "download_url": presigned_url,
        "filename": f"{version.report.ulr_number}_v{version.version_number}.pdf",
        "size_bytes": version.pdf_size_bytes,
        "sha256": version.pdf_hash_sha256,
    }


@router.get(
    "/versions/{version_id}/html",
    response_model=str,
    summary="Get rendered HTML for a report version (for preview)",
)
async def get_report_html(
    version_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> str:
    """Get the rendered HTML content for a report version (for preview)."""
    from sqlalchemy import select

    stmt = select(TestReportVersion).where(
        TestReportVersion.id == version_id,
        TestReportVersion.tenant_id == tenant_id,
    )
    result = await db.execute(stmt)
    version = result.scalar_one_or_none()

    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report version not found"
        )

    return version.html_content
