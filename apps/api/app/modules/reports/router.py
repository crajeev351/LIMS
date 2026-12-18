"""API Router for Test Report Generation and Management."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id as get_tenant_id
from app.common.deps import get_current_user_id, get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.modules.catalogues.report_template_schemas import (
    ReportTemplatePreviewRequest,
    ReportTemplatePreviewResponse,
    ResolvedReportTemplateResponse,
    TemplateMetadataOptionsResponse,
)
from app.modules.catalogues.report_template_service import ReportTemplateService
from app.modules.reports.archival_versioning_router import archival_versioning_router
from app.modules.reports.audit_router import audit_export_router
from app.modules.reports.delivery_router import lab_report_delivery_router
from app.modules.reports.models import TestReport, TestReportVersion
from app.modules.reports.preview_signature_router import preview_signature_router
from app.modules.reports.release_workflow_router import release_workflow_router
from app.modules.reports.schemas import (
    ReadyJobCardReportItem,
    ReadyJobCardReportListResponse,
    ReportAmendRequest,
    ReportGenerationRequest,
    ReportGenerationResponse,
    ReportListResponse,
    ReportReleaseRequest,
    TestReportResponse,
    TestReportVersionResponse,
)
from app.modules.reports.service import ReportGenerationService
from app.modules.reports.signatory_router import signatory_router

router = APIRouter(prefix="/reports", tags=["reports"])
router.include_router(signatory_router)
router.include_router(preview_signature_router)
router.include_router(release_workflow_router)
router.include_router(archival_versioning_router)
router.include_router(lab_report_delivery_router)
router.include_router(audit_export_router)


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
        from sqlalchemy import select as sa_select

        rep_row = (
            await db.execute(
                sa_select(TestReport.ulr_number, TestReport.report_number).where(
                    TestReport.id == version.report_id
                )
            )
        ).first()
        ulr_no = rep_row[0] if rep_row else version.report.ulr_number
        rpt_no = rep_row[1] if rep_row else version.report.report_number

        return ReportGenerationResponse(
            version_id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            ulr_number=ulr_no,
            report_number=rpt_no,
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

    from app.modules.billing.document_utils import get_readonly_report_billing_status

    items = []
    for r in reports:
        current_version = r.versions[0] if r.versions else None
        b_status = await get_readonly_report_billing_status(
            db,
            tenant_id,
            job_card_id=r.job_card_id,
            customer_id=r.customer_id,
        )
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
                billing_status_summary=b_status,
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
    "/templates/metadata/options",
    response_model=TemplateMetadataOptionsResponse,
    summary="Get report template categories and configuration metadata (L8.6)",
)
async def get_report_template_metadata_options(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> TemplateMetadataOptionsResponse:
    """Delegates to ReportTemplateService.get_metadata_options."""
    return await ReportTemplateService.get_metadata_options(db=db, tenant_id=tenant_id)


@router.get(
    "/templates/{template_id}/effective",
    response_model=ResolvedReportTemplateResponse,
    summary="Resolve effective report template with parent inheritance (L8.6)",
)
async def get_effective_report_template(
    template_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> ResolvedReportTemplateResponse:
    """Delegates to ReportTemplateService.resolve_effective_template."""
    return await ReportTemplateService.resolve_effective_template(
        db=db,
        template_id=template_id,
        tenant_id=tenant_id,
    )


@router.get(
    "/templates/{template_id}/preview",
    response_model=ReportTemplatePreviewResponse,
    summary="Preview report template HTML with sample data (L8.6)",
)
async def preview_report_template_get(
    template_id: uuid.UUID,
    include_draft_watermark: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> ReportTemplatePreviewResponse:
    """Delegates to ReportTemplateService.preview_template."""
    return await ReportTemplateService.preview_template(
        db=db,
        template_id=template_id,
        tenant_id=tenant_id,
        preview_req=ReportTemplatePreviewRequest(include_draft_watermark=include_draft_watermark),
    )


@router.post(
    "/templates/{template_id}/preview",
    response_model=ReportTemplatePreviewResponse,
    summary="Live preview report template HTML with transient overrides (L8.6)",
)
async def preview_report_template_post(
    template_id: uuid.UUID,
    payload: ReportTemplatePreviewRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> ReportTemplatePreviewResponse:
    """Delegates to ReportTemplateService.preview_template."""
    return await ReportTemplateService.preview_template(
        db=db,
        template_id=template_id,
        tenant_id=tenant_id,
        preview_req=payload,
    )


@router.get(
    "/ready-job-cards",
    response_model=ReadyJobCardReportListResponse,
    summary="List job cards ready for report generation or quality verification",
)
async def list_ready_job_cards(
    pending_only: bool = Query(
        default=False, description="Only return job cards without a report yet"
    ),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> ReadyJobCardReportListResponse:
    """List tenant job cards that have QUALITY_VERIFIED datasheets ready for report generation."""
    from sqlalchemy import select

    from app.infrastructure.db.rls import set_tenant_context
    from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
    from app.modules.customers.models import Customer
    from app.modules.inward.models import InwardEntry, Sample
    from app.modules.scheduling.models import JobCard, JobCardItem, TestRecord
    from app.modules.testing_execution.models import DatasheetRecord

    await set_tenant_context(db, tenant_id)

    rows = (
        await db.execute(
            select(JobCard, JobCardItem, DatasheetRecord, TestRecord)
            .join(JobCardItem, JobCardItem.job_card_id == JobCard.id)
            .join(DatasheetRecord, DatasheetRecord.test_record_id == JobCardItem.test_record_id)
            .join(TestRecord, TestRecord.id == JobCardItem.test_record_id)
            .where(
                JobCard.tenant_id == tenant_id,
                DatasheetRecord.tenant_id == tenant_id,
                DatasheetRecord.status.in_(["QUALITY_VERIFIED", "APPROVED"]),
            )
            .order_by(JobCard.scheduled_date.desc(), JobCard.created_at.desc())
        )
    ).all()

    if not rows:
        return ReadyJobCardReportListResponse(items=[], total=0)

    jc_ids = list({jc.id for jc, _, _, _ in rows})
    sample_ids = list({jci.sample_id for _, jci, _, _ in rows if jci.sample_id})
    inward_ids = list({tr.inward_entry_id for _, _, _, tr in rows if tr.inward_entry_id})
    lab_test_ids = list({tr.lab_test_id for _, _, _, tr in rows if tr.lab_test_id})

    sample_nums: dict[uuid.UUID, str] = {}
    if sample_ids:
        for s_id, s_num in (
            await db.execute(
                select(Sample.id, Sample.sample_number).where(Sample.id.in_(sample_ids))
            )
        ).all():
            sample_nums[s_id] = s_num

    cust_names: dict[uuid.UUID, str] = {}
    if inward_ids:
        for inw_id, org_nm, disp_nm in (
            await db.execute(
                select(InwardEntry.id, Customer.organization_name, Customer.name)
                .join(Customer, Customer.id == InwardEntry.customer_id)
                .where(InwardEntry.id.in_(inward_ids))
            )
        ).all():
            cust_names[inw_id] = org_nm or disp_nm

    test_names_map: dict[uuid.UUID, str] = {}
    if lab_test_ids:
        for lt_id, mt_name in (
            await db.execute(
                select(LaboratoryEnabledTest.id, MasterTest.name)
                .join(MasterTest, MasterTest.id == LaboratoryEnabledTest.master_test_id)
                .where(LaboratoryEnabledTest.id.in_(lab_test_ids))
            )
        ).all():
            test_names_map[lt_id] = mt_name

    rpt_by_jc: dict[uuid.UUID, tuple[uuid.UUID, str, str]] = {}
    for r_jc_id, r_id, r_num, r_status in (
        await db.execute(
            select(
                TestReport.job_card_id, TestReport.id, TestReport.report_number, TestReport.status
            )
            .where(TestReport.job_card_id.in_(jc_ids), TestReport.tenant_id == tenant_id)
            .order_by(TestReport.generated_at.desc().nullslast())
        )
    ).all():
        if r_jc_id not in rpt_by_jc:
            rpt_by_jc[r_jc_id] = (r_id, r_num, r_status)

    grouped: dict[uuid.UUID, dict[str, Any]] = {}
    for jc, jci, ds, tr in rows:
        entry = grouped.setdefault(
            jc.id,
            {
                "job_card": jc,
                "samples": set(),
                "tests": set(),
                "customer_name": cust_names.get(tr.inward_entry_id) if tr.inward_entry_id else None,
                "verified_count": 0,
                "approved_count": 0,
            },
        )
        if not entry["customer_name"] and tr.inward_entry_id:
            entry["customer_name"] = cust_names.get(tr.inward_entry_id)
        if jci.sample_id and jci.sample_id in sample_nums:
            entry["samples"].add(sample_nums[jci.sample_id])
        if tr.lab_test_id and tr.lab_test_id in test_names_map:
            entry["tests"].add(test_names_map[tr.lab_test_id])
        if ds.status == "QUALITY_VERIFIED":
            entry["verified_count"] += 1
        elif ds.status == "APPROVED":
            entry["approved_count"] += 1

    items: list[ReadyJobCardReportItem] = []
    for jc_id, data in grouped.items():
        if data["verified_count"] == 0:
            continue
        jc_obj = data["job_card"]
        rpt_info = rpt_by_jc.get(jc_id)
        if pending_only and rpt_info is not None:
            continue
        items.append(
            ReadyJobCardReportItem(
                job_card_id=jc_obj.id,
                job_card_number=jc_obj.job_card_number,
                scheduled_date=jc_obj.scheduled_date.isoformat() if jc_obj.scheduled_date else None,
                customer_name=data["customer_name"],
                sample_numbers=sorted(data["samples"]),
                test_names=sorted(data["tests"]),
                verified_datasheet_count=data["verified_count"],
                approved_pending_verify_count=data["approved_count"],
                has_existing_report=rpt_info is not None,
                existing_report_id=rpt_info[0] if rpt_info else None,
                existing_report_number=rpt_info[1] if rpt_info else None,
                existing_report_status=rpt_info[2] if rpt_info else None,
            )
        )

    return ReadyJobCardReportListResponse(items=items, total=len(items))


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

    from app.modules.billing.document_utils import get_readonly_report_billing_status

    current_version = report.versions[0] if report.versions else None
    b_status = await get_readonly_report_billing_status(
        db,
        tenant_id,
        job_card_id=report.job_card_id,
        customer_id=report.customer_id,
    )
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
        billing_status_summary=b_status,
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
        from sqlalchemy import select as sa_select

        rep_row = (
            await db.execute(
                sa_select(TestReport.ulr_number, TestReport.report_number).where(
                    TestReport.id == version.report_id
                )
            )
        ).first()
        ulr_no = rep_row[0] if rep_row else version.report.ulr_number
        rpt_no = rep_row[1] if rep_row else version.report.report_number

        return ReportGenerationResponse(
            version_id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            ulr_number=ulr_no,
            report_number=rpt_no,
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

    upgraded = await ReportGenerationService.ensure_styled_pdf_for_version(
        db=db,
        version=version,
        tenant_id=tenant_id,
        report=version.report,
    )
    if upgraded is not None:
        await db.commit()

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
