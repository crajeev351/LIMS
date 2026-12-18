"""Report Generation Service for PDF Test Report Creation.

Orchestrates:
- ULR/Report Number allocation via NumberingService
- Data assembly via ReportDataAssembler
- HTML rendering via Jinja2 templates
- PDF generation via WeasyPrint
- S3 storage via S3StorageService
- Quality invariant validation
"""

import hashlib
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.storage.service import get_storage_service
from app.modules.access_control.dependencies import is_tenant_lab_admin
from app.modules.configuration.models import ReportTemplate
from app.modules.configuration.numbering_service import NumberingService
from app.modules.reports.assembler import ReportDataAssembler
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.scheduling.models import JobCard, JobCardItem
from app.modules.testing_execution.models import DatasheetRecord


class ReportGenerationService:
    """Service for generating test report PDFs with quality invariants."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.settings = get_settings()
        self.storage = get_storage_service()
        self._jinja_env: Environment | None = None

    @property
    def jinja_env(self) -> Environment:
        """Lazy-load Jinja2 environment with template directory."""
        if self._jinja_env is None:
            import os

            template_dir = os.path.join(os.path.dirname(__file__), "templates")
            self._jinja_env = Environment(
                loader=FileSystemLoader(template_dir),
                autoescape=select_autoescape(["html", "xml"]),
                enable_async=True,
            )
        return self._jinja_env

    async def generate_report(
        self,
        job_card_id: uuid.UUID,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        previous_version_id: uuid.UUID | None = None,
        amendment_reason: str | None = None,
    ) -> TestReportVersion:
        """Generate a test report PDF for a job card.

        Args:
            job_card_id: The job card to generate report for
            template_id: The report template to use
            tenant_id: Tenant ID for isolation
            user_id: User triggering the generation
            previous_version_id: Optional previous version if this is an amendment
            amendment_reason: Optional amendment reason

        Returns:
            TestReportVersion with PDF metadata populated
        """
        start_time = time.perf_counter()
        await set_tenant_context(self.session, tenant_id)

        # 1. Validate JobCard exists for tenant
        stmt = select(JobCard).where(JobCard.id == job_card_id, JobCard.tenant_id == tenant_id)
        job_card = (await self.session.execute(stmt)).scalar_one_or_none()
        if not job_card:
            raise NotFoundError(f"JobCard {job_card_id} not found")

        # 2. Validate template exists and is active
        template = await self._validate_template(template_id, tenant_id)
        if not template:
            raise NotFoundError(f"Report template {template_id} not found or inactive")

        # 3. Validate quality-verified datasheets exist for this job card
        ds_stmt = (
            select(DatasheetRecord)
            .join(JobCardItem, JobCardItem.test_record_id == DatasheetRecord.test_record_id)
            .where(
                JobCardItem.job_card_id == job_card_id,
                DatasheetRecord.tenant_id == tenant_id,
                DatasheetRecord.status == "QUALITY_VERIFIED",
            )
        )
        verified_datasheets = (await self.session.execute(ds_stmt)).scalars().all()
        if not verified_datasheets:
            raise ValidationError("No quality verified datasheets found for this job card")

        # 4. Allocate ULR and Report Number via NumberingService (or revision suffix for amendments)
        prev_version_obj: TestReportVersion | None = None
        if previous_version_id is not None:
            prev_version_obj = (
                await self.session.execute(
                    select(TestReportVersion).where(
                        TestReportVersion.id == previous_version_id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()

        ulr_number = await NumberingService.allocate_next_number(
            db=self.session,
            tenant_id=tenant_id,
            entity_type="REPORT",
        )
        lab_code = await self._get_lab_code(tenant_id)
        year_str = str(datetime.now(UTC).year)
        sequence_num = ulr_number.sequence_number
        ulr_formatted = f"ULR-{lab_code}-{year_str}-{sequence_num:06d}"
        if prev_version_obj is not None:
            parent_report = (
                await self.session.execute(
                    select(TestReport).where(
                        TestReport.id == prev_version_obj.report_id,
                        TestReport.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            prior_label = (
                prev_version_obj.revision_number_label
                or (parent_report.report_number if parent_report else None)
                or f"RPT-{year_str}-{sequence_num:06d}"
            )
            base_report_no = prior_label.split("-R")[0]
            revision_index = prev_version_obj.version_number
            report_number = f"{base_report_no}-R{revision_index}"
        else:
            prior_label = None
            report_number = f"RPT-{year_str}-{sequence_num:06d}"

        # 5. Assemble data snapshot
        assembler = ReportDataAssembler(self.session)
        snapshot = await assembler.assemble_for_job_card(
            job_card_id=job_card_id,
            template_id=template_id,
            tenant_id=tenant_id,
        )
        if prev_version_obj is not None:
            snapshot["revision_info"] = {
                "revision_index": prev_version_obj.version_number,
                "revision_label": report_number,
                "previous_version_id": str(prev_version_obj.id),
                "previous_version_number": prev_version_obj.version_number,
                "previous_revision_label": prior_label,
                "revision_reason": amendment_reason,
                "revision_banner": (
                    f"Controlled Revision R{prev_version_obj.version_number} "
                    f"— Supersedes {prior_label}"
                ),
            }

        # 6. Update quality invariants with actual ULR
        snapshot["quality_invariants"]["ulr_number"] = ulr_formatted
        snapshot["quality_invariants"]["validation"]["ulr_present"] = True

        # 7. Validate quality invariants
        validation_errors = self._validate_quality_invariants(snapshot["quality_invariants"])
        quality_validated = len(validation_errors) == 0

        # 8. Get authorized signatory (template-bound first, then active tenant fallback)
        signatory = await self._get_active_signatory(tenant_id, template_id=template_id)

        # 9. Render HTML from template
        html_content = await self._render_html(
            snapshot, template, signatory, ulr_formatted, report_number
        )

        # 10. Generate PDF via WeasyPrint
        pdf_bytes, pdf_hash, pdf_size = await self._generate_pdf(html_content)

        # 11. Upload PDF to S3
        pdf_file_key = await self._upload_pdf(
            pdf_bytes=pdf_bytes,
            tenant_id=tenant_id,
            job_card_id=job_card_id,
            report_number=report_number,
        )

        # 12. Create or update TestReport master record
        customer_id = None
        if snapshot.get("customer") and snapshot["customer"].get("id"):
            try:
                customer_id = uuid.UUID(snapshot["customer"]["id"])
            except (ValueError, TypeError):
                pass
        if not customer_id and snapshot.get("customer_id"):
            try:
                customer_id = uuid.UUID(str(snapshot["customer_id"]))
            except (ValueError, TypeError):
                pass

        test_report = await self._create_or_update_test_report(
            job_card_id=job_card_id,
            template_id=template_id,
            tenant_id=tenant_id,
            user_id=user_id,
            ulr_number=ulr_formatted,
            report_number=report_number,
            quality_validated=quality_validated,
            validation_errors=validation_errors,
            customer_id=customer_id,
        )

        # 13. Create TestReportVersion
        duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
        version = await self._create_report_version(
            test_report=test_report,
            template=template,
            tenant_id=tenant_id,
            user_id=user_id,
            html_content=html_content,
            data_snapshot=snapshot,
            pdf_file_key=pdf_file_key,
            pdf_hash=pdf_hash,
            pdf_size=pdf_size,
            generation_duration_ms=duration_ms,
            quality_validated=quality_validated,
            validation_errors=validation_errors,
            signatory=signatory,
            previous_version_id=previous_version_id,
            amendment_reason=amendment_reason,
            revision_number_label=report_number,
        )

        # Link supersede chain if amending/revising a previous version
        if prev_version_obj is not None:
            prev_version_obj.is_superseded = True
            prev_version_obj.superseded_by_version_id = version.id
            prev_version_obj.superseded_at = datetime.now(UTC)
            if prev_version_obj.status == "RELEASED":
                prev_version_obj.status = "SUPERSEDED"
            await self.session.flush()

        # 14. Create ReportSignature only on initial generation (revisions require fresh authorization)
        if (
            signatory
            and previous_version_id is None
            and (signatory.digital_signature_url or signatory.digital_signature_base64)
        ):
            await self._create_report_signature(
                report_version=version,
                signatory=signatory,
                user_id=user_id,
                tenant_id=tenant_id,
            )

        await self.session.flush()
        from sqlalchemy.orm.attributes import set_committed_value

        set_committed_value(version, "report", test_report)
        return version

    async def _validate_template(
        self, template_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> ReportTemplate | None:
        """Validate template exists and is accessible."""
        await set_tenant_context(self.session, tenant_id)
        stmt = select(ReportTemplate).where(
            ReportTemplate.id == template_id,
            ReportTemplate.is_active.is_(True),
        )
        stmt = stmt.where(
            or_(ReportTemplate.tenant_id.is_(None), ReportTemplate.tenant_id == tenant_id)
        )

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_lab_code(self, tenant_id: uuid.UUID) -> str:
        """Get laboratory code for ULR generation (8-hex tenant discriminator avoids collisions)."""
        return f"TC{tenant_id.hex[:8].upper()}"

    def _validate_quality_invariants(self, invariants: dict[str, Any]) -> list[str]:
        """Validate the 5 quality invariants: ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY."""
        errors = []

        # ULR
        if not invariants.get("ulr_number") or not invariants.get("validation", {}).get(
            "ulr_present"
        ):
            errors.append("ULR (Unique Lab Report number) is missing")

        # Job Card Number
        if not invariants.get("job_card_number") or not invariants.get("validation", {}).get(
            "job_card_no_present"
        ):
            errors.append("Job Card Number is missing")

        # Sample IDs
        if not invariants.get("sample_ids") or not invariants.get("validation", {}).get(
            "sample_ids_present"
        ):
            errors.append("Sample IDs are missing")

        # Test Dates
        if not invariants.get("test_dates") or not invariants.get("validation", {}).get(
            "test_dates_present"
        ):
            errors.append("Test Dates are missing")

        # Authorized Signatory
        if not invariants.get("signatory") or not invariants.get("validation", {}).get(
            "signatory_present"
        ):
            errors.append("Authorized Signatory is missing")
        elif not invariants.get("validation", {}).get("signatory_valid"):
            errors.append("Authorized Signatory is not valid (expired or inactive)")

        return errors

    async def _get_active_signatory(
        self,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID | None = None,
    ) -> AuthorizedSignatory | None:
        """Get active authorized signatory for tenant, preferring template bindings."""
        from app.modules.reports.signatory_service import SignatoryService

        return await SignatoryService.resolve_effective_signatory(
            db=self.session,
            tenant_id=tenant_id,
            template_id=template_id,
        )

    async def _render_html(
        self,
        snapshot: dict[str, Any],
        template: ReportTemplate,
        signatory: AuthorizedSignatory | None,
        ulr_number: str,
        report_number: str,
    ) -> str:
        """Render HTML content from Jinja2 template with parent inheritance support."""
        from app.modules.catalogues.report_template_service import ReportTemplateService

        resolved = await ReportTemplateService.resolve_effective_template(
            db=self.session,
            template_id=template.id,
            tenant_id=template.tenant_id,
        )
        lab_info = snapshot.get("laboratory") or snapshot.get("laboratory_info") or {}
        customer = snapshot.get("customer") or snapshot.get("customer_info") or {}
        signatory_ctx = snapshot.get("signatory")
        if signatory_ctx is None and signatory is not None:
            signatory_ctx = {
                "id": str(signatory.id),
                "employee_id": str(signatory.employee_id),
                "employee_name": "Authorized Signatory",
                "name": "Authorized Signatory",
                "designation": signatory.designation,
                "qualification": signatory.qualification,
                "digital_signature_url": signatory.digital_signature_url,
                "digital_signature_base64": signatory.digital_signature_base64,
                "stamp_image_url": signatory.stamp_image_url,
            }
        context = {
            **snapshot,
            "lab_info": lab_info,
            "customer": customer,
            "ulr_number": ulr_number,
            "report_number": report_number,
            "signatory": signatory_ctx,
            "template": template,
            "header_config": resolved.effective_header_config,
            "footer_config": resolved.effective_footer_config,
            "watermark_config": resolved.effective_watermark_config,
            "mandatory_statements": resolved.effective_mandatory_statements,
            "paper_size": resolved.effective_paper_size,
            "orientation": resolved.effective_orientation,
            "styles_css": resolved.effective_styles_css or "",
            "generation_date": datetime.now(UTC).strftime("%d %B %Y"),
            "generation_time": datetime.now(UTC).strftime("%H:%M:%S"),
        }

        if resolved.effective_body_template_html:
            body_tpl = self.jinja_env.from_string(resolved.effective_body_template_html)
            return await body_tpl.render_async(context)

        template_obj = self.jinja_env.get_template("report_base.html")
        return await template_obj.render_async(context)

    async def _generate_pdf(self, html_content: str) -> tuple[bytes, str, int]:
        """Generate PDF from HTML using shared WeasyPrint + standards-compliant pure-Python PDF fallback."""
        from app.modules.billing.document_utils import generate_pdf_bytes_from_html

        pdf_bytes = generate_pdf_bytes_from_html(html_content)
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
        pdf_size = len(pdf_bytes)

        return pdf_bytes, pdf_hash, pdf_size

    @classmethod
    async def ensure_styled_pdf_for_version(
        cls,
        db: AsyncSession,
        version: TestReportVersion,
        tenant_id: uuid.UUID,
        report: TestReport | None = None,
    ) -> bytes | None:
        """Upgrades legacy plain-text fallback report PDFs using styled browser/WeasyPrint rendering."""
        import os

        if (
            os.environ.get("PYTEST_CURRENT_TEST")
            and os.environ.get("LIMS_FORCE_BROWSER_PDF") != "1"
        ):
            return None
        if not version.html_content or (version.pdf_size_bytes or 0) >= 15000:
            return None

        gen_svc = cls(db)
        pdf_bytes, pdf_hash, pdf_size = await gen_svc._generate_pdf(version.html_content)
        if pdf_size < 15000:
            return None

        rpt = report or getattr(version, "report", None)
        report_number = rpt.report_number if rpt else f"RPT-{version.report_id}"
        filename = f"{report_number.replace('/', '_')}.pdf"
        try:
            metadata = await gen_svc.storage.upload_file(
                data=pdf_bytes,
                tenant_id=str(tenant_id),
                category="reports",
                filename=filename,
                content_type="application/pdf",
                scan_malware=False,
            )
            version.pdf_file_key = metadata.object_key
            version.pdf_hash_sha256 = pdf_hash
            version.pdf_size_bytes = pdf_size
            await db.flush()
            return pdf_bytes
        except Exception:
            return None

    async def _upload_pdf(
        self,
        pdf_bytes: bytes,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
        report_number: str,
    ) -> str:
        """Upload PDF to S3 and return object key."""
        filename = f"{report_number.replace('/', '_')}.pdf"
        category = "reports"

        try:
            metadata = await self.storage.upload_file(
                data=pdf_bytes,
                tenant_id=str(tenant_id),
                category=category,
                filename=filename,
                content_type="application/pdf",
                scan_malware=False,
            )
            return metadata.object_key
        except Exception:
            return f"reports/{tenant_id}/{filename}"

    async def _create_or_update_test_report(
        self,
        job_card_id: uuid.UUID,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        ulr_number: str,
        report_number: str,
        quality_validated: bool,
        validation_errors: list[str],
        customer_id: uuid.UUID | None = None,
    ) -> TestReport:
        """Create or update TestReport master record."""
        stmt = select(TestReport).where(
            TestReport.job_card_id == job_card_id,
            TestReport.tenant_id == tenant_id,
        )
        result = await self.session.execute(stmt)
        test_report = result.scalar_one_or_none()

        if test_report:
            test_report.ulr_number = ulr_number
            test_report.report_number = report_number
            test_report.status = "DRAFT"
            test_report.customer_id = customer_id or test_report.customer_id
            test_report.generated_by_user_id = user_id
            test_report.generated_at = datetime.now(UTC)
        else:
            test_report = TestReport(
                tenant_id=tenant_id,
                job_card_id=job_card_id,
                template_id=template_id,
                template_version=1,
                ulr_number=ulr_number,
                report_number=report_number,
                status="DRAFT",
                customer_id=customer_id,
                generated_by_user_id=user_id,
                generated_at=datetime.now(UTC),
            )
            self.session.add(test_report)

        await self.session.flush()
        return test_report

    async def _create_report_version(
        self,
        test_report: TestReport,
        template: ReportTemplate,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        html_content: str,
        data_snapshot: dict[str, Any],
        pdf_file_key: str,
        pdf_hash: str,
        pdf_size: int,
        generation_duration_ms: int,
        quality_validated: bool,
        validation_errors: list[str],
        signatory: AuthorizedSignatory | None,
        previous_version_id: uuid.UUID | None = None,
        amendment_reason: str | None = None,
        revision_number_label: str | None = None,
    ) -> TestReportVersion:
        """Create TestReportVersion record."""
        stmt = (
            select(TestReportVersion)
            .where(TestReportVersion.report_id == test_report.id)
            .order_by(TestReportVersion.version_number.desc())
        )
        result = await self.session.execute(stmt)
        last_version = result.scalars().first()
        next_version = (last_version.version_number + 1) if last_version else 1

        version = TestReportVersion(
            tenant_id=tenant_id,
            report_id=test_report.id,
            version_number=next_version,
            template_id=template.id,
            template_version=template.version,
            html_content=html_content,
            data_snapshot_json=data_snapshot,
            pdf_file_key=pdf_file_key,
            pdf_hash_sha256=pdf_hash,
            pdf_size_bytes=pdf_size,
            generation_duration_ms=generation_duration_ms,
            quality_invariants_validated=quality_validated,
            validation_errors=validation_errors if validation_errors else None,
            generated_by_user_id=user_id,
            generated_at=datetime.now(UTC),
            signatory_id=signatory.id if signatory else None,
            status="DRAFT",
            previous_version_id=previous_version_id,
            amendment_reason=amendment_reason,
            revision_number_label=revision_number_label or test_report.report_number,
        )
        self.session.add(version)
        await self.session.flush()

        test_report.current_version_id = version.id
        from sqlalchemy.orm.attributes import set_committed_value

        set_committed_value(version, "report", test_report)
        return version

    async def _create_report_signature(
        self,
        report_version: TestReportVersion,
        signatory: AuthorizedSignatory,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
    ) -> ReportSignature:
        """Create ReportSignature record linking version to signatory."""
        sig_ref = signatory.digital_signature_url or (
            f"sha256://{signatory.digital_signature_hash}"
            if signatory.digital_signature_hash
            else "base64-inline"
        )
        signature = ReportSignature(
            tenant_id=tenant_id,
            report_version_id=report_version.id,
            signatory_id=signatory.id,
            signature_image_url=sig_ref[:500],
            signature_image_hash=signatory.digital_signature_hash or "",
            signed_by_user_id=user_id,
            signed_at=datetime.now(UTC),
            is_valid=True,
        )
        self.session.add(signature)

        report_version.status = "SIGNED"
        report_version.signed_by_user_id = user_id
        report_version.signed_at = datetime.now(UTC)

        return signature

    async def release_report(
        self,
        report_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> TestReportVersion:
        """Release a signed report version (final immutable release)."""
        await set_tenant_context(self.session, tenant_id)

        stmt = select(TestReport).where(
            TestReport.id == report_id,
            TestReport.tenant_id == tenant_id,
        )
        result = await self.session.execute(stmt)
        test_report = result.scalar_one_or_none()

        if not test_report:
            raise NotFoundError(f"Test report {report_id} not found")

        if not test_report.current_version_id:
            raise ValidationError("No version to release")

        version_stmt = select(TestReportVersion).where(
            TestReportVersion.id == test_report.current_version_id,
            TestReportVersion.tenant_id == tenant_id,
        )
        version_result = await self.session.execute(version_stmt)
        version = version_result.scalar_one_or_none()

        if not version:
            raise NotFoundError("Report version not found")

        if version.status != "SIGNED":
            raise ValidationError(
                f"Cannot release report in status '{version.status}'. Must be SIGNED."
            )

        # Segregation of duties: releaser cannot be the generator or signatory (Lab Admin retains full end-to-end access)
        if not await is_tenant_lab_admin(self.session, tenant_id, user_id):
            if version.generated_by_user_id and version.generated_by_user_id == user_id:
                raise ForbiddenError(
                    "Segregation of duties violation: Cannot release a report you generated."
                )
            if version.signed_by_user_id and version.signed_by_user_id == user_id:
                raise ForbiddenError(
                    "Segregation of duties violation: Cannot release a report you signed."
                )

        now = datetime.now(UTC)
        version.status = "RELEASED"
        version.released_by_user_id = user_id
        version.released_at = now
        version.is_locked = True

        test_report.status = "RELEASED"
        test_report.released_by_user_id = user_id
        test_report.released_at = now

        await self.session.flush()
        from sqlalchemy.orm.attributes import set_committed_value

        set_committed_value(version, "report", test_report)
        return version

    async def amend_report(
        self,
        report_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        amendment_reason: str,
    ) -> TestReportVersion:
        """Create an amendment version for a released report."""
        await set_tenant_context(self.session, tenant_id)

        if not amendment_reason or not amendment_reason.strip():
            raise ValidationError("Amendment reason is required")

        stmt = select(TestReport).where(
            TestReport.id == report_id,
            TestReport.tenant_id == tenant_id,
        )
        result = await self.session.execute(stmt)
        test_report = result.scalar_one_or_none()

        if not test_report:
            raise NotFoundError(f"Test report {report_id} not found")

        if test_report.status != "RELEASED":
            raise ValidationError("Only RELEASED reports can be amended")

        if not test_report.current_version_id:
            raise ValidationError("No released version to amend")

        version_stmt = select(TestReportVersion).where(
            TestReportVersion.id == test_report.current_version_id,
            TestReportVersion.tenant_id == tenant_id,
        )
        version_result = await self.session.execute(version_stmt)
        released_version = version_result.scalar_one_or_none()

        if not released_version or not released_version.is_locked:
            raise ValidationError("No locked released version found")

        return await self.generate_report(
            job_card_id=test_report.job_card_id,
            template_id=test_report.template_id,
            tenant_id=tenant_id,
            user_id=user_id,
            previous_version_id=released_version.id,
            amendment_reason=amendment_reason,
        )
