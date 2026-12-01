"""Service layer for L8.13 ISO/IEC 17025 Audit Trail Aggregation & Tamper-Evident Export.

Aggregates end-to-end sample-to-certificate lineage for any TestReport across:
- InwardStatusHistory & InwardAcceptanceRecord
- TestEquipmentUsage, TestDeviationRecord, DatasheetRecord / Versions, DatasheetSubmissionHistory
- FormulaApproval & TestingAuditLog
- TestReportVersion, ReportSignature & ConfigurationAuditLog
- ReportDeliveryLog, EmailLog, CustomerActivityLog & EscalationLog

Computes a cumulative SHA-256 cryptographic hash chain across every chronological event
and exports verifiable JSON and CSV compliance dossiers.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.models import ConfigurationAuditLog, LaboratoryOperationalSettings
from app.modules.customers.models import Customer, CustomerActivityLog
from app.modules.formulas.models import FormulaApproval
from app.modules.inward.models import (
    InwardAcceptanceRecord,
    InwardEntry,
    InwardStatusHistory,
    Sample,
)
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.notifications.models import EscalationLog
from app.modules.reports.audit_schemas import (
    AuditDatasheetTraceRecord,
    AuditDeliveryTraceRecord,
    AuditDeviationTraceRecord,
    AuditEquipmentTraceRecord,
    AuditExportMetadataOptionsResponse,
    AuditOptionItem,
    AuditSignatureRecord,
    AuditTimelineEvent,
    AuditVersionRecord,
    ReportAuditTrailResponse,
)
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportDeliveryLog,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.scheduling.models import JobCard, JobCardItem
from app.modules.testing_execution.models import (
    DatasheetRecord,
    DatasheetRecordVersion,
    DatasheetSubmissionHistory,
    TestDeviationRecord,
    TestEquipmentUsage,
    TestExecution,
    TestingAuditLog,
)
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

AUDIT_EXPORT_SEED_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "seeds" / "module8_audit_export_config.json"
)
GENESIS_HASH = "0" * 64


@lru_cache(maxsize=1)
def _load_audit_export_config() -> dict[str, Any]:
    with AUDIT_EXPORT_SEED_PATH.open("r", encoding="utf-8") as fh:
        return dict(json.load(fh))


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compute_event_hash(
    *,
    sequence: int,
    prev_event_hash: str,
    timestamp: datetime,
    category: str,
    source_table: str,
    action: str,
    entity_type: str,
    entity_id: str | None,
    actor_user_id: str | None,
    summary: str,
    details: dict[str, Any],
) -> str:
    """Compute deterministic SHA-256 link in the audit event hash chain."""
    envelope = {
        "sequence": sequence,
        "prev_event_hash": prev_event_hash,
        "timestamp": timestamp.astimezone(UTC).isoformat(),
        "category": category,
        "source_table": source_table,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "actor_user_id": actor_user_id,
        "summary": summary,
        "details": details,
    }
    return hashlib.sha256(_canonical_json(envelope).encode("utf-8")).hexdigest()


def compute_bundle_sha256(
    *,
    report_id: uuid.UUID,
    tenant_id: uuid.UUID,
    ulr_number: str,
    tail_event_hash: str,
    total_events: int,
    version_hashes: list[str],
    signature_digests: list[str],
) -> str:
    """Compute overall SHA-256 integrity seal for an exported compliance dossier."""
    seal_input = {
        "report_id": str(report_id),
        "tenant_id": str(tenant_id),
        "ulr_number": ulr_number,
        "tail_event_hash": tail_event_hash,
        "total_events": total_events,
        "version_hashes": version_hashes,
        "signature_digests": signature_digests,
    }
    return hashlib.sha256(_canonical_json(seal_input).encode("utf-8")).hexdigest()


class ReportAuditService:
    """ISO/IEC 17025 Audit Trail Aggregator & Verifiable Compliance Exporter."""

    @classmethod
    def get_metadata_options(cls) -> AuditExportMetadataOptionsResponse:
        cfg = _load_audit_export_config()
        return AuditExportMetadataOptionsResponse(
            export_formats=[AuditOptionItem(**item) for item in cfg.get("export_formats", [])],
            audit_source_categories=[
                AuditOptionItem(**item) for item in cfg.get("audit_source_categories", [])
            ],
            hash_chain_algorithm=str(cfg.get("hash_chain_algorithm", "SHA-256")),
            include_data_snapshots_in_json=bool(cfg.get("include_data_snapshots_in_json", True)),
            include_equipment_and_deviations=bool(
                cfg.get("include_equipment_and_deviations", True)
            ),
        )

    @staticmethod
    def verify_dossier_integrity(dossier: ReportAuditTrailResponse) -> bool:
        """Independently re-compute every link of the hash chain and final bundle seal."""
        prev_hash = GENESIS_HASH
        for idx, ev in enumerate(dossier.timeline, start=1):
            if ev.sequence != idx or ev.prev_event_hash != prev_hash:
                return False
            expected_hash = compute_event_hash(
                sequence=ev.sequence,
                prev_event_hash=ev.prev_event_hash,
                timestamp=ev.timestamp,
                category=ev.category,
                source_table=ev.source_table,
                action=ev.action,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                actor_user_id=ev.actor_user_id,
                summary=ev.summary,
                details=ev.details,
            )
            if expected_hash != ev.event_hash:
                return False
            prev_hash = ev.event_hash

        if prev_hash != dossier.tail_event_hash:
            return False

        expected_bundle = compute_bundle_sha256(
            report_id=dossier.report_id,
            tenant_id=dossier.tenant_id,
            ulr_number=dossier.ulr_number,
            tail_event_hash=dossier.tail_event_hash,
            total_events=len(dossier.timeline),
            version_hashes=[v.pdf_hash_sha256 or "" for v in dossier.versions],
            signature_digests=[
                s.signature_digest or s.signature_image_hash for s in dossier.signatures
            ],
        )
        return expected_bundle == dossier.bundle_sha256

    @classmethod
    async def _load_actor_directory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_ids: set[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[str, str]]:
        if not user_ids:
            return {}
        rows = (
            await db.execute(
                select(User.id, User.email, EmployeeProfile.full_name)
                .outerjoin(
                    UserTenantMembership,
                    (UserTenantMembership.user_id == User.id)
                    & (UserTenantMembership.tenant_id == tenant_id),
                )
                .outerjoin(
                    EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id
                )
                .where(User.id.in_(list(user_ids)))
            )
        ).all()
        return {uid: (full_name or email, email) for uid, email, full_name in rows}

    @classmethod
    async def build_report_audit_trail(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        include_snapshots: bool = False,
        category_filter: str | None = None,
    ) -> ReportAuditTrailResponse:
        await set_tenant_context(db, tenant_id)

        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.tenant_id == tenant_id,
                    TestReport.id == report_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise NotFoundError(f"TestReport {report_id} not found")

        lab = (
            await db.execute(
                select(Laboratory)
                .join(Tenant, Tenant.laboratory_id == Laboratory.id)
                .where(Tenant.id == tenant_id)
            )
        ).scalar_one_or_none()
        op_settings = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        customer = (
            (
                await db.execute(
                    select(Customer).where(
                        Customer.tenant_id == tenant_id,
                        Customer.id == report.customer_id,
                    )
                )
            ).scalar_one_or_none()
            if report.customer_id
            else None
        )
        job_card = (
            await db.execute(
                select(JobCard).where(
                    JobCard.tenant_id == tenant_id,
                    JobCard.id == report.job_card_id,
                )
            )
        ).scalar_one_or_none()

        jc_items = list(
            (
                await db.execute(
                    select(JobCardItem).where(
                        JobCardItem.tenant_id == tenant_id,
                        JobCardItem.job_card_id == report.job_card_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        sample_ids = list({item.sample_id for item in jc_items if item.sample_id})
        samples = (
            list(
                (
                    await db.execute(
                        select(Sample).where(
                            Sample.tenant_id == tenant_id,
                            Sample.id.in_(sample_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if sample_ids
            else []
        )
        inward_ids = list({s.inward_entry_id for s in samples if s.inward_entry_id})
        inward_entries = (
            list(
                (
                    await db.execute(
                        select(InwardEntry).where(
                            InwardEntry.tenant_id == tenant_id,
                            InwardEntry.id.in_(inward_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if inward_ids
            else []
        )

        # Inward lifecycle audit rows
        inward_histories = (
            list(
                (
                    await db.execute(
                        select(InwardStatusHistory).where(
                            InwardStatusHistory.tenant_id == tenant_id,
                            InwardStatusHistory.inward_entry_id.in_(inward_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if inward_ids
            else []
        )
        inward_acceptances = (
            list(
                (
                    await db.execute(
                        select(InwardAcceptanceRecord).where(
                            InwardAcceptanceRecord.tenant_id == tenant_id,
                            InwardAcceptanceRecord.inward_entry_id.in_(inward_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if inward_ids
            else []
        )

        # Executions, Datasheets, Equipment, Deviations & Approvals
        executions = list(
            (
                await db.execute(
                    select(TestExecution).where(
                        TestExecution.tenant_id == tenant_id,
                        TestExecution.job_card_id == report.job_card_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        exec_ids = [e.id for e in executions]
        datasheets = (
            list(
                (
                    await db.execute(
                        select(DatasheetRecord).where(
                            DatasheetRecord.tenant_id == tenant_id,
                            DatasheetRecord.execution_id.in_(exec_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if exec_ids
            else []
        )
        ds_ids = [d.id for d in datasheets]
        ds_versions = (
            list(
                (
                    await db.execute(
                        select(DatasheetRecordVersion)
                        .where(
                            DatasheetRecordVersion.tenant_id == tenant_id,
                            DatasheetRecordVersion.datasheet_record_id.in_(ds_ids),
                        )
                        .order_by(DatasheetRecordVersion.version_number.asc())
                    )
                )
                .scalars()
                .all()
            )
            if ds_ids
            else []
        )
        ds_history = (
            list(
                (
                    await db.execute(
                        select(DatasheetSubmissionHistory).where(
                            DatasheetSubmissionHistory.tenant_id == tenant_id,
                            DatasheetSubmissionHistory.datasheet_record_id.in_(ds_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if ds_ids
            else []
        )
        formula_approvals = (
            list(
                (
                    await db.execute(
                        select(FormulaApproval).where(
                            FormulaApproval.tenant_id == tenant_id,
                            FormulaApproval.datasheet_record_id.in_(ds_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if ds_ids
            else []
        )
        equipment_usages = (
            list(
                (
                    await db.execute(
                        select(TestEquipmentUsage).where(
                            TestEquipmentUsage.tenant_id == tenant_id,
                            TestEquipmentUsage.execution_id.in_(exec_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if exec_ids
            else []
        )
        deviations = (
            list(
                (
                    await db.execute(
                        select(TestDeviationRecord).where(
                            TestDeviationRecord.tenant_id == tenant_id,
                            TestDeviationRecord.execution_id.in_(exec_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if exec_ids
            else []
        )

        target_entity_ids = [report.id, *exec_ids, *ds_ids]
        testing_audit_logs = list(
            (
                await db.execute(
                    select(TestingAuditLog).where(
                        TestingAuditLog.tenant_id == tenant_id,
                        TestingAuditLog.entity_id.in_(target_entity_ids),
                    )
                )
            )
            .scalars()
            .all()
        )

        # Report versions, signatures, config audit logs
        versions = list(
            (
                await db.execute(
                    select(TestReportVersion)
                    .where(
                        TestReportVersion.tenant_id == tenant_id,
                        TestReportVersion.report_id == report.id,
                    )
                    .order_by(TestReportVersion.version_number.asc())
                )
            )
            .scalars()
            .all()
        )
        version_ids = [v.id for v in versions]
        signatures = (
            list(
                (
                    await db.execute(
                        select(ReportSignature, AuthorizedSignatory)
                        .join(
                            AuthorizedSignatory,
                            ReportSignature.signatory_id == AuthorizedSignatory.id,
                        )
                        .where(
                            ReportSignature.tenant_id == tenant_id,
                            ReportSignature.report_version_id.in_(version_ids),
                        )
                        .order_by(ReportSignature.signed_at.asc())
                    )
                ).all()
            )
            if version_ids
            else []
        )
        config_audits = list(
            (
                await db.execute(
                    select(ConfigurationAuditLog).where(
                        ConfigurationAuditLog.tenant_id == tenant_id,
                        ConfigurationAuditLog.entity_id == report.id,
                    )
                )
            )
            .scalars()
            .all()
        )

        # Deliveries, emails, customer portal activity, and SLA escalations
        deliveries = list(
            (
                await db.execute(
                    select(ReportDeliveryLog)
                    .where(
                        ReportDeliveryLog.tenant_id == tenant_id,
                        ReportDeliveryLog.report_id == report.id,
                    )
                    .order_by(ReportDeliveryLog.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        email_ids = [d.email_log_id for d in deliveries if d.email_log_id]
        email_logs = (
            list(
                (
                    await db.execute(
                        select(EmailLog).where(
                            EmailLog.tenant_id == tenant_id,
                            EmailLog.id.in_(email_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if email_ids
            else []
        )
        cust_activities = (
            [
                act
                for act in (
                    await db.execute(
                        select(CustomerActivityLog).where(
                            CustomerActivityLog.tenant_id == tenant_id,
                            CustomerActivityLog.customer_id == report.customer_id,
                        )
                    )
                )
                .scalars()
                .all()
                if isinstance(act.details, dict) and act.details.get("report_id") == str(report.id)
            ]
            if report.customer_id
            else []
        )
        escalations = list(
            (
                await db.execute(
                    select(EscalationLog).where(
                        EscalationLog.tenant_id == tenant_id,
                        EscalationLog.entity_id.in_([report.id, *ds_ids]),
                    )
                )
            )
            .scalars()
            .all()
        )

        # Gather all actor user UUIDs for human-readable attribution
        actor_ids: set[uuid.UUID] = set()
        for h in inward_histories:
            if h.changed_by_id:
                actor_ids.add(h.changed_by_id)
        for acc in inward_acceptances:
            if acc.reviewed_by_id:
                actor_ids.add(acc.reviewed_by_id)
        for dsh in ds_history:
            if dsh.action_by_user_id:
                actor_ids.add(dsh.action_by_user_id)
        for fa in formula_approvals:
            if fa.action_by_user_id:
                actor_ids.add(fa.action_by_user_id)
        for tal in testing_audit_logs:
            if tal.performed_by_user_id:
                actor_ids.add(tal.performed_by_user_id)
        for ver in versions:
            if ver.generated_by_user_id:
                actor_ids.add(ver.generated_by_user_id)
            if ver.released_by_user_id:
                actor_ids.add(ver.released_by_user_id)
        for sig, auth_sig in signatures:
            if sig.signed_by_user_id:
                actor_ids.add(sig.signed_by_user_id)
            if auth_sig.employee_id:
                actor_ids.add(auth_sig.employee_id)
        for cfg_row in config_audits:
            if cfg_row.changed_by_user_id:
                actor_ids.add(cfg_row.changed_by_user_id)
        for dl in deliveries:
            if dl.sent_by_user_id:
                actor_ids.add(dl.sent_by_user_id)
        for esc in escalations:
            if esc.escalated_to_user_id:
                actor_ids.add(esc.escalated_to_user_id)
            if esc.triggered_by_user_id:
                actor_ids.add(esc.triggered_by_user_id)

        actor_dir = await cls._load_actor_directory(db, tenant_id, actor_ids)

        def _actor_tuple(uid: uuid.UUID | None) -> tuple[str | None, str | None, str | None]:
            if uid is None:
                return None, None, None
            name, email = actor_dir.get(uid, (str(uid), None))
            return str(uid), name, email

        raw_events: list[dict[str, Any]] = []

        # Inward history & acceptance
        for h in inward_histories:
            uid_s, name, email = _actor_tuple(h.changed_by_id)
            raw_events.append(
                {
                    "timestamp": h.created_at,
                    "category": "INWARD_AND_CUSTODY",
                    "source_table": "inward_status_history",
                    "action": f"INWARD_{h.new_status}",
                    "entity_type": "INWARD_ENTRY",
                    "entity_id": str(h.inward_entry_id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"Inward transition {h.previous_status} -> {h.new_status}",
                    "details": {"reason": h.reason} if h.reason else {},
                }
            )
        for acc in inward_acceptances:
            uid_s, name, email = _actor_tuple(acc.reviewed_by_id)
            raw_events.append(
                {
                    "timestamp": acc.decision_date,
                    "category": "INWARD_AND_CUSTODY",
                    "source_table": "inward_acceptance_records",
                    "action": f"INWARD_ACCEPTANCE_{acc.decision}",
                    "entity_type": "INWARD_ENTRY",
                    "entity_id": str(acc.inward_entry_id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"Inward acceptance decision: {acc.decision}",
                    "details": {
                        "remarks": acc.remarks,
                        "protocol": acc.acceptance_protocol_version,
                    },
                }
            )

        # Datasheet submissions, formula approvals & testing logs
        for dsh in ds_history:
            uid_s, name, email = _actor_tuple(dsh.action_by_user_id)
            raw_events.append(
                {
                    "timestamp": dsh.action_timestamp,
                    "category": "TESTING_AND_REVIEW",
                    "source_table": "datasheet_submission_history",
                    "action": dsh.action,
                    "entity_type": "DATASHEET",
                    "entity_id": str(dsh.datasheet_record_id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"Datasheet {dsh.action}: {dsh.from_status} -> {dsh.to_status}",
                    "details": {"remarks": dsh.remarks} if dsh.remarks else {},
                }
            )
        for fa in formula_approvals:
            uid_s, name, email = _actor_tuple(fa.action_by_user_id)
            raw_events.append(
                {
                    "timestamp": fa.action_timestamp,
                    "category": "TESTING_AND_REVIEW",
                    "source_table": "formula_approvals",
                    "action": f"{fa.entity_type}_{fa.stage}",
                    "entity_type": fa.entity_type,
                    "entity_id": str(fa.datasheet_record_id or fa.id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"Verification gate {fa.entity_type}: {fa.stage}",
                    "details": {"remarks": fa.remarks} if fa.remarks else {},
                }
            )
        for tal in testing_audit_logs:
            uid_s, name, email = _actor_tuple(tal.performed_by_user_id)
            cat = "REPORT_LIFECYCLE" if tal.entity_type == "TEST_REPORT" else "TESTING_AND_REVIEW"
            raw_events.append(
                {
                    "timestamp": tal.timestamp,
                    "category": cat,
                    "source_table": "testing_audit_logs",
                    "action": tal.action,
                    "entity_type": tal.entity_type,
                    "entity_id": str(tal.entity_id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"{tal.entity_type} {tal.action}",
                    "details": dict(tal.details or {}),
                }
            )

        # Report versions & signatures & config audit logs
        for ver in versions:
            uid_s, name, email = _actor_tuple(ver.generated_by_user_id)
            raw_events.append(
                {
                    "timestamp": ver.generated_at,
                    "category": "REPORT_LIFECYCLE",
                    "source_table": "test_report_versions",
                    "action": "REPORT_VERSION_GENERATED",
                    "entity_type": "TEST_REPORT_VERSION",
                    "entity_id": str(ver.id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": (
                        f"Generated {ver.revision_number_label or report.report_number} "
                        f"(v{ver.version_number})"
                    ),
                    "details": {
                        "version_number": ver.version_number,
                        "pdf_hash_sha256": ver.pdf_hash_sha256,
                        "amendment_reason": ver.amendment_reason,
                    },
                }
            )
        for sig, auth_sig in signatures:
            uid_s, name, email = _actor_tuple(sig.signed_by_user_id)
            raw_events.append(
                {
                    "timestamp": sig.signed_at,
                    "category": "REPORT_LIFECYCLE",
                    "source_table": "report_signatures",
                    "action": f"SIGNED_{sig.verification_status}",
                    "entity_type": "REPORT_SIGNATURE",
                    "entity_id": str(sig.id),
                    "actor_user_id": uid_s,
                    "actor_name": name or auth_sig.designation,
                    "actor_email": email,
                    "summary": (
                        f"Signed by {name or auth_sig.designation} via {sig.signature_method}"
                    ),
                    "details": {
                        "signature_digest": sig.signature_digest,
                        "is_valid": sig.is_valid,
                    },
                }
            )
        for cfg_row in config_audits:
            uid_s, name, email = _actor_tuple(cfg_row.changed_by_user_id)
            raw_events.append(
                {
                    "timestamp": cfg_row.created_at,
                    "category": "REPORT_LIFECYCLE",
                    "source_table": "configuration_audit_logs",
                    "action": cfg_row.action,
                    "entity_type": cfg_row.entity_type,
                    "entity_id": str(cfg_row.entity_id),
                    "actor_user_id": uid_s,
                    "actor_name": name,
                    "actor_email": email,
                    "summary": f"{cfg_row.action}: {cfg_row.change_reason or cfg_row.entity_type}",
                    "details": {
                        "before_state": cfg_row.before_state,
                        "after_state": cfg_row.after_state,
                    },
                }
            )

        # Deliveries, EmailLogs, Customer Portal Activity
        for dl in deliveries:
            uid_s, name, email = _actor_tuple(dl.sent_by_user_id)
            ts = dl.acknowledged_at or dl.sent_at or dl.created_at
            raw_events.append(
                {
                    "timestamp": ts,
                    "category": "DELIVERY_AND_PORTAL",
                    "source_table": "report_delivery_logs",
                    "action": f"DELIVERY_{dl.delivery_channel}_{dl.delivery_status}",
                    "entity_type": "REPORT_DELIVERY",
                    "entity_id": str(dl.id),
                    "actor_user_id": uid_s,
                    "actor_name": name or dl.recipient_address,
                    "actor_email": email or dl.recipient_address,
                    "summary": (
                        f"{dl.delivery_channel} -> {dl.delivery_status}"
                        f"{f' ({dl.recipient_address})' if dl.recipient_address else ''}"
                    ),
                    "details": {
                        "client_ip": dl.client_ip,
                        "remarks": dl.remarks,
                        "error_message": dl.error_message,
                    },
                }
            )
        for em in email_logs:
            raw_events.append(
                {
                    "timestamp": em.sent_at or em.created_at,
                    "category": "DELIVERY_AND_PORTAL",
                    "source_table": "email_logs",
                    "action": f"EMAIL_{em.status}",
                    "entity_type": "EMAIL_LOG",
                    "entity_id": str(em.id),
                    "actor_user_id": None,
                    "actor_name": em.recipient_email,
                    "actor_email": em.recipient_email,
                    "summary": f"Email ({em.template_name}): {em.status}",
                    "details": {"subject": em.subject, "error_message": em.error_message},
                }
            )
        for act in cust_activities:
            raw_events.append(
                {
                    "timestamp": act.created_at,
                    "category": "DELIVERY_AND_PORTAL",
                    "source_table": "customer_activity_logs",
                    "action": act.action,
                    "entity_type": "CUSTOMER_ACTIVITY",
                    "entity_id": str(act.id),
                    "actor_user_id": None,
                    "actor_name": customer.name if customer else "Customer Portal",
                    "actor_email": None,
                    "summary": f"Customer Portal: {act.action}",
                    "details": {"ip_address": act.ip_address, **(act.details or {})},
                }
            )

        # SLA Escalations
        for esc in escalations:
            uid_s, name, email = _actor_tuple(esc.triggered_by_user_id or esc.escalated_to_user_id)
            raw_events.append(
                {
                    "timestamp": esc.created_at,
                    "category": "SLA_ESCALATION",
                    "source_table": "escalation_logs",
                    "action": esc.rule_code,
                    "entity_type": esc.entity_type,
                    "entity_id": str(esc.entity_id),
                    "actor_user_id": uid_s,
                    "actor_name": name or esc.escalated_to_role,
                    "actor_email": email,
                    "summary": (
                        f"{esc.escalation_level} escalation to {esc.escalated_to_role} "
                        f"({esc.elapsed_hours:.1f}h > {esc.threshold_hours}h)"
                    ),
                    "details": {
                        "is_resolved": esc.is_resolved,
                        "resolved_at": esc.resolved_at.isoformat() if esc.resolved_at else None,
                    },
                }
            )

        if category_filter:
            cat_up = category_filter.strip().upper()
            raw_events = [ev for ev in raw_events if ev["category"] == cat_up]

        raw_events.sort(
            key=lambda x: (
                x["timestamp"].astimezone(UTC)
                if x["timestamp"].tzinfo
                else x["timestamp"].replace(tzinfo=UTC),
                x["source_table"],
                x["action"],
                str(x["entity_id"] or ""),
            )
        )

        # Build cumulative SHA-256 hash chain
        timeline: list[AuditTimelineEvent] = []
        category_counts: dict[str, int] = {}
        prev_hash = GENESIS_HASH
        for seq, ev in enumerate(raw_events, start=1):
            ts_val: datetime = (
                ev["timestamp"].astimezone(UTC)
                if ev["timestamp"].tzinfo
                else ev["timestamp"].replace(tzinfo=UTC)
            )
            ev_hash = compute_event_hash(
                sequence=seq,
                prev_event_hash=prev_hash,
                timestamp=ts_val,
                category=ev["category"],
                source_table=ev["source_table"],
                action=ev["action"],
                entity_type=ev["entity_type"],
                entity_id=ev["entity_id"],
                actor_user_id=ev["actor_user_id"],
                summary=ev["summary"],
                details=ev["details"],
            )
            timeline.append(
                AuditTimelineEvent(
                    sequence=seq,
                    timestamp=ts_val,
                    category=ev["category"],
                    source_table=ev["source_table"],
                    action=ev["action"],
                    entity_type=ev["entity_type"],
                    entity_id=ev["entity_id"],
                    actor_user_id=ev["actor_user_id"],
                    actor_name=ev["actor_name"],
                    actor_email=ev["actor_email"],
                    summary=ev["summary"],
                    details=ev["details"],
                    prev_event_hash=prev_hash,
                    event_hash=ev_hash,
                )
            )
            category_counts[ev["category"]] = category_counts.get(ev["category"], 0) + 1
            prev_hash = ev_hash

        version_records = [
            AuditVersionRecord(
                version_id=v.id,
                version_number=v.version_number,
                revision_number_label=v.revision_number_label,
                status=v.status,
                template_id=v.template_id,
                template_version=v.template_version,
                pdf_file_key=v.pdf_file_key,
                pdf_hash_sha256=v.pdf_hash_sha256,
                pdf_size_bytes=v.pdf_size_bytes,
                is_locked=v.is_locked,
                is_superseded=v.is_superseded,
                superseded_by_version_id=v.superseded_by_version_id,
                amendment_reason=v.amendment_reason,
                generated_at=v.generated_at,
                signed_at=v.signed_at,
                released_at=v.released_at,
                data_snapshot_json=v.data_snapshot_json if include_snapshots else None,
            )
            for v in versions
        ]
        sig_records = [
            AuditSignatureRecord(
                signature_id=sig.id,
                report_version_id=sig.report_version_id,
                signatory_id=sig.signatory_id,
                signatory_name=_actor_tuple(auth_sig.employee_id)[1] or auth_sig.designation,
                designation=auth_sig.designation,
                signed_at=sig.signed_at,
                signature_method=sig.signature_method,
                signature_image_hash=sig.signature_image_hash,
                signature_digest=sig.signature_digest,
                verification_status=sig.verification_status,
                is_valid=sig.is_valid,
            )
            for sig, auth_sig in signatures
        ]

        versions_by_ds: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for dv in ds_versions:
            versions_by_ds.setdefault(dv.datasheet_record_id, []).append(
                {
                    "version_number": dv.version_number,
                    "submitted_at": dv.submitted_at.isoformat(),
                    "submitted_by_user_id": str(dv.submitted_by_user_id),
                    "submission_remarks": dv.submission_remarks,
                }
            )
        ds_records = [
            AuditDatasheetTraceRecord(
                datasheet_id=ds.id,
                test_record_id=ds.test_record_id,
                execution_id=ds.execution_id,
                template_id=ds.template_id,
                template_version=ds.template_version,
                status=ds.status,
                current_version_number=ds.current_version_number,
                submitted_at=ds.submitted_at,
                approved_at=ds.approved_at,
                versions=versions_by_ds.get(ds.id, []),
            )
            for ds in datasheets
        ]
        eq_records = [
            AuditEquipmentTraceRecord(
                usage_id=eq.id,
                execution_id=eq.execution_id,
                instrument_id=eq.instrument_id,
                instrument_name=eq.instrument_name,
                serial_number=eq.serial_number,
                calibration_status_at_test=eq.calibration_status_at_test,
                calibration_valid_until=eq.calibration_valid_until,
                is_calibration_valid=eq.is_calibration_valid,
                override_applied=eq.override_applied,
                override_reason=eq.override_reason,
            )
            for eq in equipment_usages
        ]
        dev_records = [
            AuditDeviationTraceRecord(
                deviation_id=dev.id,
                execution_id=dev.execution_id,
                deviation_type=dev.deviation_type,
                severity=dev.severity,
                description=dev.description,
                affected_parameter_id=dev.affected_parameter_id,
                observed_value=dev.observed_value,
                expected_range=dev.expected_range,
                is_approved=dev.is_approved,
            )
            for dev in deviations
        ]
        dl_records = [
            AuditDeliveryTraceRecord(
                delivery_id=dl.id,
                delivery_channel=dl.delivery_channel,
                delivery_status=dl.delivery_status,
                recipient_address=dl.recipient_address,
                client_ip=dl.client_ip,
                sent_at=dl.sent_at,
                acknowledged_at=dl.acknowledged_at,
                remarks=dl.remarks,
            )
            for dl in deliveries
        ]

        bundle_sha = compute_bundle_sha256(
            report_id=report.id,
            tenant_id=report.tenant_id,
            ulr_number=report.ulr_number,
            tail_event_hash=prev_hash,
            total_events=len(timeline),
            version_hashes=[v.pdf_hash_sha256 or "" for v in version_records],
            signature_digests=[s.signature_digest or s.signature_image_hash for s in sig_records],
        )

        cfg = _load_audit_export_config()
        return ReportAuditTrailResponse(
            report_id=report.id,
            tenant_id=report.tenant_id,
            laboratory_name=lab.name if lab else "Accredited Testing Laboratory",
            nabl_accreditation_number=op_settings.nabl_accreditation_number
            if op_settings
            else None,
            report_number=report.report_number,
            ulr_number=report.ulr_number,
            current_status=report.status,
            archive_status=report.archive_status,
            retention_policy_code=report.retention_policy_code,
            retention_until_date=report.retention_until_date.isoformat()
            if report.retention_until_date
            else None,
            customer_id=report.customer_id,
            customer_name=customer.name if customer else None,
            job_card_id=report.job_card_id,
            job_card_number=job_card.job_card_number if job_card else None,
            inward_numbers=[inw.inward_number for inw in inward_entries],
            sample_numbers=[smp.sample_number for smp in samples],
            generated_at=report.generated_at,
            released_at=report.released_at,
            exported_at=datetime.now(UTC),
            hash_chain_algorithm=str(cfg.get("hash_chain_algorithm", "SHA-256")),
            tail_event_hash=prev_hash,
            bundle_sha256=bundle_sha,
            total_events=len(timeline),
            category_counts=category_counts,
            versions=version_records,
            signatures=sig_records,
            datasheets=ds_records,
            equipment_usages=eq_records,
            deviations=dev_records,
            deliveries=dl_records,
            timeline=timeline,
        )

    @classmethod
    async def export_report_audit_trail(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        export_format: str = "json",
        include_snapshots: bool = True,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[bytes, str, str, str, str]:
        """Log export audit event and return (content_bytes, media_type, filename, bundle_sha, tail_hash)."""
        await set_tenant_context(db, tenant_id)
        fmt = export_format.strip().lower()
        cfg = _load_audit_export_config()
        valid_formats = {item["code"].lower(): item for item in cfg.get("export_formats", [])}
        if fmt not in valid_formats:
            raise ValidationError(
                f"Unsupported audit export format '{export_format}'. Supported: {sorted(valid_formats)}"
            )

        report = (
            await db.execute(
                select(TestReport).where(
                    TestReport.tenant_id == tenant_id,
                    TestReport.id == report_id,
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise NotFoundError(f"TestReport {report_id} not found")

        db.add(
            TestingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_REPORT",
                entity_id=report.id,
                action=f"AUDIT_TRAIL_EXPORTED_{fmt.upper()}",
                performed_by_user_id=actor_user_id,
                details={
                    "report_number": report.report_number,
                    "ulr_number": report.ulr_number,
                    "export_format": fmt.upper(),
                    "include_snapshots": include_snapshots,
                },
                client_ip=ip_address,
                user_agent=user_agent[:255] if user_agent else None,
            )
        )
        await db.flush()

        dossier = await cls.build_report_audit_trail(
            db=db,
            tenant_id=tenant_id,
            report_id=report_id,
            include_snapshots=include_snapshots,
        )

        safe_ulr = report.ulr_number.replace(" ", "_").replace("/", "-")
        if fmt == "json":
            payload_bytes = dossier.model_dump_json(indent=2).encode("utf-8")
            filename = f"{safe_ulr}_iso17025_audit_trail.json"
            media_type = "application/json"
        else:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(
                [
                    "sequence",
                    "timestamp",
                    "category",
                    "source_table",
                    "action",
                    "entity_type",
                    "entity_id",
                    "actor_name",
                    "actor_email",
                    "summary",
                    "prev_event_hash",
                    "event_hash",
                ]
            )
            for ev in dossier.timeline:
                writer.writerow(
                    [
                        ev.sequence,
                        ev.timestamp.isoformat(),
                        ev.category,
                        ev.source_table,
                        ev.action,
                        ev.entity_type,
                        ev.entity_id or "",
                        ev.actor_name or "",
                        ev.actor_email or "",
                        ev.summary,
                        ev.prev_event_hash,
                        ev.event_hash,
                    ]
                )
            writer.writerow([])
            writer.writerow(
                [
                    "INTEGRITY_SEAL",
                    dossier.exported_at.isoformat(),
                    "HASH_CHAIN_MANIFEST",
                    dossier.hash_chain_algorithm,
                    "BUNDLE_SEAL",
                    "TEST_REPORT",
                    str(dossier.report_id),
                    dossier.ulr_number,
                    "",
                    f"Total Events: {dossier.total_events}",
                    dossier.tail_event_hash,
                    dossier.bundle_sha256,
                ]
            )
            payload_bytes = output.getvalue().encode("utf-8")
            filename = f"{safe_ulr}_iso17025_audit_trail.csv"
            media_type = "text/csv; charset=utf-8"

        return (
            payload_bytes,
            media_type,
            filename,
            dossier.bundle_sha256,
            dossier.tail_event_hash,
        )
