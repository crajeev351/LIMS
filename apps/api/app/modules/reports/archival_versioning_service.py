"""Service layer for L8.10 Report Archival, Retention & Controlled Versioning.

Implements:
- Dynamic archival & retention metadata from module8_archival_config.json
- Searchable ISO 17025 Report Register with auditor access to SUPERSEDED, WITHDRAWN, ARCHIVED reports
- Controlled report revisions (RPT-...-R1, -R2) preserving immutable prior PDFs and supersede links
- Side-by-side report version comparison (metadata, test results, PDF SHA-256)
- Retention schedule calculation synced with Sample.retention_expiry_date and legal holds
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.customers.models import Customer
from app.modules.inward.models import Sample
from app.modules.reports.archival_versioning_schemas import (
    ArchivalMetadataOptionsResponse,
    ArchiveReportRequest,
    ReportArchivalStatusResponse,
    ReportRegisterEntryResponse,
    ReportRegisterListResponse,
    ReportRevisionCreateRequest,
    ReportVersionCompareResponse,
    ReportVersionHistoryEntry,
    ReportVersionHistoryResponse,
    UpdateReportRetentionRequest,
    VersionComparisonFieldDiff,
)
from app.modules.reports.models import (
    AuthorizedSignatory,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.schemas import ReportGenerationResponse
from app.modules.reports.service import ReportGenerationService
from app.modules.reports.signatory_service import SignatoryService
from app.modules.scheduling.models import JobCard, JobCardItem

logger = logging.getLogger("app.reports.archival")
_SEED_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "data"
    / "seeds"
    / "module8_archival_config.json"
)


class ReportArchivalVersioningService:
    """Orchestrates controlled report revisions, archival, retention schedules, and register search."""

    @staticmethod
    def load_seed_config() -> dict[str, Any]:
        """Load L8.10 archival & versioning configuration from module8_archival_config.json."""
        if not _SEED_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Archival configuration seed file not found",
            )
        with open(_SEED_PATH, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data

    @classmethod
    def get_metadata_options(cls) -> ArchivalMetadataOptionsResponse:
        """Return configurable revision patterns, retention policies, and archive statuses."""
        seed = cls.load_seed_config()
        rev_cfg = seed.get("revision_numbering", {})
        return ArchivalMetadataOptionsResponse(
            revision_suffix_pattern=str(
                rev_cfg.get("revision_suffix_pattern", "-R{revision_index}")
            ),
            retention_policies=seed.get("retention_policies", []),
            archive_statuses=seed.get("archive_statuses", []),
            default_retention_policy_code=str(
                seed.get("default_retention_policy_code", "ISO_17025_DEFAULT")
            ),
            retain_superseded_versions_for_auditors=bool(
                seed.get("retain_superseded_versions_for_auditors", True)
            ),
        )

    @staticmethod
    def _serialize_version(v: TestReportVersion) -> ReportVersionHistoryEntry:
        return ReportVersionHistoryEntry(
            version_id=v.id,
            report_id=v.report_id,
            version_number=v.version_number,
            revision_number_label=v.revision_number_label,
            status=v.status,
            template_id=v.template_id,
            template_version=v.template_version,
            pdf_file_key=v.pdf_file_key,
            pdf_hash_sha256=v.pdf_hash_sha256,
            pdf_size_bytes=v.pdf_size_bytes,
            quality_invariants_validated=v.quality_invariants_validated,
            generated_by_user_id=v.generated_by_user_id,
            generated_at=v.generated_at,
            signed_by_user_id=v.signed_by_user_id,
            signed_at=v.signed_at,
            released_by_user_id=v.released_by_user_id,
            released_at=v.released_at,
            is_locked=v.is_locked,
            is_superseded=v.is_superseded,
            superseded_by_version_id=v.superseded_by_version_id,
            superseded_at=v.superseded_at,
            is_archived=v.is_archived,
            archived_at=v.archived_at,
            previous_version_id=v.previous_version_id,
            amendment_reason=v.amendment_reason,
        )

    @classmethod
    async def _compute_sample_retention_expiry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
    ) -> date | None:
        stmt = (
            select(func.max(Sample.retention_expiry_date))
            .join(JobCardItem, JobCardItem.sample_id == Sample.id)
            .where(
                JobCardItem.job_card_id == job_card_id,
                JobCardItem.tenant_id == tenant_id,
                Sample.tenant_id == tenant_id,
            )
        )
        return (await db.execute(stmt)).scalar_one_or_none()

    @classmethod
    async def search_report_register(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        search: str | None = None,
        status_filter: str | None = None,
        archive_status: str | None = None,
        include_archived: bool = True,
        from_date: date | None = None,
        to_date: date | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> ReportRegisterListResponse:
        """Search ISO 17025 report register across reports, customers, ULR, and archival status."""
        await set_tenant_context(db, tenant_id)

        stmt = select(TestReport).where(TestReport.tenant_id == tenant_id)
        if status_filter:
            stmt = stmt.where(TestReport.status == status_filter)
        if archive_status:
            stmt = stmt.where(TestReport.archive_status == archive_status)
        elif not include_archived:
            stmt = stmt.where(TestReport.archive_status == "ACTIVE")
        if from_date is not None:
            stmt = stmt.where(
                func.coalesce(TestReport.released_at, TestReport.generated_at) >= from_date
            )
        if to_date is not None:
            end_dt = datetime.combine(to_date, datetime.max.time(), tzinfo=UTC)
            stmt = stmt.where(
                func.coalesce(TestReport.released_at, TestReport.generated_at) <= end_dt
            )
        if search and search.strip():
            q = f"%{search.strip()}%"
            # Match report ULR, report number, job card number, or customer name
            jc_subq = select(JobCard.id).where(
                JobCard.tenant_id == tenant_id,
                JobCard.job_card_number.ilike(q),
            )
            cust_subq = select(Customer.id).where(
                Customer.tenant_id == tenant_id,
                Customer.name.ilike(q),
            )
            stmt = stmt.where(
                or_(
                    TestReport.ulr_number.ilike(q),
                    TestReport.report_number.ilike(q),
                    TestReport.job_card_id.in_(jc_subq),
                    TestReport.customer_id.in_(cust_subq),
                )
            )

        all_rows = list(
            (await db.execute(stmt.order_by(TestReport.updated_at.desc()))).scalars().all()
        )
        total = len(all_rows)
        start = (page - 1) * page_size
        paged_reports = all_rows[start : start + page_size]

        if not paged_reports:
            return ReportRegisterListResponse(
                items=[],
                total=total,
                page=page,
                page_size=page_size,
                total_pages=(total + page_size - 1) // page_size if total else 0,
            )

        report_ids = [r.id for r in paged_reports]
        all_versions = (
            (
                await db.execute(
                    select(TestReportVersion).where(
                        TestReportVersion.tenant_id == tenant_id,
                        TestReportVersion.report_id.in_(report_ids),
                    )
                )
            )
            .scalars()
            .all()
        )

        ver_count_map: dict[uuid.UUID, int] = {}
        ver_by_id: dict[uuid.UUID, TestReportVersion] = {}
        for v in all_versions:
            ver_count_map[v.report_id] = ver_count_map.get(v.report_id, 0) + 1
            ver_by_id[v.id] = v

        jc_ids = list({r.job_card_id for r in paged_reports})
        jc_map = {
            jc.id: jc.job_card_number
            for jc in (await db.execute(select(JobCard).where(JobCard.id.in_(jc_ids))))
            .scalars()
            .all()
        }

        cust_ids = [r.customer_id for r in paged_reports if r.customer_id is not None]
        cust_map: dict[uuid.UUID, str] = {}
        if cust_ids:
            cust_map = {
                c.id: c.name
                for c in (await db.execute(select(Customer).where(Customer.id.in_(cust_ids))))
                .scalars()
                .all()
            }

        sig_ids = list(
            {
                ver_by_id[r.current_version_id].signatory_id
                for r in paged_reports
                if r.current_version_id in ver_by_id
                and ver_by_id[r.current_version_id].signatory_id is not None
            }
        )
        sig_name_map: dict[uuid.UUID, str] = {}
        if sig_ids:
            sigs = (
                (
                    await db.execute(
                        select(AuthorizedSignatory).where(AuthorizedSignatory.id.in_(sig_ids))
                    )
                )
                .scalars()
                .all()
            )
            emp_ids = [s.employee_id for s in sigs if s.employee_id]
            emp_map = await SignatoryService._get_employee_info_map(db, tenant_id, emp_ids)
            for s in sigs:
                name = emp_map.get(s.employee_id, (None, None))[0]
                if name:
                    sig_name_map[s.id] = name

        entries: list[ReportRegisterEntryResponse] = []
        for r in paged_reports:
            cur_v = ver_by_id.get(r.current_version_id) if r.current_version_id else None
            entries.append(
                ReportRegisterEntryResponse(
                    report_id=r.id,
                    ulr_number=r.ulr_number,
                    report_number=r.report_number,
                    status=r.status,
                    archive_status=r.archive_status,
                    retention_policy_code=r.retention_policy_code,
                    retention_until_date=r.retention_until_date,
                    sample_retention_expiry_date=r.sample_retention_expiry_date,
                    current_version_id=r.current_version_id,
                    current_version_number=cur_v.version_number if cur_v else None,
                    current_revision_label=cur_v.revision_number_label if cur_v else None,
                    versions_count=ver_count_map.get(r.id, 0),
                    job_card_id=r.job_card_id,
                    job_card_number=jc_map.get(r.job_card_id),
                    customer_id=r.customer_id,
                    customer_name=cust_map.get(r.customer_id) if r.customer_id else None,
                    signatory_name=sig_name_map.get(cur_v.signatory_id)
                    if cur_v and cur_v.signatory_id
                    else None,
                    pdf_hash_sha256=cur_v.pdf_hash_sha256 if cur_v else None,
                    generated_at=r.generated_at,
                    released_at=r.released_at,
                    archived_at=r.archived_at,
                    withdrawn_at=r.withdrawn_at,
                )
            )

        return ReportRegisterListResponse(
            items=entries,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size if total else 0,
        )

    @classmethod
    async def get_version_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
    ) -> ReportVersionHistoryResponse:
        """Return complete immutable version lineage (including SUPERSEDED & ARCHIVED versions)."""
        await set_tenant_context(db, tenant_id)
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.id == report_id,
                    TestReport.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test report not found",
            )

        versions = list(
            (
                await db.execute(
                    select(TestReportVersion)
                    .where(
                        TestReportVersion.report_id == report.id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                    .order_by(TestReportVersion.version_number.desc())
                )
            )
            .scalars()
            .all()
        )
        return ReportVersionHistoryResponse(
            report_id=report.id,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=report.status,
            archive_status=report.archive_status,
            retention_policy_code=report.retention_policy_code,
            retention_until_date=report.retention_until_date,
            sample_retention_expiry_date=report.sample_retention_expiry_date,
            versions=[cls._serialize_version(v) for v in versions],
        )

    @classmethod
    async def create_controlled_revision(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: ReportRevisionCreateRequest,
    ) -> ReportGenerationResponse:
        """Create controlled revised report (-R1, -R2) preserving prior version and requiring fresh authorization."""
        await set_tenant_context(db, tenant_id)
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.id == report_id,
                    TestReport.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if report is None or report.current_version_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test report or active version not found",
            )

        if report.archive_status == "LEGAL_HOLD":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot revise a report placed under LEGAL_HOLD",
            )

        current_ver = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.id == report.current_version_id,
                    TestReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if current_ver is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Active report version not found",
            )

        if report.status not in {"RELEASED", "REJECTED", "WITHDRAWN"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Controlled revision only allowed from RELEASED, REJECTED, or WITHDRAWN reports "
                    f"(current: '{report.status}')"
                ),
            )

        gen_svc = ReportGenerationService(db)
        new_version = await gen_svc.generate_report(
            job_card_id=report.job_card_id,
            template_id=report.template_id,
            tenant_id=tenant_id,
            user_id=actor_user_id,
            previous_version_id=current_ver.id,
            amendment_reason=payload.revision_reason.strip(),
        )
        # Re-open archive_status to ACTIVE on new live revision if previously ARCHIVED
        if report.archive_status == "ARCHIVED":
            report.archive_status = "ACTIVE"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_versioning",
            entity_id=report.id,
            action="CREATE_CONTROLLED_REVISION",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={
                "previous_version_id": str(current_ver.id),
                "previous_version_number": current_ver.version_number,
                "previous_status": current_ver.status,
            },
            after_state={
                "new_version_id": str(new_version.id),
                "new_version_number": new_version.version_number,
                "revision_number_label": new_version.revision_number_label,
                "status": new_version.status,
            },
            change_reason=payload.revision_reason.strip(),
        )
        await db.flush()

        # L8.12: Notify Authorized Signatories when a controlled revision is opened
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_REVISED",
                title=f"Controlled Report Revision Created ({new_version.revision_number_label or report.report_number})",
                message=(
                    f"Revision v{new_version.version_number} opened for {report.ulr_number}: "
                    f"{payload.revision_reason.strip()}"
                ),
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                action_url="/lab/reports/release-queue",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on create_controlled_revision: %s", exc)

        return ReportGenerationResponse(
            version_id=new_version.id,
            report_id=report.id,
            version_number=new_version.version_number,
            ulr_number=report.ulr_number,
            report_number=new_version.revision_number_label or report.report_number,
            status=new_version.status,
            pdf_file_key=new_version.pdf_file_key,
            pdf_hash_sha256=new_version.pdf_hash_sha256,
            pdf_size_bytes=new_version.pdf_size_bytes,
            quality_invariants_validated=new_version.quality_invariants_validated,
            validation_errors=new_version.validation_errors,
            generated_at=new_version.generated_at,
        )

    @classmethod
    async def archive_report(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: ArchiveReportRequest,
    ) -> ReportArchivalStatusResponse:
        """Archive or place legal hold on a report, computing retention expiry from policy + samples."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()

        allowed_statuses = {item["code"] for item in seed.get("archive_statuses", [])}
        if payload.archive_status not in allowed_statuses:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid archive_status '{payload.archive_status}'. Allowed: {sorted(allowed_statuses)}",
            )

        policies = {item["code"]: item for item in seed.get("retention_policies", [])}
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.id == report_id,
                    TestReport.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test report not found",
            )

        policy_code = (
            payload.retention_policy_code
            or report.retention_policy_code
            or str(seed.get("default_retention_policy_code", "ISO_17025_DEFAULT"))
        )
        if policy_code not in policies:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid retention_policy_code '{policy_code}'. Allowed: {sorted(policies)}",
            )
        policy = policies[policy_code]

        if payload.archive_status == "ARCHIVED" and report.status not in {
            "RELEASED",
            "REJECTED",
            "WITHDRAWN",
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Only RELEASED, REJECTED, or WITHDRAWN reports can be formally archived "
                    f"(current: '{report.status}')"
                ),
            )

        now = datetime.now(UTC)
        base_date = (report.released_at or report.generated_at or now).date()
        computed_until = base_date + timedelta(days=int(policy.get("retention_days", 1825)))
        sample_expiry = await cls._compute_sample_retention_expiry(
            db, tenant_id, report.job_card_id
        )
        if policy.get("respect_sample_retention", True) and sample_expiry is not None:
            if sample_expiry > computed_until:
                computed_until = sample_expiry

        before_state = {
            "archive_status": report.archive_status,
            "retention_policy_code": report.retention_policy_code,
            "retention_until_date": report.retention_until_date.isoformat()
            if report.retention_until_date
            else None,
        }

        report.archive_status = payload.archive_status
        report.retention_policy_code = policy_code
        report.retention_until_date = computed_until
        report.sample_retention_expiry_date = sample_expiry
        report.archive_reason = (
            payload.archive_reason.strip() if payload.archive_reason else report.archive_reason
        )
        if payload.archive_status in {"ARCHIVED", "LEGAL_HOLD"}:
            report.archived_at = report.archived_at or now
            report.archived_by_user_id = actor_user_id

        # Mark non-draft report versions as archived for immutability ledger
        versions = (
            (
                await db.execute(
                    select(TestReportVersion).where(
                        TestReportVersion.report_id == report.id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for v in versions:
            if payload.archive_status in {"ARCHIVED", "LEGAL_HOLD"}:
                v.is_archived = True
                v.archived_at = v.archived_at or now
            else:
                v.is_archived = False

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_archival",
            entity_id=report.id,
            action=f"SET_ARCHIVE_{payload.archive_status}",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state={
                "archive_status": report.archive_status,
                "retention_policy_code": report.retention_policy_code,
                "retention_until_date": computed_until.isoformat(),
                "sample_retention_expiry_date": sample_expiry.isoformat()
                if sample_expiry
                else None,
            },
            change_reason=payload.archive_reason
            or f"Updated report archive status to {payload.archive_status}",
        )
        await db.flush()

        return ReportArchivalStatusResponse(
            report_id=report.id,
            ulr_number=report.ulr_number,
            archive_status=report.archive_status,
            retention_policy_code=report.retention_policy_code,
            retention_until_date=report.retention_until_date,
            sample_retention_expiry_date=report.sample_retention_expiry_date,
            archived_at=report.archived_at,
            archived_by_user_id=report.archived_by_user_id,
            archive_reason=report.archive_reason,
        )

    @classmethod
    async def update_retention(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: UpdateReportRetentionRequest,
    ) -> ReportArchivalStatusResponse:
        """Update retention policy or legal hold flag on an existing report."""
        await set_tenant_context(db, tenant_id)
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.id == report_id,
                    TestReport.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test report not found",
            )
        return await cls.archive_report(
            db=db,
            tenant_id=tenant_id,
            report_id=report_id,
            actor_user_id=actor_user_id,
            payload=ArchiveReportRequest(
                retention_policy_code=payload.retention_policy_code or report.retention_policy_code,
                archive_status=payload.archive_status or report.archive_status,
                archive_reason=payload.change_reason,
            ),
        )

    @classmethod
    async def compare_versions(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        version_a_id: uuid.UUID,
        version_b_id: uuid.UUID,
    ) -> ReportVersionCompareResponse:
        """Compare two report versions side-by-side (metadata, checksums, and test result snapshots)."""
        await set_tenant_context(db, tenant_id)
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.id == report_id,
                    TestReport.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test report not found",
            )

        ver_a = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.id == version_a_id,
                    TestReportVersion.report_id == report_id,
                    TestReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        ver_b = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.id == version_b_id,
                    TestReportVersion.report_id == report_id,
                    TestReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if ver_a is None or ver_b is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="One or both report versions not found",
            )

        metadata_fields: list[tuple[str, Any, Any]] = [
            ("revision_number_label", ver_a.revision_number_label, ver_b.revision_number_label),
            ("status", ver_a.status, ver_b.status),
            ("template_id", str(ver_a.template_id), str(ver_b.template_id)),
            ("template_version", ver_a.template_version, ver_b.template_version),
            (
                "signatory_id",
                str(ver_a.signatory_id) if ver_a.signatory_id else None,
                str(ver_b.signatory_id) if ver_b.signatory_id else None,
            ),
            ("pdf_hash_sha256", ver_a.pdf_hash_sha256, ver_b.pdf_hash_sha256),
            ("is_superseded", ver_a.is_superseded, ver_b.is_superseded),
            ("amendment_reason", ver_a.amendment_reason, ver_b.amendment_reason),
        ]
        metadata_diffs = [
            VersionComparisonFieldDiff(
                field=name,
                version_a_value=va,
                version_b_value=vb,
                changed=(va != vb),
            )
            for name, va, vb in metadata_fields
        ]

        snap_a = dict(ver_a.data_snapshot_json or {})
        snap_b = dict(ver_b.data_snapshot_json or {})
        res_a = snap_a.get("test_results") or []
        res_b = snap_b.get("test_results") or []
        test_diffs: list[VersionComparisonFieldDiff] = [
            VersionComparisonFieldDiff(
                field="test_results_count",
                version_a_value=len(res_a),
                version_b_value=len(res_b),
                changed=(len(res_a) != len(res_b)),
            ),
            VersionComparisonFieldDiff(
                field="quality_invariants_valid",
                version_a_value=ver_a.quality_invariants_validated,
                version_b_value=ver_b.quality_invariants_validated,
                changed=(ver_a.quality_invariants_validated != ver_b.quality_invariants_validated),
            ),
            VersionComparisonFieldDiff(
                field="customer_name",
                version_a_value=(snap_a.get("customer") or {}).get("name"),
                version_b_value=(snap_b.get("customer") or {}).get("name"),
                changed=(
                    (snap_a.get("customer") or {}).get("name")
                    != (snap_b.get("customer") or {}).get("name")
                ),
            ),
        ]

        return ReportVersionCompareResponse(
            report_id=report.id,
            ulr_number=report.ulr_number,
            version_a=cls._serialize_version(ver_a),
            version_b=cls._serialize_version(ver_b),
            metadata_diffs=metadata_diffs,
            test_result_diffs=test_diffs,
            html_changed=(ver_a.html_content != ver_b.html_content),
            snapshot_changed=(snap_a != snap_b),
        )
