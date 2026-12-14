"""Business logic for L8.9 Report Final Approval & Release Workflow.

Implements:
- Configurable workflow states (workflow_state_definitions), rejection reasons (reason_catalogue),
  and tenant segregation policies (laboratory_operational_settings.custom_settings)
- Stage transitions:
  - DRAFT -> PENDING_SIGNATORY
  - SIGNED -> PENDING_RELEASE
  - SIGNED / PENDING_RELEASE -> RELEASED (immutable lock, cryptographic verification, SoD checks)
  - Pre-release -> REJECTED (locked with catalogue reason)
  - RELEASED -> WITHDRAWN (immutable recall history retained for auditors)
- Chronological workflow audit trail via ConfigurationAuditService
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    LaboratoryOperationalSettings,
)
from app.modules.customers.models import Customer
from app.modules.laboratories.models import Tenant
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.preview_signature_service import ReportPreviewSignatureService
from app.modules.reports.release_workflow_schemas import (
    ApproveAndReleaseReportRequest,
    RejectionReasonOption,
    RejectReportRequest,
    ReleaseQueueItemResponse,
    ReleaseQueueListResponse,
    ReleaseWorkflowMetadataResponse,
    ReportReleaseSegregationPolicy,
    ReportWorkflowHistoryResponse,
    ReportWorkflowTransitionResponse,
    SubmitForReleaseRequest,
    SubmitForSignatoryRequest,
    UpdateReleasePolicyRequest,
    WithdrawReportRequest,
    WorkflowAuditEventItem,
    WorkflowStateOption,
)
from app.modules.reports.signatory_schemas import ValidateSignatoryRequest
from app.modules.reports.signatory_service import SignatoryService
from app.modules.scheduling.models import JobCard, ReasonCatalogue, WorkflowStateDefinition
from app.modules.users.models import User

logger = logging.getLogger("app.reports.release")

_SEED_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "data"
    / "seeds"
    / "module8_release_workflow_config.json"
)


class ReportReleaseWorkflowService:
    """Orchestrates L8.9 approval queue, final release, rejection, and withdrawal."""

    @staticmethod
    def load_seed_config() -> dict[str, Any]:
        """Load L8.9 workflow seed configuration from module8_release_workflow_config.json."""
        if not _SEED_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Release workflow configuration seed file not found",
            )
        with open(_SEED_PATH, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data

    @classmethod
    async def _get_effective_policy(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        seed: dict[str, Any] | None = None,
    ) -> ReportReleaseSegregationPolicy:
        seed_data = seed or cls.load_seed_config()
        defaults = dict(seed_data.get("default_segregation_rules", {}))

        settings_row = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        overrides = (
            dict(settings_row.custom_settings.get("report_release_policy", {}))
            if settings_row and settings_row.custom_settings
            else {}
        )
        merged = {**defaults, **overrides}
        return ReportReleaseSegregationPolicy(**merged)

    @classmethod
    async def get_release_metadata_options(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> ReleaseWorkflowMetadataResponse:
        """Return dynamic TEST_REPORT states, rejection reasons, checklist items, and policy."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()

        # Merge platform starter + tenant-customized WorkflowStateDefinitions
        ws_rows = (
            (
                await db.execute(
                    select(WorkflowStateDefinition)
                    .where(
                        WorkflowStateDefinition.workflow_code == "TEST_REPORT",
                        (WorkflowStateDefinition.tenant_id == tenant_id)
                        | (WorkflowStateDefinition.tenant_id.is_(None)),
                    )
                    .order_by(
                        WorkflowStateDefinition.display_order.asc(),
                        WorkflowStateDefinition.tenant_id.nulls_first(),
                    )
                )
            )
            .scalars()
            .all()
        )
        states_map: dict[str, WorkflowStateOption] = {}
        for row in ws_rows:
            states_map[row.state_code] = WorkflowStateOption(
                state_code=row.state_code,
                display_name=row.display_name,
                display_order=row.display_order,
                color_code=row.color_code,
                is_terminal=row.is_terminal,
                locks_editing=row.locks_editing,
            )
        if not states_map:
            for item in seed.get("workflow_states", []):
                states_map[item["state_code"]] = WorkflowStateOption(**item)

        # Load REPORT_REJECTION reason catalogue
        rc_rows = (
            (
                await db.execute(
                    select(ReasonCatalogue)
                    .where(
                        ReasonCatalogue.category == "REPORT_REJECTION",
                        ReasonCatalogue.is_active.is_(True),
                        (ReasonCatalogue.tenant_id == tenant_id)
                        | (ReasonCatalogue.tenant_id.is_(None)),
                    )
                    .order_by(ReasonCatalogue.title.asc())
                )
            )
            .scalars()
            .all()
        )
        reasons_map: dict[str, RejectionReasonOption] = {}
        for r in rc_rows:
            reasons_map[r.code] = RejectionReasonOption(
                id=r.id,
                code=r.code,
                title=r.title,
                description=r.description,
                requires_explanation=r.requires_explanation,
            )
        if not reasons_map:
            for item in seed.get("rejection_reasons", []):
                reasons_map[item["code"]] = RejectionReasonOption(
                    code=item["code"],
                    title=item["title"],
                    description=item.get("description"),
                    requires_explanation=bool(item.get("requires_explanation", True)),
                )

        policy = await cls._get_effective_policy(db, tenant_id, seed=seed)
        return ReleaseWorkflowMetadataResponse(
            workflow_states=sorted(states_map.values(), key=lambda x: x.display_order),
            rejection_reasons=list(reasons_map.values()),
            release_checklist_items=seed.get("release_checklist_items", []),
            segregation_policy=policy,
        )

    @classmethod
    async def update_release_policy(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: UpdateReleasePolicyRequest,
    ) -> ReportReleaseSegregationPolicy:
        """Update tenant-specific report release segregation policy inside LaboratoryOperationalSettings."""
        await set_tenant_context(db, tenant_id)
        settings_row = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()

        if settings_row is None:
            tenant = (
                await db.execute(select(Tenant).where(Tenant.id == tenant_id))
            ).scalar_one_or_none()
            if tenant is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Laboratory tenant not found",
                )
            settings_row = LaboratoryOperationalSettings(
                tenant_id=tenant_id,
                laboratory_id=tenant.laboratory_id,
                custom_settings={},
            )
            db.add(settings_row)
            await db.flush()

        current = await cls._get_effective_policy(db, tenant_id)
        before_state = current.model_dump()

        updated_dict = dict(before_state)
        for field_name in (
            "require_releaser_distinct_from_generator",
            "require_releaser_distinct_from_signatory",
            "require_cryptographic_verification_before_release",
            "require_quality_invariants_before_release",
            "allow_direct_release_from_signed",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                updated_dict[field_name] = val

        custom = dict(settings_row.custom_settings or {})
        custom["report_release_policy"] = updated_dict
        settings_row.custom_settings = custom
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="report_release_policy",
            entity_id=settings_row.id,
            action="UPDATE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=updated_dict,
            change_reason=payload.change_reason or "Updated report release segregation policy",
        )
        await db.flush()
        return ReportReleaseSegregationPolicy(**updated_dict)

    @classmethod
    async def list_release_queue(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status_filter: str | None = None,
        pending_only: bool = False,
    ) -> ReleaseQueueListResponse:
        """List test reports with workflow stage, signatory, and signature verification status."""
        await set_tenant_context(db, tenant_id)

        all_reports = list(
            (
                await db.execute(
                    select(TestReport)
                    .where(TestReport.tenant_id == tenant_id)
                    .order_by(TestReport.updated_at.desc())
                )
            )
            .scalars()
            .all()
        )
        status_counts: dict[str, int] = {}
        for r in all_reports:
            status_counts[r.status] = status_counts.get(r.status, 0) + 1

        filtered = all_reports
        if status_filter:
            filtered = [r for r in filtered if r.status == status_filter]
        elif pending_only:
            filtered = [
                r
                for r in filtered
                if r.status in {"DRAFT", "PENDING_SIGNATORY", "SIGNED", "PENDING_RELEASE"}
            ]

        if not filtered:
            return ReleaseQueueListResponse(items=[], total=0, status_counts=status_counts)

        version_ids = [r.current_version_id for r in filtered if r.current_version_id is not None]
        version_map: dict[uuid.UUID, TestReportVersion] = {}
        if version_ids:
            v_rows = (
                (
                    await db.execute(
                        select(TestReportVersion).where(
                            TestReportVersion.tenant_id == tenant_id,
                            TestReportVersion.id.in_(version_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            version_map = {v.id: v for v in v_rows}

        sig_map: dict[uuid.UUID, ReportSignature] = {}
        if version_ids:
            s_rows = (
                (
                    await db.execute(
                        select(ReportSignature)
                        .where(
                            ReportSignature.tenant_id == tenant_id,
                            ReportSignature.report_version_id.in_(version_ids),
                            ReportSignature.is_valid.is_(True),
                        )
                        .order_by(ReportSignature.signed_at.desc())
                    )
                )
                .scalars()
                .all()
            )
            for sr in s_rows:
                sig_map.setdefault(sr.report_version_id, sr)

        jc_ids = list({r.job_card_id for r in filtered})
        jc_map = {
            jc.id: jc.job_card_number
            for jc in (await db.execute(select(JobCard).where(JobCard.id.in_(jc_ids))))
            .scalars()
            .all()
        }

        cust_ids = [r.customer_id for r in filtered if r.customer_id is not None]
        cust_map: dict[uuid.UUID, str] = {}
        if cust_ids:
            cust_map = {
                c.id: c.name
                for c in (await db.execute(select(Customer).where(Customer.id.in_(cust_ids))))
                .scalars()
                .all()
            }

        auth_sig_ids = list(
            {v.signatory_id for v in version_map.values() if v.signatory_id is not None}
        )
        auth_sig_map: dict[uuid.UUID, AuthorizedSignatory] = {}
        emp_map: dict[uuid.UUID, tuple[str, str]] = {}
        if auth_sig_ids:
            auth_sig_map = {
                a.id: a
                for a in (
                    await db.execute(
                        select(AuthorizedSignatory).where(AuthorizedSignatory.id.in_(auth_sig_ids))
                    )
                )
                .scalars()
                .all()
            }
            emp_ids = list({a.employee_id for a in auth_sig_map.values()})
            emp_map = await SignatoryService._get_employee_info_map(db, tenant_id, emp_ids)

        items: list[ReleaseQueueItemResponse] = []
        for r in filtered:
            ver = version_map.get(r.current_version_id) if r.current_version_id else None
            rep_sig = sig_map.get(ver.id) if ver else None
            auth_sig = auth_sig_map.get(ver.signatory_id) if ver and ver.signatory_id else None
            sig_name = emp_map.get(auth_sig.employee_id, (None, None))[0] if auth_sig else None

            items.append(
                ReleaseQueueItemResponse(
                    report_id=r.id,
                    current_version_id=r.current_version_id,
                    current_version_number=ver.version_number if ver else None,
                    ulr_number=r.ulr_number,
                    report_number=r.report_number,
                    job_card_id=r.job_card_id,
                    job_card_number=jc_map.get(r.job_card_id),
                    customer_id=r.customer_id,
                    customer_name=cust_map.get(r.customer_id) if r.customer_id else None,
                    status=r.status,
                    quality_invariants_validated=ver.quality_invariants_validated if ver else False,
                    verification_status=rep_sig.verification_status if rep_sig else "UNSIGNED",
                    signatory_name=sig_name,
                    generated_at=r.generated_at,
                    submitted_for_signatory_at=r.submitted_for_signatory_at,
                    signed_at=ver.signed_at if ver else None,
                    submitted_for_release_at=r.submitted_for_release_at,
                    released_at=r.released_at,
                    rejected_at=r.rejected_at,
                    rejection_reason=r.rejection_reason,
                    withdrawn_at=r.withdrawn_at,
                    withdrawal_reason=r.withdrawal_reason,
                )
            )

        return ReleaseQueueListResponse(
            items=items,
            total=len(items),
            status_counts=status_counts,
        )

    @classmethod
    async def _load_report_and_current_version(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
    ) -> tuple[TestReport, TestReportVersion]:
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
        if report.current_version_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Test report has no active version",
            )
        version = (
            await db.execute(
                select(TestReportVersion).where(
                    TestReportVersion.id == report.current_version_id,
                    TestReportVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Current report version not found",
            )
        return report, version

    @classmethod
    async def submit_for_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: SubmitForSignatoryRequest,
    ) -> ReportWorkflowTransitionResponse:
        """Move report from DRAFT to PENDING_SIGNATORY."""
        await set_tenant_context(db, tenant_id)
        report, version = await cls._load_report_and_current_version(db, tenant_id, report_id)

        if version.is_locked or version.status != "DRAFT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only DRAFT reports can be submitted for signatory review (current: '{version.status}')",
            )

        if payload.signatory_id is not None:
            validation = await SignatoryService.validate_signatory(
                db=db,
                tenant_id=tenant_id,
                signatory_id=payload.signatory_id,
                payload=ValidateSignatoryRequest(template_id=version.template_id),
            )
            if not validation.is_valid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Selected signatory is ineligible: {'; '.join(validation.reasons)}",
                )
            version.signatory_id = payload.signatory_id

        now = datetime.now(UTC)
        before_status = version.status
        version.status = "PENDING_SIGNATORY"
        report.status = "PENDING_SIGNATORY"
        report.submitted_for_signatory_at = now
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_workflow",
            entity_id=report.id,
            action="SUBMIT_FOR_SIGNATORY",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"status": before_status, "version_number": version.version_number},
            after_state={
                "status": version.status,
                "version_number": version.version_number,
                "signatory_id": str(version.signatory_id) if version.signatory_id else None,
            },
            change_reason=payload.remarks or "Submitted report for authorized signatory review",
        )
        await db.flush()

        # L8.12: Notify Authorized Signatories that report awaits signature
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_SUBMITTED_FOR_SIGNATORY",
                title=f"Report Ready for Signature ({report.ulr_number})",
                message=f"Test Report {report.report_number} ({report.ulr_number}) awaits authorized signature.",
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                action_url="/lab/reports/release-queue",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal workflow notification error: %s", exc)

        return ReportWorkflowTransitionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            action_by_user_id=actor_user_id,
            action_at=now,
            remarks=payload.remarks,
        )

    @classmethod
    async def submit_for_release(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: SubmitForReleaseRequest,
    ) -> ReportWorkflowTransitionResponse:
        """Move SIGNED report to PENDING_RELEASE after cryptographic signature check."""
        await set_tenant_context(db, tenant_id)
        report, version = await cls._load_report_and_current_version(db, tenant_id, report_id)

        if version.is_locked or version.status != "SIGNED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only SIGNED reports can be submitted for final release (current: '{version.status}')",
            )

        policy = await cls._get_effective_policy(db, tenant_id)
        verification_status: str | None = None
        if policy.require_cryptographic_verification_before_release:
            ver_res = await ReportPreviewSignatureService.verify_version_signature(
                db=db,
                tenant_id=tenant_id,
                version_id=version.id,
            )
            verification_status = ver_res.verification_status
            if not ver_res.is_valid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Signature verification failed ({ver_res.verification_status}); cannot queue for release",
                )

        now = datetime.now(UTC)
        before_status = version.status
        version.status = "PENDING_RELEASE"
        report.status = "PENDING_RELEASE"
        report.submitted_for_release_at = now
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_workflow",
            entity_id=report.id,
            action="SUBMIT_FOR_RELEASE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"status": before_status, "version_number": version.version_number},
            after_state={
                "status": version.status,
                "version_number": version.version_number,
                "verification_status": verification_status,
            },
            change_reason=payload.remarks or "Submitted signed report for final release approval",
        )
        await db.flush()

        # L8.12: Notify Lab Director / Quality Manager for final release approval
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_SUBMITTED_FOR_RELEASE",
                title=f"Report Queued for Final Release ({report.ulr_number})",
                message=f"Signed report {report.report_number} ({report.ulr_number}) awaits final release authorization.",
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                action_url="/lab/reports/release-queue",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal workflow notification error: %s", exc)

        return ReportWorkflowTransitionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            verification_status=verification_status,
            action_by_user_id=actor_user_id,
            action_at=now,
            remarks=payload.remarks,
        )

    @classmethod
    async def approve_and_release(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: ApproveAndReleaseReportRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ReportWorkflowTransitionResponse:
        """Final release approval locking version immutably with SoD and cryptographic checks."""
        await set_tenant_context(db, tenant_id)
        seed = cls.load_seed_config()
        policy = await cls._get_effective_policy(db, tenant_id, seed=seed)
        report, version = await cls._load_report_and_current_version(db, tenant_id, report_id)

        if version.is_locked or version.status in {"RELEASED", "REJECTED", "WITHDRAWN"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot release report in locked/terminal state '{version.status}'",
            )

        allowed_pre_states = (
            {"PENDING_RELEASE", "SIGNED"}
            if policy.allow_direct_release_from_signed
            else {"PENDING_RELEASE"}
        )
        if version.status not in allowed_pre_states:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot release report from status '{version.status}'. "
                    f"Allowed prior states: {sorted(allowed_pre_states)}"
                ),
            )

        if (
            policy.require_quality_invariants_before_release
            and not version.quality_invariants_validated
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot release report: mandatory quality invariants did not pass",
            )

        # Segregation of duties checks (Lab Admin retains full override for solo E2E runs)
        from app.modules.access_control.dependencies import is_tenant_lab_admin

        is_lab_admin = await is_tenant_lab_admin(db, tenant_id, actor_user_id)
        if (
            not is_lab_admin
            and policy.require_releaser_distinct_from_generator
            and version.generated_by_user_id
            and version.generated_by_user_id == actor_user_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Segregation of duties violation: report generator cannot release the report",
            )

        if (
            not is_lab_admin
            and policy.require_releaser_distinct_from_signatory
            and version.signed_by_user_id
            and version.signed_by_user_id == actor_user_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Segregation of duties violation: report signatory cannot approve final release",
            )

        # Cryptographic signature verification gate
        verification_status: str | None = None
        if policy.require_cryptographic_verification_before_release:
            ver_res = await ReportPreviewSignatureService.verify_version_signature(
                db=db,
                tenant_id=tenant_id,
                version_id=version.id,
            )
            verification_status = ver_res.verification_status
            if not ver_res.is_valid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot release report: cryptographic signature status is '{ver_res.verification_status}'",
                )

        # Checklist validation if confirmations supplied
        required_codes = [
            item["code"]
            for item in seed.get("release_checklist_items", [])
            if item.get("is_required", False)
        ]
        if payload.checklist_confirmations:
            unconfirmed = [
                code
                for code in required_codes
                if payload.checklist_confirmations.get(code) is not True
            ]
            if unconfirmed:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"All required release checklist items must be confirmed: {unconfirmed}",
                )

        now = datetime.now(UTC)
        before_status = version.status
        version.status = "RELEASED"
        version.is_locked = True
        version.released_by_user_id = actor_user_id
        version.released_at = now
        version.release_remarks = (
            payload.release_remarks.strip() if payload.release_remarks else None
        )
        version.release_checklist_json = dict(payload.checklist_confirmations)

        report.status = "RELEASED"
        report.released_by_user_id = actor_user_id
        report.released_at = now
        if version.previous_version_id is not None:
            prev_ver = (
                await db.execute(
                    select(TestReportVersion).where(
                        TestReportVersion.id == version.previous_version_id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if prev_ver is not None:
                prev_ver.is_superseded = True
                prev_ver.superseded_by_version_id = version.id
                prev_ver.superseded_at = prev_ver.superseded_at or now
                if prev_ver.status == "RELEASED":
                    prev_ver.status = "SUPERSEDED"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_workflow",
            entity_id=report.id,
            action="RELEASE_REPORT",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"status": before_status, "version_number": version.version_number},
            after_state={
                "status": "RELEASED",
                "version_number": version.version_number,
                "is_locked": True,
                "verification_status": verification_status,
                "checklist_confirmations": version.release_checklist_json,
            },
            change_reason=payload.release_remarks or "Final report approval and release executed",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.flush()

        # L8.11: Trigger non-fatal automatic Customer Portal & Email notification on release
        try:
            from app.modules.reports.portal_report_service import ReportPortalDeliveryService

            await ReportPortalDeliveryService.notify_customer_on_release(
                db=db,
                tenant_id=tenant_id,
                report_id=report.id,
                actor_user_id=actor_user_id,
            )
            await db.flush()
        except Exception as exc:  # pragma: no cover - release succeeds even if notification fails
            import logging

            logging.getLogger("app.reports.release").warning(
                "Non-fatal customer release notification error for report %s: %s",
                report.id,
                exc,
            )

        # L8.12: Internal staff notification & auto-resolution of open escalations on release
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_RELEASED",
                title=f"Official Report Released ({report.ulr_number})",
                message=f"Report {report.report_number} ({report.ulr_number}) was officially released and published.",
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                action_url="/lab/reports/register",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal workflow notification error: %s", exc)

        # L9: Trigger automated billing if tenant trigger_mode is ON_REPORT_RELEASED
        try:
            from app.modules.billing.invoice_service import InvoiceService
            from app.modules.scheduling.models import JobCardItem, TestRecord

            inw_ids = list(
                (
                    await db.scalars(
                        select(TestRecord.inward_entry_id)
                        .join(JobCardItem, JobCardItem.test_record_id == TestRecord.id)
                        .where(
                            JobCardItem.job_card_id == report.job_card_id,
                            TestRecord.tenant_id == tenant_id,
                        )
                        .distinct()
                    )
                ).all()
            )
            for inw_id in inw_ids:
                if inw_id:
                    async with db.begin_nested():
                        await InvoiceService.auto_assemble_for_trigger(
                            db,
                            tenant_id,
                            actor_user_id,
                            trigger_stage="ON_REPORT_RELEASED",
                            inward_entry_id=inw_id,
                        )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal automated billing trigger error: %s", exc)

        return ReportWorkflowTransitionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            verification_status=verification_status,
            action_by_user_id=actor_user_id,
            action_at=now,
            remarks=version.release_remarks,
        )

    @classmethod
    async def reject_report(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: RejectReportRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ReportWorkflowTransitionResponse:
        """Reject a non-released report prior to release with mandatory justification."""
        await set_tenant_context(db, tenant_id)
        report, version = await cls._load_report_and_current_version(db, tenant_id, report_id)

        if version.is_locked or version.status in {"RELEASED", "REJECTED", "WITHDRAWN"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot reject report in state '{version.status}' (released reports must use withdrawal)",
            )

        resolved_code: str | None = payload.reason_code
        resolved_title: str | None = None
        requires_expl = True

        if payload.reason_id is not None:
            rc = (
                await db.execute(
                    select(ReasonCatalogue).where(
                        ReasonCatalogue.id == payload.reason_id,
                        (ReasonCatalogue.tenant_id == tenant_id)
                        | (ReasonCatalogue.tenant_id.is_(None)),
                    )
                )
            ).scalar_one_or_none()
            if rc is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Rejection reason not found in catalogue",
                )
            resolved_code = rc.code
            resolved_title = rc.title
            requires_expl = rc.requires_explanation
        elif payload.reason_code:
            rc = (
                await db.execute(
                    select(ReasonCatalogue).where(
                        ReasonCatalogue.code == payload.reason_code,
                        ReasonCatalogue.category == "REPORT_REJECTION",
                        (ReasonCatalogue.tenant_id == tenant_id)
                        | (ReasonCatalogue.tenant_id.is_(None)),
                    )
                )
            ).scalar_one_or_none()
            if rc is not None:
                resolved_title = rc.title
                requires_expl = rc.requires_explanation

        reason_body = (payload.reason_text or "").strip()
        if not resolved_code and len(reason_body) < 3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Rejection requires either a catalogue reason or descriptive explanation",
            )
        if requires_expl and not reason_body and resolved_title:
            reason_body = resolved_title
        final_reason = (
            f"{resolved_title}: {reason_body}"
            if resolved_title and reason_body and resolved_title != reason_body
            else (reason_body or resolved_title or "Rejected prior to release")
        )

        now = datetime.now(UTC)
        before_status = version.status
        version.status = "REJECTED"
        version.is_locked = True
        version.rejected_by_user_id = actor_user_id
        version.rejected_at = now
        version.rejection_reason_code = resolved_code
        version.rejection_reason = final_reason

        report.status = "REJECTED"
        report.rejected_by_user_id = actor_user_id
        report.rejected_at = now
        report.rejection_reason = final_reason
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_workflow",
            entity_id=report.id,
            action="REJECT_REPORT",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"status": before_status, "version_number": version.version_number},
            after_state={
                "status": "REJECTED",
                "version_number": version.version_number,
                "reason_code": resolved_code,
                "rejection_reason": final_reason,
            },
            change_reason=final_reason,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.flush()

        # L8.12: Notify report author on rejection prior to release
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            target_ids = [report.generated_by_user_id] if report.generated_by_user_id else None
            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_REJECTED",
                title=f"Report Rejected ({report.ulr_number})",
                message=f"Report {report.report_number} ({report.ulr_number}) was rejected: {final_reason}",
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                recipient_user_ids=target_ids,
                action_url="/lab/reports/release-queue",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal workflow notification error: %s", exc)

        return ReportWorkflowTransitionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            action_by_user_id=actor_user_id,
            action_at=now,
            remarks=final_reason,
        )

    @classmethod
    async def withdraw_report(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: WithdrawReportRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ReportWorkflowTransitionResponse:
        """Recall/withdraw a RELEASED report while retaining immutable PDF and history for auditors."""
        await set_tenant_context(db, tenant_id)
        report, version = await cls._load_report_and_current_version(db, tenant_id, report_id)

        if report.status != "RELEASED" or version.status != "RELEASED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only RELEASED reports can be withdrawn (current: '{report.status}')",
            )

        now = datetime.now(UTC)
        reason = payload.withdrawal_reason.strip()
        version.status = "WITHDRAWN"
        version.is_locked = True
        report.status = "WITHDRAWN"
        report.withdrawn_by_user_id = actor_user_id
        report.withdrawn_at = now
        report.withdrawal_reason = reason
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="test_report_workflow",
            entity_id=report.id,
            action="WITHDRAW_REPORT",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"status": "RELEASED", "version_number": version.version_number},
            after_state={
                "status": "WITHDRAWN",
                "version_number": version.version_number,
                "withdrawal_reason": reason,
            },
            change_reason=reason,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.flush()

        # L8.12: Critical notification on formal report recall/withdrawal
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="REPORT_WITHDRAWN",
                title=f"Report Formally Withdrawn ({report.ulr_number})",
                message=f"Report {report.report_number} ({report.ulr_number}) was recalled: {reason}",
                entity_type="TEST_REPORT",
                entity_id=report.id,
                entity_reference=report.ulr_number,
                action_url="/lab/reports/register",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal workflow notification error: %s", exc)

        return ReportWorkflowTransitionResponse(
            report_id=report.id,
            version_id=version.id,
            version_number=version.version_number,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=version.status,
            is_locked=version.is_locked,
            action_by_user_id=actor_user_id,
            action_at=now,
            remarks=reason,
        )

    @classmethod
    async def get_workflow_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
    ) -> ReportWorkflowHistoryResponse:
        """Retrieve complete chronological workflow & signature audit trail for a report."""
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

        version_ids = list(
            (
                await db.execute(
                    select(TestReportVersion.id).where(
                        TestReportVersion.report_id == report.id,
                        TestReportVersion.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        entity_ids = [report.id, *version_ids]

        logs = list(
            (
                await db.execute(
                    select(ConfigurationAuditLog)
                    .where(
                        ConfigurationAuditLog.tenant_id == tenant_id,
                        ConfigurationAuditLog.entity_id.in_(entity_ids),
                    )
                    .order_by(ConfigurationAuditLog.created_at.asc())
                )
            )
            .scalars()
            .all()
        )

        actor_ids = [entry.changed_by_user_id for entry in logs if entry.changed_by_user_id]
        email_map: dict[uuid.UUID, str] = {}
        if actor_ids:
            email_map = {
                u.id: u.email
                for u in (await db.execute(select(User).where(User.id.in_(actor_ids))))
                .scalars()
                .all()
            }

        events = [
            WorkflowAuditEventItem(
                id=entry.id,
                entity_type=entry.entity_type,
                action=entry.action,
                changed_by_user_id=entry.changed_by_user_id,
                actor_email=email_map.get(entry.changed_by_user_id)
                if entry.changed_by_user_id
                else None,
                change_reason=entry.change_reason,
                before_state=entry.before_state,
                after_state=entry.after_state,
                created_at=entry.created_at,
            )
            for entry in logs
        ]

        return ReportWorkflowHistoryResponse(
            report_id=report.id,
            ulr_number=report.ulr_number,
            report_number=report.report_number,
            status=report.status,
            versions_count=len(version_ids),
            audit_events=events,
        )
