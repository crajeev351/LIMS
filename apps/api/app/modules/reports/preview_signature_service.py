"""Service layer for L8.8 Report Preview & Digital Signature Capture.

Provides:
- Non-persistent live HTML preview rendered directly from actual job-card & datasheet snapshots
  without consuming ULR sequences or mutating report records
- Stored report/version HTML preview with optional preview watermark overlay
- Authorized digital signature capture (stored profile, drawn signature pad, uploaded PNG/JPEG,
  or cryptographic digest sign-off) with PNG/JPEG magic-byte validation
- Cryptographic document integrity hash & HMAC-SHA256 signature digest verification
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.storage.policy import inspect_file_bytes
from app.modules.catalogues.report_template_service import ReportTemplateService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import ReportTemplate
from app.modules.reports.assembler import ReportDataAssembler
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.preview_signature_schemas import (
    LiveReportPreviewRequest,
    ReportPreviewResponse,
    ReportSignatureRecordResponse,
    SegregationPolicyConfig,
    SignatureConfigOptionsResponse,
    SignatureVerificationCheckItem,
    SignReportVersionRequest,
    SignReportVersionResponse,
    VerifyReportSignatureResponse,
)
from app.modules.reports.service import ReportGenerationService
from app.modules.reports.signatory_schemas import ValidateSignatoryRequest
from app.modules.reports.signatory_service import SignatoryService
from app.modules.scheduling.models import JobCard

_SEED_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "data"
    / "seeds"
    / "module8_signature_config.json"
)


class ReportPreviewSignatureService:
    """Service coordinating live report previews, digital signature capture, and verification."""

    @staticmethod
    def load_seed_config() -> dict[str, Any]:
        """Load L8.8 preview/signature metadata from module8_signature_config.json."""
        if not _SEED_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Signature workflow configuration seed file not found",
            )
        with open(_SEED_PATH, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data

    @staticmethod
    def compute_document_hash(
        version_id: uuid.UUID,
        html_content: str,
        pdf_hash_sha256: str | None,
        data_snapshot_json: dict[str, Any],
    ) -> str:
        """Compute deterministic SHA-256 over version HTML, PDF hash, and assembled snapshot."""
        canonical_snapshot = json.dumps(data_snapshot_json or {}, sort_keys=True, default=str)
        html_hash = hashlib.sha256((html_content or "").encode("utf-8")).hexdigest()
        snapshot_hash = hashlib.sha256(canonical_snapshot.encode("utf-8")).hexdigest()
        material = f"{version_id}|{pdf_hash_sha256 or ''}|{html_hash}|{snapshot_hash}"
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    @staticmethod
    def compute_signature_digest(
        version_id: uuid.UUID,
        signatory_id: uuid.UUID,
        document_hash_sha256: str,
        signed_at: datetime,
        signature_image_hash: str,
    ) -> str:
        """Compute HMAC-SHA256 cryptographic digest binding version, signatory, and timestamp."""
        secret = get_settings().jwt_secret_key.get_secret_value().encode("utf-8")
        signed_iso = signed_at.astimezone(UTC).isoformat()
        payload = f"{version_id}|{signatory_id}|{document_hash_sha256}|{signed_iso}|{signature_image_hash}"
        return hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    @classmethod
    def _resolve_watermark_text(
        cls,
        seed: dict[str, Any],
        watermark_code: str | None,
        custom_watermark_text: str | None,
        include_draft_watermark: bool,
    ) -> str:
        if not include_draft_watermark:
            return ""
        if custom_watermark_text is not None:
            return custom_watermark_text.strip()
        if watermark_code:
            presets = {item["code"]: item["text"] for item in seed.get("preview_watermarks", [])}
            if watermark_code not in presets:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Invalid watermark_code '{watermark_code}'. Allowed: {sorted(presets)}",
                )
            return str(presets[watermark_code])
        default_presets = seed.get("preview_watermarks", [])
        return str(default_presets[0]["text"]) if default_presets else ""

    @classmethod
    async def get_config_options(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> SignatureConfigOptionsResponse:
        """Return dynamic preview watermarks, capture modes, verification states, and eligible signatories."""
        seed = cls.load_seed_config()
        sig_list = await SignatoryService.list_signatories(
            db=db,
            tenant_id=tenant_id,
            active_only=True,
        )
        eligible = [item for item in sig_list.items if item.is_currently_valid]
        policy = seed.get("segregation_policy", {})
        return SignatureConfigOptionsResponse(
            preview_watermarks=seed.get("preview_watermarks", []),
            capture_modes=seed.get("capture_modes", []),
            verification_statuses=seed.get("verification_statuses", []),
            segregation_policy=SegregationPolicyConfig(
                require_signatory_identity_match=bool(
                    policy.get("require_signatory_identity_match", True)
                ),
                allow_admin_proxy_sign=bool(policy.get("allow_admin_proxy_sign", False)),
                enforce_author_signatory_segregation=bool(
                    policy.get("enforce_author_signatory_segregation", False)
                ),
                require_fresh_auth_on_amendment=bool(
                    policy.get("require_fresh_auth_on_amendment", True)
                ),
            ),
            max_captured_signature_kb=int(seed.get("max_captured_signature_kb", 1024)),
            allowed_image_mimes=seed.get("allowed_image_mimes", ["image/png", "image/jpeg"]),
            eligible_signatories=eligible,
        )

    @classmethod
    async def _serialize_signatory_dict(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory: AuthorizedSignatory,
        captured_base64: str | None = None,
    ) -> dict[str, Any]:
        emp_map = await SignatoryService._get_employee_info_map(
            db, tenant_id, [signatory.employee_id]
        )
        emp_name, _ = emp_map.get(signatory.employee_id, (None, None))
        if not emp_name and signatory.employee is not None:
            emp_name = getattr(signatory.employee, "email", None)
        return {
            "id": str(signatory.id),
            "employee_id": str(signatory.employee_id),
            "name": emp_name or "Authorized Signatory",
            "employee_name": emp_name or "Authorized Signatory",
            "designation": signatory.designation,
            "qualification": signatory.qualification,
            "scope_category": signatory.scope_category,
            "signature_method": signatory.signature_method,
            "digital_signature_url": signatory.digital_signature_url,
            "digital_signature_base64": signatory.digital_signature_base64,
            "captured_signature_base64": captured_base64,
            "stamp_image_url": signatory.stamp_image_url,
            "valid_from": signatory.valid_from.isoformat() if signatory.valid_from else None,
            "valid_until": signatory.valid_until.isoformat() if signatory.valid_until else None,
        }

    @classmethod
    async def _render_preview_html(
        cls,
        db: AsyncSession,
        snapshot: dict[str, Any],
        template: ReportTemplate,
        ulr_number: str,
        report_number: str,
        watermark_text: str,
    ) -> str:
        resolved = await ReportTemplateService.resolve_effective_template(
            db=db,
            template_id=template.id,
            tenant_id=template.tenant_id,
        )
        effective_watermark = dict(resolved.effective_watermark_config or {})
        if watermark_text:
            effective_watermark["enabled"] = True
            effective_watermark["text"] = watermark_text
        elif watermark_text == "":
            # Explicit empty watermark suppression for clean preview/signed copies
            effective_watermark["enabled"] = False
            effective_watermark["text"] = ""

        lab_info = snapshot.get("laboratory") or snapshot.get("laboratory_info") or {}
        customer = snapshot.get("customer") or snapshot.get("customer_info") or {}
        svc = ReportGenerationService(db)
        context = {
            **snapshot,
            "lab_info": lab_info,
            "laboratory": lab_info,
            "customer": customer,
            "customer_info": customer,
            "ulr_number": ulr_number,
            "report_number": report_number,
            "header_config": resolved.effective_header_config,
            "footer_config": resolved.effective_footer_config,
            "watermark_config": effective_watermark,
            "mandatory_statements": resolved.effective_mandatory_statements,
            "paper_size": resolved.effective_paper_size,
            "orientation": resolved.effective_orientation,
            "styles_css": resolved.effective_styles_css or "",
            "generation_date": datetime.now(UTC).strftime("%d %B %Y"),
            "generation_time": datetime.now(UTC).strftime("%H:%M:%S"),
        }

        if resolved.effective_body_template_html:
            body_tpl = svc.jinja_env.from_string(resolved.effective_body_template_html)
            return str(await body_tpl.render_async(context))

        template_obj = svc.jinja_env.get_template("report_base.html")
        return str(await template_obj.render_async(context))

    @classmethod
    async def generate_live_preview(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: LiveReportPreviewRequest,
    ) -> ReportPreviewResponse:
        """Render live HTML preview directly from job-card & verified datasheets without saving or consuming ULR."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()

        jc_stmt = select(JobCard).where(
            JobCard.id == payload.job_card_id,
            JobCard.tenant_id == tenant_id,
        )
        job_card = (await db.execute(jc_stmt)).scalar_one_or_none()
        if job_card is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"JobCard {payload.job_card_id} not found",
            )

        tpl_stmt = select(ReportTemplate).where(
            ReportTemplate.id == payload.template_id,
            ReportTemplate.is_active.is_(True),
            (ReportTemplate.tenant_id == tenant_id) | (ReportTemplate.tenant_id.is_(None)),
        )
        template = (await db.execute(tpl_stmt)).scalar_one_or_none()
        if template is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Report template {payload.template_id} not found or inactive",
            )

        assembler = ReportDataAssembler(db)
        snapshot = await assembler.assemble_for_job_card(
            job_card_id=payload.job_card_id,
            template_id=payload.template_id,
            tenant_id=tenant_id,
        )

        # Resolve preview signatory (explicit override or template/tenant default)
        signatory: AuthorizedSignatory | None = None
        if payload.signatory_id is not None:
            signatory = await SignatoryService._require_tenant_signatory(
                db, tenant_id, payload.signatory_id
            )
        else:
            signatory = await SignatoryService.resolve_effective_signatory(
                db=db,
                tenant_id=tenant_id,
                template_id=template.id,
            )

        if signatory is not None:
            snapshot["signatory"] = await cls._serialize_signatory_dict(db, tenant_id, signatory)
            snapshot["quality_invariants"]["authorized_signatory"] = {
                "id": str(signatory.id),
                "name": snapshot["signatory"]["employee_name"],
                "designation": signatory.designation,
            }
            snapshot["quality_invariants"]["validation"]["signatory_present"] = True

        preview_ulr = f"PREVIEW-ULR-{job_card.job_card_number}"
        preview_rpt = f"PREVIEW-RPT-{job_card.job_card_number}"
        snapshot["quality_invariants"]["ulr_number"] = preview_ulr
        snapshot["quality_invariants"]["validation"]["ulr_present"] = True

        svc = ReportGenerationService(db)
        validation_errors = svc._validate_quality_invariants(snapshot["quality_invariants"])

        watermark_text = cls._resolve_watermark_text(
            seed=seed,
            watermark_code=payload.watermark_code,
            custom_watermark_text=payload.custom_watermark_text,
            include_draft_watermark=payload.include_draft_watermark,
        )
        html_content = await cls._render_preview_html(
            db=db,
            snapshot=snapshot,
            template=template,
            ulr_number=preview_ulr,
            report_number=preview_rpt,
            watermark_text=watermark_text,
        )

        return ReportPreviewResponse(
            mode="LIVE_DRAFT_PREVIEW",
            report_id=None,
            version_id=None,
            version_number=None,
            job_card_id=payload.job_card_id,
            template_id=payload.template_id,
            ulr_number=preview_ulr,
            report_number=preview_rpt,
            status="PREVIEW",
            is_locked=False,
            can_sign=False,
            watermark_text=watermark_text or None,
            html_content=html_content,
            quality_invariants=snapshot["quality_invariants"],
            validation_errors=validation_errors,
            signatory=snapshot.get("signatory"),
            signatures=[],
            verification_status="UNSIGNED",
        )

    @classmethod
    async def _serialize_signatures(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        rows: list[ReportSignature],
    ) -> list[ReportSignatureRecordResponse]:
        if not rows:
            return []
        sig_ids = list({r.signatory_id for r in rows})
        sig_stmt = select(AuthorizedSignatory).where(
            AuthorizedSignatory.tenant_id == tenant_id,
            AuthorizedSignatory.id.in_(sig_ids),
        )
        sig_map = {s.id: s for s in (await db.execute(sig_stmt)).scalars().all()}
        emp_ids = list({s.employee_id for s in sig_map.values()})
        emp_map = await SignatoryService._get_employee_info_map(db, tenant_id, emp_ids)

        out: list[ReportSignatureRecordResponse] = []
        for r in rows:
            sig = sig_map.get(r.signatory_id)
            emp_name = emp_map.get(sig.employee_id, (None, None))[0] if sig else None
            out.append(
                ReportSignatureRecordResponse(
                    id=r.id,
                    report_version_id=r.report_version_id,
                    signatory_id=r.signatory_id,
                    signatory_name=emp_name,
                    signatory_designation=sig.designation if sig else None,
                    signature_method=r.signature_method,
                    signature_image_url=r.signature_image_url,
                    signature_image_hash=r.signature_image_hash,
                    has_captured_signature=bool(r.captured_signature_base64),
                    document_hash_sha256=r.document_hash_sha256,
                    signature_digest=r.signature_digest,
                    signing_remarks=r.signing_remarks,
                    verification_status=r.verification_status,
                    verified_at=r.verified_at,
                    signed_by_user_id=r.signed_by_user_id,
                    signed_at=r.signed_at,
                    ip_address=r.ip_address,
                    user_agent=r.user_agent,
                    is_valid=r.is_valid,
                )
            )
        return out

    @classmethod
    async def get_version_preview(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID | None = None,
        version_id: uuid.UUID | None = None,
        watermark_code: str | None = None,
        include_draft_watermark: bool = True,
    ) -> ReportPreviewResponse:
        """Build preview payload for an existing report or report version."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()

        version: TestReportVersion | None = None
        report: TestReport | None = None

        if version_id is not None:
            v_stmt = select(TestReportVersion).where(
                TestReportVersion.id == version_id,
                TestReportVersion.tenant_id == tenant_id,
            )
            version = (await db.execute(v_stmt)).scalar_one_or_none()
            if version is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Report version not found",
                )
            r_stmt = select(TestReport).where(
                TestReport.id == version.report_id,
                TestReport.tenant_id == tenant_id,
            )
            report = (await db.execute(r_stmt)).scalar_one_or_none()
        elif report_id is not None:
            r_stmt = select(TestReport).where(
                TestReport.id == report_id,
                TestReport.tenant_id == tenant_id,
            )
            report = (await db.execute(r_stmt)).scalar_one_or_none()
            if report is None or report.current_version_id is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Test report or version not found",
                )
            v_stmt = select(TestReportVersion).where(
                TestReportVersion.id == report.current_version_id,
                TestReportVersion.tenant_id == tenant_id,
            )
            version = (await db.execute(v_stmt)).scalar_one_or_none()

        if version is None or report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report version not found",
            )

        sig_rows = list(
            (
                await db.execute(
                    select(ReportSignature)
                    .where(
                        ReportSignature.report_version_id == version.id,
                        ReportSignature.tenant_id == tenant_id,
                    )
                    .order_by(ReportSignature.signed_at.desc())
                )
            )
            .scalars()
            .all()
        )
        signatures = await cls._serialize_signatures(db, tenant_id, sig_rows)

        watermark_text: str | None = None
        rendered_html = version.html_content
        if watermark_code is not None and not version.is_locked:
            tpl = (
                await db.execute(
                    select(ReportTemplate).where(ReportTemplate.id == version.template_id)
                )
            ).scalar_one_or_none()
            if tpl is not None:
                watermark_text = cls._resolve_watermark_text(
                    seed=seed,
                    watermark_code=watermark_code,
                    custom_watermark_text=None,
                    include_draft_watermark=include_draft_watermark,
                )
                rendered_html = await cls._render_preview_html(
                    db=db,
                    snapshot=dict(version.data_snapshot_json or {}),
                    template=tpl,
                    ulr_number=report.ulr_number,
                    report_number=report.report_number,
                    watermark_text=watermark_text,
                )

        ver_status = "UNSIGNED"
        if signatures:
            verification = await cls.verify_version_signature(db, tenant_id, version.id)
            ver_status = verification.verification_status

        snapshot = dict(version.data_snapshot_json or {})
        return ReportPreviewResponse(
            mode="STORED_VERSION_PREVIEW",
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            job_card_id=report.job_card_id,
            template_id=version.template_id,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            can_sign=(not version.is_locked and version.status not in {"RELEASED"}),
            watermark_text=watermark_text,
            html_content=rendered_html,
            quality_invariants=snapshot.get("quality_invariants", {}),
            validation_errors=list(version.validation_errors or []),
            signatory=snapshot.get("signatory"),
            signatures=signatures,
            verification_status=ver_status,
        )

    @classmethod
    def _decode_and_validate_captured_signature(
        cls,
        seed: dict[str, Any],
        raw_input: str,
    ) -> tuple[str, str]:
        """Decode and validate base64 signature payload via PNG/JPEG magic bytes. Returns (data_uri, sha256)."""
        payload = raw_input.strip()
        if payload.startswith("data:") and "," in payload:
            payload = payload.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid base64 captured signature payload",
            ) from exc

        if not raw_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Captured signature payload is empty",
            )
        max_kb = int(seed.get("max_captured_signature_kb", 1024))
        if len(raw_bytes) > max_kb * 1024:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Captured signature image exceeds {max_kb} KB limit",
            )

        inspected_mime = inspect_file_bytes(raw_bytes)
        allowed_mimes = set(seed.get("allowed_image_mimes", ["image/png", "image/jpeg"]))
        if inspected_mime not in allowed_mimes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unsupported or spoofed captured signature format '{inspected_mime}'. "
                    f"Allowed: {sorted(allowed_mimes)}"
                ),
            )
        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
        data_uri = f"data:{inspected_mime};base64,{base64.b64encode(raw_bytes).decode('ascii')}"
        return data_uri, sha256_hash

    @classmethod
    async def sign_report_version(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: SignReportVersionRequest,
        report_id: uuid.UUID | None = None,
        version_id: uuid.UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> SignReportVersionResponse:
        """Capture and apply authorized digital signature on a report version with cryptographic binding."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()

        allowed_modes = {item["code"] for item in seed.get("capture_modes", [])}
        if payload.capture_mode not in allowed_modes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid capture_mode '{payload.capture_mode}'. Allowed: {sorted(allowed_modes)}",
            )

        version: TestReportVersion | None = None
        report: TestReport | None = None
        if version_id is not None:
            version = (
                await db.execute(
                    select(TestReportVersion).where(
                        TestReportVersion.id == version_id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if version is not None:
                report = (
                    await db.execute(
                        select(TestReport).where(
                            TestReport.id == version.report_id,
                            TestReport.tenant_id == tenant_id,
                        )
                    )
                ).scalar_one_or_none()
        elif report_id is not None:
            report = (
                await db.execute(
                    select(TestReport).where(
                        TestReport.id == report_id,
                        TestReport.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if report is not None and report.current_version_id is not None:
                version = (
                    await db.execute(
                        select(TestReportVersion).where(
                            TestReportVersion.id == report.current_version_id,
                            TestReportVersion.tenant_id == tenant_id,
                        )
                    )
                ).scalar_one_or_none()

        if version is None or report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report or version not found",
            )

        if version.is_locked or version.status in {"RELEASED", "REJECTED", "WITHDRAWN"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot sign report version in '{version.status}' state; create a new version first",
            )

        # Resolve candidate AuthorizedSignatory
        signatory: AuthorizedSignatory | None = None
        if payload.signatory_id is not None:
            signatory = await SignatoryService._require_tenant_signatory(
                db, tenant_id, payload.signatory_id
            )
        else:
            # Prefer active signatory belonging to calling user
            user_sig_stmt = (
                select(AuthorizedSignatory)
                .where(
                    AuthorizedSignatory.tenant_id == tenant_id,
                    AuthorizedSignatory.employee_id == user_id,
                )
                .order_by(
                    AuthorizedSignatory.is_active.desc(), AuthorizedSignatory.created_at.desc()
                )
            )
            signatory = (await db.execute(user_sig_stmt)).scalars().first()
            if signatory is None:
                signatory = await SignatoryService.resolve_effective_signatory(
                    db=db,
                    tenant_id=tenant_id,
                    template_id=version.template_id,
                )

        if signatory is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No authorized signatory profile configured for signing this report",
            )

        from app.modules.access_control.dependencies import is_tenant_lab_admin

        is_lab_admin = await is_tenant_lab_admin(db, tenant_id, user_id)
        seg_policy = seed.get("segregation_policy", {})
        if (
            not is_lab_admin
            and seg_policy.get("require_signatory_identity_match", True)
            and not seg_policy.get("allow_admin_proxy_sign", False)
        ):
            if signatory.employee_id != user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Signatory identity mismatch: authenticated user does not match selected authorized signatory",
                )

        if (
            not is_lab_admin
            and seg_policy.get("enforce_author_signatory_segregation", False)
            and version.generated_by_user_id == user_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Segregation of duties violation: report generator cannot sign this version",
            )

        # Validate signatory eligibility (active, non-revoked, within date range, template bound)
        validation = await SignatoryService.validate_signatory(
            db=db,
            tenant_id=tenant_id,
            signatory_id=signatory.id,
            payload=ValidateSignatoryRequest(template_id=version.template_id),
        )
        if not validation.is_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Signatory is not authorized to sign: {'; '.join(validation.reasons)}",
            )

        captured_data_uri: str | None = None
        captured_hash: str | None = None
        if payload.capture_mode in {"DRAWN_PAD", "UPLOADED_IMAGE"}:
            if not payload.captured_signature_base64:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"captured_signature_base64 is required when capture_mode='{payload.capture_mode}'",
                )
            captured_data_uri, captured_hash = cls._decode_and_validate_captured_signature(
                seed, payload.captured_signature_base64
            )
        elif payload.captured_signature_base64:
            captured_data_uri, captured_hash = cls._decode_and_validate_captured_signature(
                seed, payload.captured_signature_base64
            )

        # Update snapshot signatory + re-render signed HTML & PDF
        template = (
            await db.execute(select(ReportTemplate).where(ReportTemplate.id == version.template_id))
        ).scalar_one_or_none()
        if template is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report template for version not found",
            )

        snapshot = dict(version.data_snapshot_json or {})
        snapshot["signatory"] = await cls._serialize_signatory_dict(
            db=db,
            tenant_id=tenant_id,
            signatory=signatory,
            captured_base64=captured_data_uri,
        )
        snapshot.setdefault("quality_invariants", {})
        snapshot["quality_invariants"]["authorized_signatory"] = {
            "id": str(signatory.id),
            "name": snapshot["signatory"]["employee_name"],
            "designation": signatory.designation,
        }
        snapshot["quality_invariants"].setdefault("validation", {})["signatory_present"] = True

        signed_html = await cls._render_preview_html(
            db=db,
            snapshot=snapshot,
            template=template,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            watermark_text="",
        )
        gen_svc = ReportGenerationService(db)
        pdf_bytes, pdf_hash, pdf_size = await gen_svc._generate_pdf(signed_html)
        pdf_file_key = await gen_svc._upload_pdf(
            pdf_bytes=pdf_bytes,
            tenant_id=tenant_id,
            job_card_id=report.job_card_id,
            report_number=report.report_number,
        )

        version.html_content = signed_html
        version.data_snapshot_json = snapshot
        version.pdf_file_key = pdf_file_key
        version.pdf_hash_sha256 = pdf_hash
        version.pdf_size_bytes = pdf_size

        now = datetime.now(UTC)
        sig_img_hash = captured_hash or signatory.digital_signature_hash or ""
        doc_hash = cls.compute_document_hash(
            version_id=version.id,
            html_content=signed_html,
            pdf_hash_sha256=pdf_hash,
            data_snapshot_json=snapshot,
        )
        sig_digest = cls.compute_signature_digest(
            version_id=version.id,
            signatory_id=signatory.id,
            document_hash_sha256=doc_hash,
            signed_at=now,
            signature_image_hash=sig_img_hash,
        )
        sig_ref = (
            f"captured-sha256://{captured_hash}"
            if captured_hash
            else (
                signatory.digital_signature_url
                or (
                    f"sha256://{signatory.digital_signature_hash}"
                    if signatory.digital_signature_hash
                    else "certificate-digest"
                )
            )
        )

        # Supersede any prior signature rows on this unsigned draft before recording new authoritative sign-off
        prior_sigs = (
            (
                await db.execute(
                    select(ReportSignature).where(
                        ReportSignature.report_version_id == version.id,
                        ReportSignature.tenant_id == tenant_id,
                        ReportSignature.is_valid.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        for prev in prior_sigs:
            prev.is_valid = False

        signature = ReportSignature(
            tenant_id=tenant_id,
            report_version_id=version.id,
            signatory_id=signatory.id,
            signature_method=payload.capture_mode,
            signature_image_url=sig_ref[:500],
            signature_image_hash=sig_img_hash[:64],
            captured_signature_base64=captured_data_uri,
            document_hash_sha256=doc_hash,
            signature_digest=sig_digest,
            signing_remarks=payload.signing_remarks.strip() if payload.signing_remarks else None,
            verification_status="VERIFIED",
            verified_at=now,
            signed_by_user_id=user_id,
            signed_at=now,
            ip_address=ip_address[:50] if ip_address else None,
            user_agent=user_agent[:255] if user_agent else None,
            is_valid=True,
        )
        db.add(signature)

        version.status = "SIGNED"
        version.signed_by_user_id = user_id
        version.signed_at = now
        version.signatory_id = signatory.id
        report.status = "SIGNED"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_signature",
            entity_id=version.id,
            action="SIGN_REPORT_VERSION",
            tenant_id=tenant_id,
            changed_by_user_id=user_id,
            before_state={"report_id": str(report.id), "version_number": version.version_number},
            after_state={
                "signature_id": str(signature.id),
                "signatory_id": str(signatory.id),
                "capture_mode": payload.capture_mode,
                "document_hash_sha256": doc_hash,
                "signature_digest": sig_digest,
                "status": version.status,
            },
            change_reason=payload.signing_remarks or "Authorized signatory signed report version",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.flush()

        serialized = (await cls._serialize_signatures(db, tenant_id, [signature]))[0]
        return SignReportVersionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            status=version.status,
            pdf_file_key=version.pdf_file_key,
            pdf_hash_sha256=version.pdf_hash_sha256,
            signature=serialized,
        )

    @classmethod
    async def list_version_signatures(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        version_id: uuid.UUID,
    ) -> list[ReportSignatureRecordResponse]:
        await set_tenant_context(db, tenant_id)
        rows = list(
            (
                await db.execute(
                    select(ReportSignature)
                    .where(
                        ReportSignature.report_version_id == version_id,
                        ReportSignature.tenant_id == tenant_id,
                    )
                    .order_by(ReportSignature.signed_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return await cls._serialize_signatures(db, tenant_id, rows)

    @classmethod
    async def verify_version_signature(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        version_id: uuid.UUID,
    ) -> VerifyReportSignatureResponse:
        """Cryptographically verify document hash, signature digest, and current signatory authorization."""
        await set_tenant_context(db, tenant_id)
        version = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.id == version_id,
                    TestReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report version not found",
            )

        sig_rows = list(
            (
                await db.execute(
                    select(ReportSignature)
                    .where(
                        ReportSignature.report_version_id == version.id,
                        ReportSignature.tenant_id == tenant_id,
                    )
                    .order_by(ReportSignature.signed_at.desc())
                )
            )
            .scalars()
            .all()
        )
        signatures = await cls._serialize_signatures(db, tenant_id, sig_rows)
        computed_doc_hash = cls.compute_document_hash(
            version_id=version.id,
            html_content=version.html_content,
            pdf_hash_sha256=version.pdf_hash_sha256,
            data_snapshot_json=dict(version.data_snapshot_json or {}),
        )
        now = datetime.now(UTC)
        checks: list[SignatureVerificationCheckItem] = []

        active_sig_row = next((r for r in sig_rows if r.is_valid), None)
        if active_sig_row is None:
            checks.append(
                SignatureVerificationCheckItem(
                    name="signature_presence",
                    passed=False,
                    detail="No active digital signature record found for this report version",
                )
            )
            return VerifyReportSignatureResponse(
                version_id=version.id,
                report_id=version.report_id,
                version_number=version.version_number,
                is_valid=False,
                verification_status="UNSIGNED",
                computed_document_hash=computed_doc_hash,
                stored_document_hash=None,
                computed_signature_digest=None,
                stored_signature_digest=None,
                verified_at=now,
                checks=checks,
                signatures=signatures,
            )

        checks.append(
            SignatureVerificationCheckItem(
                name="signature_presence",
                passed=True,
                detail="Active digital signature record present",
            )
        )

        # Check document integrity hash (supports both L8.8 captured digests & legacy L8.5 auto-signatures)
        doc_match = active_sig_row.document_hash_sha256 is None or hmac.compare_digest(
            active_sig_row.document_hash_sha256, computed_doc_hash
        )
        checks.append(
            SignatureVerificationCheckItem(
                name="document_integrity_hash",
                passed=doc_match,
                detail=(
                    "Report HTML, PDF checksum, and data snapshot match signed document hash"
                    if doc_match
                    else "Rendered HTML, PDF hash, or snapshot was modified after signing"
                ),
            )
        )

        computed_digest: str | None = None
        digest_match = True
        if active_sig_row.signature_digest and active_sig_row.document_hash_sha256:
            computed_digest = cls.compute_signature_digest(
                version_id=version.id,
                signatory_id=active_sig_row.signatory_id,
                document_hash_sha256=computed_doc_hash,
                signed_at=active_sig_row.signed_at,
                signature_image_hash=active_sig_row.signature_image_hash,
            )
            digest_match = hmac.compare_digest(active_sig_row.signature_digest, computed_digest)
            checks.append(
                SignatureVerificationCheckItem(
                    name="cryptographic_digest",
                    passed=digest_match,
                    detail=(
                        "HMAC-SHA256 signature digest verified"
                        if digest_match
                        else "Cryptographic signature digest verification failed"
                    ),
                )
            )

        # Check signatory current authorization status (has signatory been revoked since signing?)
        signatory = await SignatoryService._require_tenant_signatory(
            db, tenant_id, active_sig_row.signatory_id
        )
        eff_status, is_auth_active = SignatoryService._effective_status(
            signatory, as_of=active_sig_row.signed_at.date()
        )
        signatory_not_revoked = signatory.status != "REVOKED" and signatory.revoked_at is None
        sig_ok = signatory_not_revoked and (is_auth_active or eff_status == "ACTIVE")
        checks.append(
            SignatureVerificationCheckItem(
                name="signatory_authorization",
                passed=sig_ok,
                detail=(
                    f"Signatory authorization status: {signatory.status}"
                    if sig_ok
                    else f"Signatory is {signatory.status} ({signatory.revoked_reason or 'authorization lapsed'})"
                ),
            )
        )

        if not (doc_match and digest_match):
            final_status = "HASH_MISMATCH"
            is_valid = False
        elif not signatory_not_revoked:
            final_status = "SIGNATORY_REVOKED"
            is_valid = False
        else:
            final_status = "VERIFIED"
            is_valid = True

        active_sig_row.verification_status = final_status
        active_sig_row.verified_at = now
        await db.flush()

        refreshed = await cls._serialize_signatures(db, tenant_id, sig_rows)
        return VerifyReportSignatureResponse(
            version_id=version.id,
            report_id=version.report_id,
            version_number=version.version_number,
            is_valid=is_valid,
            verification_status=final_status,
            computed_document_hash=computed_doc_hash,
            stored_document_hash=active_sig_row.document_hash_sha256,
            computed_signature_digest=computed_digest,
            stored_signature_digest=active_sig_row.signature_digest,
            verified_at=now,
            checks=checks,
            signatures=refreshed,
        )
