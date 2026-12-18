"""Service layer for L8.11 Customer Portal Report Access, Delivery & Public Verification.

Responsibilities:
- Dynamic loading of delivery channels, statuses, and portal rules from
  module8_portal_delivery_config.json.
- Customer-scoped report listing, filtering, HTML/PDF viewing, short-lived signed
  S3 download URLs (with deterministic PDF stream fallback), and receipt acknowledgement.
- Lab report dispatch over EMAIL, CUSTOMER_PORTAL, and WHATSAPP with EmailLog &
  ReportDeliveryLog audit logging, plus automatic notification upon final report release.
- Zero-PII public certificate verification via ULR number respecting laboratory
  qr_code_verification_enabled operational settings.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.db.rls import (
    reset_super_admin_context,
    set_super_admin_context,
    set_tenant_context,
)
from app.infrastructure.storage import StorageError, get_storage_service
from app.modules.common.enums import EmailLogStatus
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerActivityLog,
    CustomerPortalAccount,
)
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportDeliveryLog,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.portal_report_schemas import (
    CustomerAcknowledgeRequest,
    CustomerAcknowledgeResponse,
    CustomerReportDetailResponse,
    CustomerReportDownloadResponse,
    CustomerReportListItem,
    CustomerReportListResponse,
    CustomerReportSignatorySummary,
    PortalDeliveryMetadataOptionsResponse,
    PortalDeliveryOptionItem,
    PublicCertificateVerifyResponse,
    ReportDeliveryHistoryResponse,
    ReportDeliveryLogResponse,
    SendReportRequest,
    SendReportResponse,
)
from app.modules.reports.service import ReportGenerationService
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

if TYPE_CHECKING:
    from app.modules.customers.portal_service import CustomerAuthenticatedContext

logger = logging.getLogger("app.reports.portal")

PORTAL_DELIVERY_SEED_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "seeds" / "module8_portal_delivery_config.json"
)


@lru_cache(maxsize=1)
def _load_portal_delivery_config() -> dict[str, Any]:
    with PORTAL_DELIVERY_SEED_PATH.open("r", encoding="utf-8") as fh:
        return dict(json.load(fh))


def _extract_sample_and_tests(version: TestReportVersion | None) -> tuple[str | None, list[str]]:
    """Extracts sample code and deduplicated test names from immutable snapshot JSON."""
    if version is None or not isinstance(version.data_snapshot_json, dict):
        return None, []

    snapshot = version.data_snapshot_json
    sample_code: str | None = None

    sample_obj = snapshot.get("sample")
    if isinstance(sample_obj, dict) and sample_obj.get("sample_code"):
        sample_code = str(sample_obj["sample_code"])
    elif isinstance(snapshot.get("samples"), list) and snapshot["samples"]:
        first_sample = snapshot["samples"][0]
        if isinstance(first_sample, dict) and first_sample.get("sample_code"):
            sample_code = str(first_sample["sample_code"])
    if not sample_code:
        invariants = snapshot.get("quality_invariants") or {}
        if isinstance(invariants, dict) and invariants.get("SAMPLE_ID"):
            sample_code = str(invariants["SAMPLE_ID"])

    test_names: list[str] = []
    seen: set[str] = set()
    for key in ("datasheets", "tests", "test_results"):
        entries = snapshot.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("test_name") or entry.get("name")
            if isinstance(name, str) and name.strip() and name.strip() not in seen:
                seen.add(name.strip())
                test_names.append(name.strip())

    return sample_code, test_names


def _serialize_delivery_log(log: ReportDeliveryLog) -> ReportDeliveryLogResponse:
    return ReportDeliveryLogResponse(
        id=log.id,
        report_id=log.report_id,
        report_version_id=log.report_version_id,
        customer_id=log.customer_id,
        delivery_channel=log.delivery_channel,
        delivery_status=log.delivery_status,
        recipient_address=log.recipient_address,
        email_log_id=log.email_log_id,
        sent_by_user_id=log.sent_by_user_id,
        acknowledged_by_portal_account_id=log.acknowledged_by_portal_account_id,
        client_ip=log.client_ip,
        remarks=log.remarks,
        error_message=log.error_message,
        sent_at=log.sent_at,
        acknowledged_at=log.acknowledged_at,
        created_at=log.created_at,
        metadata_json=log.metadata_json,
    )


class ReportPortalDeliveryService:
    """Customer portal report retrieval, signed delivery, and public ULR verification."""

    @classmethod
    def get_metadata_options(cls) -> PortalDeliveryMetadataOptionsResponse:
        cfg = _load_portal_delivery_config()
        return PortalDeliveryMetadataOptionsResponse(
            delivery_channels=[
                PortalDeliveryOptionItem(**item) for item in cfg.get("delivery_channels", [])
            ],
            delivery_statuses=[
                PortalDeliveryOptionItem(**item) for item in cfg.get("delivery_statuses", [])
            ],
            presigned_url_ttl_seconds=int(cfg.get("presigned_url_ttl_seconds", 900)),
            portal_visible_statuses=list(cfg.get("portal_visible_statuses", [])),
            portal_downloadable_statuses=list(cfg.get("portal_downloadable_statuses", [])),
            email_notification_enabled_on_release=bool(
                cfg.get("email_notification_enabled_on_release", True)
            ),
        )

    @classmethod
    async def _load_version_signatories(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        version_id: uuid.UUID,
    ) -> list[CustomerReportSignatorySummary]:
        rows = (
            await db.execute(
                select(ReportSignature, AuthorizedSignatory, EmployeeProfile, User)
                .join(AuthorizedSignatory, ReportSignature.signatory_id == AuthorizedSignatory.id)
                .outerjoin(
                    UserTenantMembership,
                    (UserTenantMembership.user_id == AuthorizedSignatory.employee_id)
                    & (UserTenantMembership.tenant_id == tenant_id),
                )
                .outerjoin(
                    EmployeeProfile,
                    EmployeeProfile.membership_id == UserTenantMembership.id,
                )
                .outerjoin(User, User.id == AuthorizedSignatory.employee_id)
                .where(
                    ReportSignature.tenant_id == tenant_id,
                    ReportSignature.report_version_id == version_id,
                )
                .order_by(ReportSignature.signed_at.asc())
            )
        ).all()
        summaries: list[CustomerReportSignatorySummary] = []
        for sig, auth_sig, emp, usr in rows:
            display_name = (
                emp.full_name
                if emp is not None and emp.full_name
                else (usr.email if usr is not None else auth_sig.designation)
            )
            summaries.append(
                CustomerReportSignatorySummary(
                    full_name=display_name,
                    designation=auth_sig.designation,
                    signed_at=sig.signed_at,
                )
            )
        return summaries

    @classmethod
    async def _get_customer_visible_report(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        report_id: uuid.UUID,
    ) -> tuple[TestReport, TestReportVersion]:
        await set_tenant_context(db, ctx.tenant_id)
        cfg = _load_portal_delivery_config()
        visible_statuses = set(cfg.get("portal_visible_statuses", ["RELEASED", "WITHDRAWN"]))

        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.tenant_id == ctx.tenant_id,
                    TestReport.id == report_id,
                    TestReport.customer_id == ctx.customer_id,
                    TestReport.status.in_(visible_statuses),
                )
            )
        ).scalar_one_or_none()
        if report is None or report.current_version_id is None:
            raise NotFoundError(f"Report {report_id} is not available in the customer portal")

        version = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.tenant_id == ctx.tenant_id,
                    TestReportVersion.id == report.current_version_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise NotFoundError(f"Report version for {report_id} not found")
        return report, version

    @classmethod
    async def list_customer_reports(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        search: str | None = None,
        status_filter: str | None = None,
        test_name: str | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> CustomerReportListResponse:
        await set_tenant_context(db, ctx.tenant_id)
        cfg = _load_portal_delivery_config()
        visible_statuses = list(cfg.get("portal_visible_statuses", ["RELEASED", "WITHDRAWN"]))
        downloadable_statuses = set(cfg.get("portal_downloadable_statuses", ["RELEASED"]))

        if status_filter and status_filter not in visible_statuses:
            return CustomerReportListResponse(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
                visible_statuses=visible_statuses,
            )

        target_statuses = [status_filter] if status_filter else visible_statuses
        reports = list(
            (
                await db.execute(
                    select(TestReport)
                    .where(
                        TestReport.tenant_id == ctx.tenant_id,
                        TestReport.customer_id == ctx.customer_id,
                        TestReport.status.in_(target_statuses),
                    )
                    .order_by(
                        TestReport.released_at.desc().nulls_last(), TestReport.created_at.desc()
                    )
                )
            )
            .scalars()
            .all()
        )
        if not reports:
            return CustomerReportListResponse(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
                visible_statuses=visible_statuses,
            )

        version_ids = [r.current_version_id for r in reports if r.current_version_id is not None]
        version_map: dict[uuid.UUID, TestReportVersion] = {}
        if version_ids:
            v_rows = (
                (
                    await db.execute(
                        select(TestReportVersion).where(
                            TestReportVersion.tenant_id == ctx.tenant_id,
                            TestReportVersion.id.in_(version_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            version_map = {v.id: v for v in v_rows}

        report_ids = [r.id for r in reports]
        delivery_rows = (
            (
                await db.execute(
                    select(ReportDeliveryLog)
                    .where(
                        ReportDeliveryLog.tenant_id == ctx.tenant_id,
                        ReportDeliveryLog.report_id.in_(report_ids),
                    )
                    .order_by(ReportDeliveryLog.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

        ack_by_report: dict[uuid.UUID, ReportDeliveryLog] = {}
        latest_by_report: dict[uuid.UUID, ReportDeliveryLog] = {}
        for d in delivery_rows:
            if d.report_id not in latest_by_report:
                latest_by_report[d.report_id] = d
            if d.delivery_status == "ACKNOWLEDGED" and d.report_id not in ack_by_report:
                ack_by_report[d.report_id] = d

        search_lower = search.strip().lower() if search and search.strip() else None
        test_lower = test_name.strip().lower() if test_name and test_name.strip() else None

        filtered_items: list[CustomerReportListItem] = []
        for report in reports:
            version = (
                version_map.get(report.current_version_id)
                if report.current_version_id is not None
                else None
            )
            sample_code, tests = _extract_sample_and_tests(version)

            ref_date = (report.released_at or report.created_at).date()
            if from_date and ref_date < from_date:
                continue
            if to_date and ref_date > to_date:
                continue
            if test_lower and not any(test_lower in t.lower() for t in tests):
                continue
            if search_lower:
                haystack = " ".join(
                    filter(
                        None,
                        [
                            report.report_number,
                            report.ulr_number,
                            sample_code,
                            *tests,
                        ],
                    )
                ).lower()
                if search_lower not in haystack:
                    continue

            ack_log = ack_by_report.get(report.id)
            latest_log = latest_by_report.get(report.id)
            filtered_items.append(
                CustomerReportListItem(
                    report_id=report.id,
                    report_number=report.report_number,
                    ulr_number=report.ulr_number,
                    status=report.status,
                    current_version_id=report.current_version_id,
                    version_number=version.version_number if version else None,
                    revision_number_label=version.revision_number_label if version else None,
                    sample_code=sample_code,
                    test_names=tests,
                    released_at=report.released_at,
                    withdrawn_at=report.withdrawn_at,
                    withdrawal_reason=report.withdrawal_reason,
                    pdf_hash_sha256=version.pdf_hash_sha256 if version else None,
                    pdf_size_bytes=version.pdf_size_bytes if version else None,
                    is_acknowledged=ack_log is not None,
                    acknowledged_at=ack_log.acknowledged_at if ack_log else None,
                    latest_delivery_status=latest_log.delivery_status if latest_log else None,
                    can_download=report.status in downloadable_statuses,
                )
            )

        total = len(filtered_items)
        start = (page - 1) * page_size
        end = start + page_size
        return CustomerReportListResponse(
            items=filtered_items[start:end],
            total=total,
            page=page,
            page_size=page_size,
            visible_statuses=visible_statuses,
        )

    @classmethod
    async def _load_laboratory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> Laboratory | None:
        return (
            await db.execute(
                select(Laboratory)
                .join(Tenant, Tenant.laboratory_id == Laboratory.id)
                .where(Tenant.id == tenant_id)
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_customer_report_detail(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        report_id: uuid.UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerReportDetailResponse:
        report, version = await cls._get_customer_visible_report(db, ctx, report_id)
        cfg = _load_portal_delivery_config()
        downloadable_statuses = set(cfg.get("portal_downloadable_statuses", ["RELEASED"]))

        lab = await cls._load_laboratory(db, ctx.tenant_id)
        op_settings = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == ctx.tenant_id
                )
            )
        ).scalar_one_or_none()

        signatories = await cls._load_version_signatories(db, ctx.tenant_id, version.id)
        ack_log = (
            await db.execute(
                select(ReportDeliveryLog)
                .where(
                    ReportDeliveryLog.tenant_id == ctx.tenant_id,
                    ReportDeliveryLog.report_id == report.id,
                    ReportDeliveryLog.delivery_status == "ACKNOWLEDGED",
                )
                .order_by(ReportDeliveryLog.acknowledged_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        sample_code, tests = _extract_sample_and_tests(version)

        db.add(
            CustomerActivityLog(
                tenant_id=ctx.tenant_id,
                customer_id=ctx.customer_id,
                actor_id=None,
                action="REPORT_VIEWED",
                details={
                    "report_id": str(report.id),
                    "report_number": report.report_number,
                    "ulr_number": report.ulr_number,
                    "version_number": version.version_number,
                    "portal_account_id": str(ctx.account.id),
                },
                ip_address=ip_address,
            )
        )
        await db.flush()

        settings = get_settings()
        verify_url = (
            f"{settings.lab_portal_url.rstrip('/')}/customer/verify?ulr={report.ulr_number}"
        )

        return CustomerReportDetailResponse(
            report_id=report.id,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            status=report.status,
            version_id=version.id,
            version_number=version.version_number,
            revision_number_label=version.revision_number_label,
            laboratory_name=lab.name if lab else "Accredited Testing Laboratory",
            nabl_accreditation_number=op_settings.nabl_accreditation_number
            if op_settings
            else None,
            sample_code=sample_code,
            test_names=tests,
            html_content=version.html_content,
            released_at=report.released_at,
            withdrawn_at=report.withdrawn_at,
            withdrawal_reason=report.withdrawal_reason,
            pdf_hash_sha256=version.pdf_hash_sha256,
            pdf_size_bytes=version.pdf_size_bytes,
            signatories=signatories,
            is_acknowledged=ack_log is not None,
            acknowledged_at=ack_log.acknowledged_at if ack_log else None,
            acknowledgement_remarks=ack_log.remarks if ack_log else None,
            can_download=report.status in downloadable_statuses,
            verify_url=verify_url,
        )

    @classmethod
    async def get_customer_report_download(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        report_id: uuid.UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerReportDownloadResponse:
        report, version = await cls._get_customer_visible_report(db, ctx, report_id)
        cfg = _load_portal_delivery_config()
        downloadable_statuses = set(cfg.get("portal_downloadable_statuses", ["RELEASED"]))
        if report.status not in downloadable_statuses:
            raise ValidationError(
                f"Report with status '{report.status}' cannot be downloaded as an active certificate."
            )

        await ReportGenerationService.ensure_styled_pdf_for_version(
            db=db,
            version=version,
            tenant_id=ctx.tenant_id,
            report=report,
        )
        ttl_seconds = int(cfg.get("presigned_url_ttl_seconds", 900))
        download_url: str | None = None
        storage_mode = "API_STREAM_FALLBACK"
        if version.pdf_file_key:
            try:
                storage = get_storage_service()
                download_url = storage.generate_presigned_download_url(
                    tenant_id=str(ctx.tenant_id),
                    object_key=version.pdf_file_key,
                    expires_in=ttl_seconds,
                )
                storage_mode = "PRESIGNED_S3"
            except (StorageError, Exception) as exc:
                logger.warning(
                    "Presigned S3 URL unavailable for report %s (%s); using API PDF stream fallback.",
                    report.id,
                    exc,
                )

        now = datetime.now(UTC)
        filename = f"{report.report_number}_v{version.version_number}.pdf".replace(" ", "_")

        db.add(
            ReportDeliveryLog(
                tenant_id=ctx.tenant_id,
                report_id=report.id,
                report_version_id=version.id,
                customer_id=ctx.customer_id,
                delivery_channel="PDF_DOWNLOAD",
                delivery_status="SENT",
                recipient_address=ctx.account.email,
                acknowledged_by_portal_account_id=ctx.account.id,
                client_ip=ip_address,
                user_agent=user_agent,
                remarks="Customer requested PDF download",
                sent_at=now,
                metadata_json={
                    "filename": filename,
                    "storage_mode": storage_mode,
                    "url_ttl_seconds": ttl_seconds,
                    "sha256": version.pdf_hash_sha256,
                },
            )
        )
        db.add(
            CustomerActivityLog(
                tenant_id=ctx.tenant_id,
                customer_id=ctx.customer_id,
                actor_id=None,
                action="REPORT_DOWNLOADED",
                details={
                    "report_id": str(report.id),
                    "ulr_number": report.ulr_number,
                    "storage_mode": storage_mode,
                    "portal_account_id": str(ctx.account.id),
                },
                ip_address=ip_address,
            )
        )
        await db.flush()

        return CustomerReportDownloadResponse(
            report_id=report.id,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            version_id=version.id,
            version_number=version.version_number,
            filename=filename,
            download_url=download_url,
            inline_pdf_path=f"/api/v1/customer-portal/reports/{report.id}/pdf",
            storage_mode=storage_mode,
            expires_in_seconds=ttl_seconds,
            sha256=version.pdf_hash_sha256,
            size_bytes=version.pdf_size_bytes,
        )

    @classmethod
    async def stream_customer_report_pdf(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        report_id: uuid.UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[bytes, str, str | None]:
        report, version = await cls._get_customer_visible_report(db, ctx, report_id)
        cfg = _load_portal_delivery_config()
        downloadable_statuses = set(cfg.get("portal_downloadable_statuses", ["RELEASED"]))
        if report.status not in downloadable_statuses:
            raise ValidationError(
                f"Report with status '{report.status}' cannot be streamed for download."
            )

        pdf_bytes: bytes | None = await ReportGenerationService.ensure_styled_pdf_for_version(
            db=db,
            version=version,
            tenant_id=ctx.tenant_id,
            report=report,
        )
        if pdf_bytes is None and version.pdf_file_key:
            try:
                storage = get_storage_service()
                pdf_bytes, _ = storage.download_file(
                    tenant_id=str(ctx.tenant_id),
                    object_key=version.pdf_file_key,
                )
            except (StorageError, Exception) as exc:
                logger.info(
                    "Falling back to deterministic HTML->PDF render for report %s (%s).",
                    report.id,
                    exc,
                )

        if pdf_bytes is None:
            generator = ReportGenerationService(db)
            pdf_bytes, _, _ = await generator._generate_pdf(version.html_content)

        now = datetime.now(UTC)
        filename = f"{report.report_number}_v{version.version_number}.pdf".replace(" ", "_")

        db.add(
            ReportDeliveryLog(
                tenant_id=ctx.tenant_id,
                report_id=report.id,
                report_version_id=version.id,
                customer_id=ctx.customer_id,
                delivery_channel="PDF_DOWNLOAD",
                delivery_status="SENT",
                recipient_address=ctx.account.email,
                acknowledged_by_portal_account_id=ctx.account.id,
                client_ip=ip_address,
                user_agent=user_agent,
                remarks="Authenticated PDF stream download",
                sent_at=now,
                metadata_json={"filename": filename, "sha256": version.pdf_hash_sha256},
            )
        )
        db.add(
            CustomerActivityLog(
                tenant_id=ctx.tenant_id,
                customer_id=ctx.customer_id,
                actor_id=None,
                action="REPORT_PDF_STREAMED",
                details={
                    "report_id": str(report.id),
                    "ulr_number": report.ulr_number,
                    "portal_account_id": str(ctx.account.id),
                },
                ip_address=ip_address,
            )
        )
        await db.flush()
        return pdf_bytes, filename, version.pdf_hash_sha256

    @classmethod
    async def acknowledge_customer_report(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
        report_id: uuid.UUID,
        payload: CustomerAcknowledgeRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerAcknowledgeResponse:
        report, version = await cls._get_customer_visible_report(db, ctx, report_id)
        cfg = _load_portal_delivery_config()
        downloadable_statuses = set(cfg.get("portal_downloadable_statuses", ["RELEASED"]))
        if report.status not in downloadable_statuses:
            raise ValidationError("Only actively released reports can be acknowledged.")

        now = datetime.now(UTC)
        delivery_log = ReportDeliveryLog(
            tenant_id=ctx.tenant_id,
            report_id=report.id,
            report_version_id=version.id,
            customer_id=ctx.customer_id,
            delivery_channel="CUSTOMER_PORTAL",
            delivery_status="ACKNOWLEDGED",
            recipient_address=ctx.account.email,
            acknowledged_by_portal_account_id=ctx.account.id,
            client_ip=ip_address,
            user_agent=user_agent,
            remarks=payload.remarks or "Receipt acknowledged via Customer Portal",
            sent_at=now,
            acknowledged_at=now,
            metadata_json={"portal_account_email": ctx.account.email},
        )
        db.add(delivery_log)
        db.add(
            CustomerActivityLog(
                tenant_id=ctx.tenant_id,
                customer_id=ctx.customer_id,
                actor_id=None,
                action="REPORT_ACKNOWLEDGED",
                details={
                    "report_id": str(report.id),
                    "ulr_number": report.ulr_number,
                    "remarks": payload.remarks,
                    "portal_account_id": str(ctx.account.id),
                },
                ip_address=ip_address,
            )
        )
        await db.flush()

        return CustomerAcknowledgeResponse(
            report_id=report.id,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            delivery_log_id=delivery_log.id,
            delivery_status=delivery_log.delivery_status,
            acknowledged_at=now,
            remarks=delivery_log.remarks,
        )

    @classmethod
    async def verify_certificate_by_ulr(
        cls,
        db: AsyncSession,
        ulr_number: str,
        version_number: int | None = None,
    ) -> PublicCertificateVerifyResponse:
        """Unauthenticated public authenticity check using ULR (returns zero customer PII)."""
        normalized_ulr = ulr_number.strip()
        await set_super_admin_context(db, True)
        try:
            report = (
                await db.execute(select(TestReport).where(TestReport.ulr_number == normalized_ulr))
            ).scalar_one_or_none()
            if report is None:
                return PublicCertificateVerifyResponse(
                    verification_enabled=True,
                    is_authentic=False,
                    status="NOT_FOUND",
                    message="No official test report was found matching this ULR number.",
                    ulr_number=normalized_ulr,
                )

            op_settings = (
                await db.execute(
                    select(LaboratoryOperationalSettings).where(
                        LaboratoryOperationalSettings.tenant_id == report.tenant_id
                    )
                )
            ).scalar_one_or_none()
            lab = await cls._load_laboratory(db, report.tenant_id)

            if op_settings is not None and not op_settings.qr_code_verification_enabled:
                return PublicCertificateVerifyResponse(
                    verification_enabled=False,
                    is_authentic=False,
                    status="VERIFICATION_DISABLED",
                    message="Online certificate verification is disabled by the issuing laboratory.",
                    ulr_number=report.ulr_number,
                    laboratory_name=lab.name if lab else None,
                )

            versions = list(
                (
                    await db.execute(
                        select(TestReportVersion)
                        .where(
                            TestReportVersion.tenant_id == report.tenant_id,
                            TestReportVersion.report_id == report.id,
                        )
                        .order_by(TestReportVersion.version_number.desc())
                    )
                )
                .scalars()
                .all()
            )
            latest_released = next(
                (v for v in versions if v.status == "RELEASED" and not v.is_superseded),
                None,
            )

            target_version: TestReportVersion | None = None
            if version_number is not None:
                target_version = next(
                    (v for v in versions if v.version_number == version_number), None
                )
                if target_version is None:
                    return PublicCertificateVerifyResponse(
                        verification_enabled=True,
                        is_authentic=False,
                        status="NOT_FOUND",
                        message=f"Requested version v{version_number} for ULR {report.ulr_number} does not exist.",
                        ulr_number=report.ulr_number,
                        report_number=report.report_number,
                        laboratory_name=lab.name if lab else None,
                    )
            else:
                target_version = latest_released or (versions[0] if versions else None)

            signatories: list[CustomerReportSignatorySummary] = []
            if target_version is not None:
                signatories = await cls._load_version_signatories(
                    db, report.tenant_id, target_version.id
                )

            lab_name = lab.name if lab else "Accredited Testing Laboratory"
            nabl_no = op_settings.nabl_accreditation_number if op_settings else None

            if report.status == "WITHDRAWN":
                return PublicCertificateVerifyResponse(
                    verification_enabled=True,
                    is_authentic=False,
                    status="WITHDRAWN",
                    message="This test report has been formally withdrawn/recalled by the laboratory.",
                    ulr_number=report.ulr_number,
                    report_number=report.report_number,
                    laboratory_name=lab_name,
                    nabl_accreditation_number=nabl_no,
                    issued_at=report.released_at,
                    withdrawn_at=report.withdrawn_at,
                    withdrawal_reason=report.withdrawal_reason,
                    version_number=target_version.version_number if target_version else None,
                    revision_number_label=target_version.revision_number_label
                    if target_version
                    else None,
                    pdf_hash_sha256=target_version.pdf_hash_sha256 if target_version else None,
                    signatories=signatories,
                )

            if target_version is not None and (
                target_version.is_superseded or target_version.status == "SUPERSEDED"
            ):
                return PublicCertificateVerifyResponse(
                    verification_enabled=True,
                    is_authentic=False,
                    status="SUPERSEDED",
                    message=(
                        "This certificate version has been superseded by a newer revised edition."
                    ),
                    ulr_number=report.ulr_number,
                    report_number=report.report_number,
                    laboratory_name=lab_name,
                    nabl_accreditation_number=nabl_no,
                    issued_at=target_version.released_at or report.released_at,
                    version_number=target_version.version_number,
                    revision_number_label=target_version.revision_number_label,
                    is_superseded=True,
                    superseded_by_version_number=latest_released.version_number
                    if latest_released
                    else None,
                    pdf_hash_sha256=target_version.pdf_hash_sha256,
                    signatories=signatories,
                )

            if (
                report.status == "RELEASED"
                and target_version is not None
                and target_version.status == "RELEASED"
            ):
                return PublicCertificateVerifyResponse(
                    verification_enabled=True,
                    is_authentic=True,
                    status="RELEASED",
                    message="Verified authentic ISO/IEC 17025 test report issued by the laboratory.",
                    ulr_number=report.ulr_number,
                    report_number=report.report_number,
                    laboratory_name=lab_name,
                    nabl_accreditation_number=nabl_no,
                    issued_at=target_version.released_at or report.released_at,
                    version_number=target_version.version_number,
                    revision_number_label=target_version.revision_number_label,
                    is_superseded=False,
                    pdf_hash_sha256=target_version.pdf_hash_sha256,
                    signatories=signatories,
                )

            return PublicCertificateVerifyResponse(
                verification_enabled=True,
                is_authentic=False,
                status="UNRELEASED",
                message="This report has not completed final laboratory authorization and release.",
                ulr_number=report.ulr_number,
                report_number=report.report_number,
                laboratory_name=lab_name,
                nabl_accreditation_number=nabl_no,
                version_number=target_version.version_number if target_version else None,
                revision_number_label=target_version.revision_number_label
                if target_version
                else None,
            )
        finally:
            await reset_super_admin_context(db)

    @classmethod
    async def _resolve_customer_contact(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID | None,
    ) -> tuple[str, str | None, str | None]:
        """Returns (customer_name, email, phone) safely decrypting customer fields."""
        if customer_id is None:
            return "Valued Customer", None, None

        customer = (
            await db.execute(
                select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
            )
        ).scalar_one_or_none()
        if customer is None:
            return "Valued Customer", None, None

        email: str | None = CustomerCrypto.decrypt_field(customer.encrypted_email)
        phone: str | None = CustomerCrypto.decrypt_field(customer.encrypted_mobile)

        if not email:
            portal_account = (
                await db.execute(
                    select(CustomerPortalAccount)
                    .where(
                        CustomerPortalAccount.tenant_id == tenant_id,
                        CustomerPortalAccount.customer_id == customer.id,
                    )
                    .order_by(CustomerPortalAccount.created_at.asc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if portal_account is not None:
                email = portal_account.email

        return customer.name, email, phone

    @classmethod
    async def send_report_to_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID | None,
        payload: SendReportRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> SendReportResponse:
        await set_tenant_context(db, tenant_id)
        cfg = _load_portal_delivery_config()
        valid_channels = {item["code"] for item in cfg.get("delivery_channels", [])}
        for ch in payload.channels:
            if ch not in valid_channels:
                raise ValidationError(f"Unsupported delivery channel '{ch}'.")

        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.tenant_id == tenant_id, TestReport.id == report_id
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")
        if report.status != "RELEASED" or report.current_version_id is None:
            raise ValidationError("Only officially RELEASED reports can be delivered to customers.")

        version = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.tenant_id == tenant_id,
                    TestReportVersion.id == report.current_version_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise NotFoundError(f"Current report version not found for report {report_id}")

        lab = await cls._load_laboratory(db, tenant_id)
        lab_name = lab.name if lab else "Imperium Accredited Lab"
        customer_name, resolved_email, resolved_phone = await cls._resolve_customer_contact(
            db, tenant_id, report.customer_id
        )
        sample_code, _ = _extract_sample_and_tests(version)
        from app.modules.notifications.email_service import get_email_service

        now = datetime.now(UTC)
        settings = get_settings()
        email_service = get_email_service()
        portal_url = f"{settings.lab_portal_url.rstrip('/')}/customer/reports?reportId={report.id}"
        verify_url = (
            f"{settings.lab_portal_url.rstrip('/')}/customer/verify?ulr={report.ulr_number}"
        )

        created_logs: list[ReportDeliveryLog] = []
        for channel in payload.channels:
            if channel == "EMAIL":
                target_email = payload.recipient_email or resolved_email
                if not target_email:
                    log = ReportDeliveryLog(
                        tenant_id=tenant_id,
                        report_id=report.id,
                        report_version_id=version.id,
                        customer_id=report.customer_id,
                        delivery_channel="EMAIL",
                        delivery_status="DELIVERY_FAILED",
                        sent_by_user_id=actor_user_id,
                        client_ip=ip_address,
                        user_agent=user_agent,
                        remarks=payload.remarks,
                        error_message="No customer email address available for delivery.",
                    )
                    db.add(log)
                    created_logs.append(log)
                    continue

                subject, html_body, text_body = email_service.render_report_ready_email(
                    customer_name=customer_name,
                    laboratory_name=lab_name,
                    report_number=report.report_number,
                    ulr_number=report.ulr_number,
                    version_number=version.version_number,
                    released_at=(report.released_at or now).isoformat(),
                    pdf_hash_sha256=version.pdf_hash_sha256 or "N/A",
                    portal_url=portal_url,
                    verify_url=verify_url,
                    sample_code=sample_code,
                )
                email_log = EmailLog(
                    recipient_email=target_email,
                    template_name="report_ready",
                    subject=subject,
                    laboratory_id=lab.id if lab else None,
                    tenant_id=tenant_id,
                    status=EmailLogStatus.QUEUED.value,
                    retry_count=0,
                )
                db.add(email_log)
                await db.flush()

                delivery_status = "SENT"
                error_msg: str | None = None
                sent_at: datetime | None = now
                try:
                    provider_id = email_service.send_smtp_email(
                        recipient_email=target_email,
                        subject=subject,
                        html_content=html_body,
                        text_content=text_body,
                    )
                    email_log.status = EmailLogStatus.SENT.value
                    email_log.sent_at = now
                    email_log.provider_message_id = provider_id
                except Exception as exc:
                    error_msg = str(exc)[:300]
                    email_log.status = EmailLogStatus.FAILED.value
                    email_log.error_message = error_msg
                    delivery_status = "DELIVERY_FAILED"
                    sent_at = None

                log = ReportDeliveryLog(
                    tenant_id=tenant_id,
                    report_id=report.id,
                    report_version_id=version.id,
                    customer_id=report.customer_id,
                    delivery_channel="EMAIL",
                    delivery_status=delivery_status,
                    recipient_address=target_email,
                    email_log_id=email_log.id,
                    sent_by_user_id=actor_user_id,
                    client_ip=ip_address,
                    user_agent=user_agent,
                    remarks=payload.remarks or "Email notification dispatched",
                    error_message=error_msg,
                    sent_at=sent_at,
                    metadata_json={"portal_url": portal_url, "verify_url": verify_url},
                )
                db.add(log)
                created_logs.append(log)

            elif channel == "WHATSAPP":
                target_phone = payload.recipient_phone or resolved_phone
                status_val = "SENT" if target_phone else "DELIVERY_FAILED"
                err = None if target_phone else "No customer WhatsApp/phone number available."
                log = ReportDeliveryLog(
                    tenant_id=tenant_id,
                    report_id=report.id,
                    report_version_id=version.id,
                    customer_id=report.customer_id,
                    delivery_channel="WHATSAPP",
                    delivery_status=status_val,
                    recipient_address=target_phone,
                    sent_by_user_id=actor_user_id,
                    client_ip=ip_address,
                    user_agent=user_agent,
                    remarks=payload.remarks
                    or f"WhatsApp notification queued for ULR {report.ulr_number}",
                    error_message=err,
                    sent_at=now if status_val == "SENT" else None,
                    metadata_json={"portal_url": portal_url, "verify_url": verify_url},
                )
                db.add(log)
                created_logs.append(log)

            else:
                # CUSTOMER_PORTAL or other configured portal channel
                log = ReportDeliveryLog(
                    tenant_id=tenant_id,
                    report_id=report.id,
                    report_version_id=version.id,
                    customer_id=report.customer_id,
                    delivery_channel=channel,
                    delivery_status="SENT",
                    recipient_address=payload.recipient_email or resolved_email,
                    sent_by_user_id=actor_user_id,
                    client_ip=ip_address,
                    user_agent=user_agent,
                    remarks=payload.remarks or "Published to Customer Portal",
                    sent_at=now,
                    metadata_json={"portal_url": portal_url},
                )
                db.add(log)
                created_logs.append(log)

        await db.flush()

        failed_logs = [item for item in created_logs if item.delivery_status == "DELIVERY_FAILED"]
        if failed_logs:
            try:
                from app.modules.notifications.escalation_service import (
                    NotificationEscalationService,
                )

                channels_str = ", ".join(item.delivery_channel for item in failed_logs)
                await NotificationEscalationService.dispatch_event_notification(
                    db=db,
                    tenant_id=tenant_id,
                    event_code="DELIVERY_FAILED",
                    title=f"Customer Delivery Failed ({channels_str})",
                    message=(
                        f"Delivery failed for report {report.report_number} ({report.ulr_number}): "
                        f"{failed_logs[0].error_message or 'Delivery error'}"
                    ),
                    entity_type="TEST_REPORT",
                    entity_id=report.id,
                    entity_reference=report.ulr_number,
                    action_url="/lab/reports/register",
                )
            except Exception as exc:  # pragma: no cover
                logger.warning("Non-fatal notification error on delivery failure: %s", exc)

        return SendReportResponse(
            report_id=report.id,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            deliveries=[_serialize_delivery_log(item) for item in created_logs],
        )

    @classmethod
    async def notify_customer_on_release(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID | None,
    ) -> None:
        """Publishes to Customer Portal and dispatches notification email upon report release."""
        cfg = _load_portal_delivery_config()
        channels = ["CUSTOMER_PORTAL"]
        if bool(cfg.get("email_notification_enabled_on_release", True)):
            channels.append("EMAIL")

        await cls.send_report_to_customer(
            db=db,
            tenant_id=tenant_id,
            report_id=report_id,
            actor_user_id=actor_user_id,
            payload=SendReportRequest(
                channels=channels,
                remarks="Automatic release notification",
            ),
        )

    @classmethod
    async def list_report_delivery_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
    ) -> ReportDeliveryHistoryResponse:
        await set_tenant_context(db, tenant_id)
        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.tenant_id == tenant_id, TestReport.id == report_id
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")

        logs = list(
            (
                await db.execute(
                    select(ReportDeliveryLog)
                    .where(
                        ReportDeliveryLog.tenant_id == tenant_id,
                        ReportDeliveryLog.report_id == report_id,
                    )
                    .order_by(ReportDeliveryLog.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return ReportDeliveryHistoryResponse(
            report_id=report.id,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            total=len(logs),
            items=[_serialize_delivery_log(item) for item in logs],
        )
