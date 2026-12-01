"""L8.12 Notification & Escalation Pipeline Service.

Features:
- Dynamic event catalog & SLA rules loaded from module8_notification_escalation_config.json
  with per-tenant overrides stored in LaboratoryOperationalSettings.custom_settings.
- Multi-channel dispatch: persistent InAppNotification + WebSocket live push +
  audited EmailLog / SMTP delivery + WhatsApp channel tracking.
- Automated SLA breach detector & tiered escalation engine:
  - Technical Review overdue (>24h default) -> Section Head (LEVEL_1)
  - Quality Verification overdue (>48h default) -> Quality Manager (LEVEL_2)
  - Report Release overdue (>72h default) -> Lab Director (LEVEL_3)
- Cooldown deduplication and automatic resolution once overdue items advance.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.models import Role, UserRole
from app.modules.common.enums import EmailLogStatus
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.notifications.email_service import get_email_service
from app.modules.notifications.escalation_schemas import (
    EscalationLevelOptionItem,
    EscalationLogItem,
    EscalationLogListResponse,
    InAppNotificationItem,
    MarkNotificationsReadResponse,
    NotificationEscalationMetadataResponse,
    NotificationEscalationRulesResponse,
    NotificationEventOptionItem,
    NotificationListResponse,
    NotificationOptionItem,
    RunEscalationSweepResponse,
    UpdateNotificationEscalationRulesRequest,
)
from app.modules.notifications.models import EscalationLog
from app.modules.reports.models import TestReport
from app.modules.scheduling.models import InAppNotification
from app.modules.testing_execution.models import DatasheetRecord
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

logger = logging.getLogger("app.notifications.escalation")

NOTIFICATION_SEED_PATH = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "seeds"
    / "module8_notification_escalation_config.json"
)


@lru_cache(maxsize=1)
def _load_notification_seed() -> dict[str, Any]:
    with NOTIFICATION_SEED_PATH.open("r", encoding="utf-8") as fh:
        return dict(json.load(fh))


class NotificationWebSocketBroker:
    """Thread/async-safe registry pushing live in-app events to connected lab WebSockets."""

    def __init__(self) -> None:
        self._connections: dict[tuple[uuid.UUID, uuid.UUID], set[WebSocket]] = defaultdict(set)

    async def connect(self, websocket: WebSocket, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        await websocket.accept()
        self._connections[(tenant_id, user_id)].add(websocket)

    def disconnect(self, websocket: WebSocket, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        key = (tenant_id, user_id)
        if key in self._connections:
            self._connections[key].discard(websocket)
            if not self._connections[key]:
                self._connections.pop(key, None)

    async def broadcast_to_users(
        self,
        tenant_id: uuid.UUID,
        user_ids: list[uuid.UUID],
        payload: dict[str, Any],
    ) -> None:
        for uid in user_ids:
            sockets = list(self._connections.get((tenant_id, uid), set()))
            for ws in sockets:
                try:
                    await ws.send_json(payload)
                except Exception:
                    self.disconnect(ws, tenant_id, uid)


ws_broker = NotificationWebSocketBroker()


def _serialize_notification(n: InAppNotification) -> InAppNotificationItem:
    return InAppNotificationItem(
        id=n.id,
        recipient_user_id=n.recipient_user_id,
        target_role_code=n.target_role_code,
        event_code=n.event_code,
        severity=n.severity,
        title=n.title,
        message=n.message,
        entity_type=n.entity_type,
        entity_id=n.entity_id,
        action_url=n.action_url,
        channels_dispatched=list(n.channels_dispatched or []),
        metadata_json=n.metadata_json,
        is_read=n.is_read,
        read_at=n.read_at,
        created_at=n.created_at,
    )


def _serialize_escalation(row: EscalationLog) -> EscalationLogItem:
    return EscalationLogItem(
        id=row.id,
        rule_code=row.rule_code,
        escalation_level=row.escalation_level,
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        entity_reference=row.entity_reference,
        current_status=row.current_status,
        threshold_hours=row.threshold_hours,
        elapsed_hours=row.elapsed_hours,
        escalated_to_role=row.escalated_to_role,
        escalated_to_user_id=row.escalated_to_user_id,
        triggered_by_user_id=row.triggered_by_user_id,
        notification_id=row.notification_id,
        email_log_id=row.email_log_id,
        channels_dispatched=list(row.channels_dispatched or []),
        is_resolved=row.is_resolved,
        resolved_at=row.resolved_at,
        remarks=row.remarks,
        created_at=row.created_at,
    )


class NotificationEscalationService:
    """Orchestrates event notifications, SLA rule config, and tiered overdue escalations."""

    @classmethod
    def get_metadata_options(cls) -> NotificationEscalationMetadataResponse:
        seed = _load_notification_seed()
        return NotificationEscalationMetadataResponse(
            notification_channels=[
                NotificationOptionItem(**item) for item in seed.get("notification_channels", [])
            ],
            severity_levels=[
                NotificationOptionItem(**item) for item in seed.get("severity_levels", [])
            ],
            escalation_levels=[
                EscalationLevelOptionItem(**item) for item in seed.get("escalation_levels", [])
            ],
            notification_events=[
                NotificationEventOptionItem(**item) for item in seed.get("notification_events", [])
            ],
            default_sla_rules=NotificationEscalationRulesResponse(
                **dict(seed.get("default_sla_rules", {}))
            ),
        )

    @classmethod
    async def get_tenant_sla_rules(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> NotificationEscalationRulesResponse:
        await set_tenant_context(db, tenant_id)
        seed_defaults = dict(_load_notification_seed().get("default_sla_rules", {}))
        op_settings = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        overrides: dict[str, Any] = {}
        if op_settings and isinstance(op_settings.custom_settings, dict):
            raw = op_settings.custom_settings.get("notification_escalation_rules")
            if isinstance(raw, dict):
                overrides = raw
        merged = {**seed_defaults, **overrides}
        return NotificationEscalationRulesResponse(**merged)

    @classmethod
    async def update_tenant_sla_rules(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: UpdateNotificationEscalationRulesRequest,
    ) -> NotificationEscalationRulesResponse:
        await set_tenant_context(db, tenant_id)
        op_settings = (
            await db.execute(
                select(LaboratoryOperationalSettings).where(
                    LaboratoryOperationalSettings.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if op_settings is None:
            tenant_row = (
                await db.execute(select(Tenant).where(Tenant.id == tenant_id))
            ).scalar_one()
            op_settings = LaboratoryOperationalSettings(
                tenant_id=tenant_id,
                laboratory_id=tenant_row.laboratory_id,
                custom_settings={},
            )
            db.add(op_settings)
            await db.flush()

        current_rules = (await cls.get_tenant_sla_rules(db, tenant_id)).model_dump()
        before_state = dict(current_rules)
        for field_name in (
            "technical_review_overdue_hours",
            "quality_verification_overdue_hours",
            "report_release_overdue_hours",
            "escalation_cooldown_hours",
            "auto_in_app_enabled",
            "auto_email_on_escalation",
            "auto_whatsapp_on_escalation",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                current_rules[field_name] = val

        custom = dict(op_settings.custom_settings or {})
        custom["notification_escalation_rules"] = current_rules
        op_settings.custom_settings = custom
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="notification_escalation_rules",
            entity_id=op_settings.id,
            action="UPDATE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=current_rules,
            change_reason=payload.change_reason or "Updated L8.12 notification & SLA rules",
        )
        await db.flush()
        return NotificationEscalationRulesResponse(**current_rules)

    @classmethod
    async def _load_laboratory(cls, db: AsyncSession, tenant_id: uuid.UUID) -> Laboratory | None:
        return (
            await db.execute(
                select(Laboratory)
                .join(Tenant, Tenant.laboratory_id == Laboratory.id)
                .where(Tenant.id == tenant_id)
            )
        ).scalar_one_or_none()

    @classmethod
    async def _resolve_target_users(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        target_role_code: str | None,
        explicit_user_ids: list[uuid.UUID] | None = None,
    ) -> list[tuple[uuid.UUID, str | None]]:
        """Resolve active (user_id, email) recipients for explicit users or role match."""
        if explicit_user_ids:
            clean_ids = [uid for uid in explicit_user_ids if uid]
            if clean_ids:
                rows = (
                    await db.execute(
                        select(User.id, User.email)
                        .join(UserTenantMembership, UserTenantMembership.user_id == User.id)
                        .where(
                            UserTenantMembership.tenant_id == tenant_id,
                            UserTenantMembership.status == "ACTIVE",
                            User.id.in_(clean_ids),
                            User.is_active.is_(True),
                        )
                    )
                ).all()
                if rows:
                    return [(r[0], r[1]) for r in rows]

        role_token = (target_role_code or "").strip().upper()
        matched: list[tuple[uuid.UUID, str | None]] = []
        seen: set[uuid.UUID] = set()

        if role_token:
            readable_token = role_token.replace("_", " ")
            role_rows = (
                await db.execute(
                    select(User.id, User.email, Role.code, EmployeeProfile.designation)
                    .join(UserTenantMembership, UserTenantMembership.user_id == User.id)
                    .outerjoin(UserRole, UserRole.membership_id == UserTenantMembership.id)
                    .outerjoin(Role, Role.id == UserRole.role_id)
                    .outerjoin(
                        EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id
                    )
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.status == "ACTIVE",
                        User.is_active.is_(True),
                    )
                )
            ).all()
            for uid, u_email, r_code, desig in role_rows:
                if uid in seen:
                    continue
                code_up = (r_code or "").upper()
                desig_up = (desig or "").upper()
                if role_token in code_up or readable_token in desig_up or role_token in desig_up:
                    seen.add(uid)
                    matched.append((uid, u_email))

        if matched:
            return matched

        # Safe fallback: notify active initial admin / tenant managers so alert is never orphaned
        fallback_rows = (
            await db.execute(
                select(User.id, User.email)
                .join(UserTenantMembership, UserTenantMembership.user_id == User.id)
                .where(
                    UserTenantMembership.tenant_id == tenant_id,
                    UserTenantMembership.status == "ACTIVE",
                    User.is_active.is_(True),
                )
                .order_by(
                    UserTenantMembership.is_initial_admin.desc(),
                    UserTenantMembership.created_at.asc(),
                )
                .limit(3)
            )
        ).all()
        return [(r[0], r[1]) for r in fallback_rows]

    @classmethod
    async def dispatch_event_notification(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        event_code: str,
        title: str,
        message: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        entity_reference: str | None = None,
        target_role_code: str | None = None,
        recipient_user_ids: list[uuid.UUID] | None = None,
        severity: str | None = None,
        action_url: str | None = None,
        channels: list[str] | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> list[InAppNotification]:
        """Persist multi-channel workflow alerts, optionally email staff, and push via WebSocket."""
        await set_tenant_context(db, tenant_id)
        seed = _load_notification_seed()
        event_def = next(
            (e for e in seed.get("notification_events", []) if e["code"] == event_code),
            None,
        )
        eff_role = target_role_code or (event_def["target_role"] if event_def else None)
        eff_severity = severity or (event_def["default_severity"] if event_def else "INFO")
        eff_channels = list(channels) if channels else ["IN_APP"]

        recipients = await cls._resolve_target_users(
            db=db,
            tenant_id=tenant_id,
            target_role_code=eff_role,
            explicit_user_ids=recipient_user_ids,
        )
        if not recipients:
            return []

        lab = await cls._load_laboratory(db, tenant_id)
        lab_name = lab.name if lab else "Imperium Accredited Lab"
        settings = get_settings()
        full_action_url = (
            f"{settings.lab_portal_url.rstrip('/')}{action_url}"
            if action_url and action_url.startswith("/")
            else action_url
        )

        created: list[InAppNotification] = []
        email_service = get_email_service() if "EMAIL" in eff_channels else None

        for uid, u_email in recipients:
            notif = InAppNotification(
                tenant_id=tenant_id,
                recipient_user_id=uid,
                target_role_code=eff_role,
                event_code=event_code,
                severity=eff_severity,
                title=title[:200],
                message=message,
                entity_type=entity_type,
                entity_id=entity_id,
                action_url=action_url,
                channels_dispatched=eff_channels,
                metadata_json=metadata_json,
                is_read=False,
            )
            db.add(notif)
            created.append(notif)

            if email_service is not None and u_email:
                subj, html_body, text_body = email_service.render_workflow_notification_email(
                    laboratory_name=lab_name,
                    title=title,
                    message=message,
                    event_code=event_code,
                    severity=eff_severity,
                    entity_type=entity_type,
                    entity_reference=entity_reference or str(entity_id or "-"),
                    action_url=full_action_url,
                )
                e_log = EmailLog(
                    recipient_email=u_email,
                    template_name="workflow_notification",
                    subject=subj,
                    laboratory_id=lab.id if lab else None,
                    tenant_id=tenant_id,
                    status=EmailLogStatus.QUEUED.value,
                    retry_count=0,
                )
                db.add(e_log)
                await db.flush()
                try:
                    provider_id = email_service.send_smtp_email(
                        recipient_email=u_email,
                        subject=subj,
                        html_content=html_body,
                        text_content=text_body,
                    )
                    e_log.status = EmailLogStatus.SENT.value
                    e_log.sent_at = datetime.now(UTC)
                    e_log.provider_message_id = provider_id
                except Exception as exc:
                    e_log.status = EmailLogStatus.FAILED.value
                    e_log.error_message = str(exc)[:300]

        # Auto-resolve any open escalations on forward progression events
        if entity_id is not None and event_code in {
            "TECHNICAL_REVIEW_APPROVED",
            "QUALITY_VERIFICATION_COMPLETED",
            "REPORT_RELEASED",
            "REPORT_REJECTED",
            "REPORT_WITHDRAWN",
        }:
            await db.execute(
                update(EscalationLog)
                .where(
                    EscalationLog.tenant_id == tenant_id,
                    EscalationLog.entity_id == entity_id,
                    EscalationLog.is_resolved.is_(False),
                )
                .values(is_resolved=True, resolved_at=datetime.now(UTC))
            )

        await db.flush()

        # Real-time WebSocket broadcast (non-blocking best-effort)
        if created:
            first = created[0]
            await ws_broker.broadcast_to_users(
                tenant_id=tenant_id,
                user_ids=[n.recipient_user_id for n in created],
                payload={
                    "type": "notification",
                    "event_code": event_code,
                    "severity": eff_severity,
                    "title": first.title,
                    "message": first.message,
                    "entity_type": entity_type,
                    "entity_id": str(entity_id) if entity_id else None,
                    "action_url": action_url,
                },
            )

        return created

    @classmethod
    async def check_and_escalate_overdue_workflows(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        triggered_by_user_id: uuid.UUID | None = None,
        evaluate_at: datetime | None = None,
    ) -> RunEscalationSweepResponse:
        """Evaluate SLA turnaround thresholds across Datasheets and Test Reports for a tenant."""
        await set_tenant_context(db, tenant_id)
        now = evaluate_at or datetime.now(UTC)
        rules = await cls.get_tenant_sla_rules(db, tenant_id)
        cooldown_cutoff = now - timedelta(hours=rules.escalation_cooldown_hours)
        lab = await cls._load_laboratory(db, tenant_id)
        lab_name = lab.name if lab else "Imperium Accredited Lab"
        settings = get_settings()
        email_service = get_email_service() if rules.auto_email_on_escalation else None

        # Step 1: Auto-resolve escalations whose entities have moved out of pending states
        open_escalations = list(
            (
                await db.execute(
                    select(EscalationLog).where(
                        EscalationLog.tenant_id == tenant_id,
                        EscalationLog.is_resolved.is_(False),
                    )
                )
            )
            .scalars()
            .all()
        )
        auto_resolved = 0
        ds_ids_open = [e.entity_id for e in open_escalations if e.entity_type == "DATASHEET"]
        rep_ids_open = [e.entity_id for e in open_escalations if e.entity_type == "TEST_REPORT"]

        ds_status_map: dict[uuid.UUID, str] = {}
        if ds_ids_open:
            ds_rows = (
                await db.execute(
                    select(DatasheetRecord.id, DatasheetRecord.status).where(
                        DatasheetRecord.tenant_id == tenant_id,
                        DatasheetRecord.id.in_(ds_ids_open),
                    )
                )
            ).all()
            ds_status_map = {r[0]: r[1] for r in ds_rows}

        rep_status_map: dict[uuid.UUID, str] = {}
        if rep_ids_open:
            rep_rows = (
                await db.execute(
                    select(TestReport.id, TestReport.status).where(
                        TestReport.tenant_id == tenant_id,
                        TestReport.id.in_(rep_ids_open),
                    )
                )
            ).all()
            rep_status_map = {r[0]: r[1] for r in rep_rows}

        recent_cooldown_keys: set[tuple[str, uuid.UUID]] = set()
        for esc in open_escalations:
            still_pending = False
            if esc.rule_code == "SLA_ESCALATION_TECHNICAL_REVIEW":
                still_pending = ds_status_map.get(esc.entity_id) == "SUBMITTED"
            elif esc.rule_code == "SLA_ESCALATION_QUALITY_VERIFICATION":
                still_pending = ds_status_map.get(esc.entity_id) == "APPROVED"
            elif esc.rule_code == "SLA_ESCALATION_REPORT_RELEASE":
                still_pending = rep_status_map.get(esc.entity_id) in {
                    "PENDING_SIGNATORY",
                    "SIGNED",
                    "PENDING_RELEASE",
                }
            if not still_pending:
                esc.is_resolved = True
                esc.resolved_at = now
                auto_resolved += 1
            elif esc.created_at >= cooldown_cutoff:
                recent_cooldown_keys.add((esc.rule_code, esc.entity_id))

        channels: list[str] = []
        if rules.auto_in_app_enabled:
            channels.append("IN_APP")
        if rules.auto_email_on_escalation:
            channels.append("EMAIL")
        if rules.auto_whatsapp_on_escalation:
            channels.append("WHATSAPP")
        if not channels:
            channels = ["IN_APP"]

        created_logs: list[EscalationLog] = []
        tech_count = 0
        qm_count = 0
        release_count = 0

        async def _emit_escalation(
            rule_code: str,
            level: str,
            stage_label: str,
            entity_type: str,
            entity_id: uuid.UUID,
            entity_reference: str,
            current_status: str,
            threshold_hours: int,
            elapsed_hours: float,
            target_role: str,
            severity: str,
            action_url: str,
        ) -> None:
            if (rule_code, entity_id) in recent_cooldown_keys:
                return

            recipients = await cls._resolve_target_users(
                db=db,
                tenant_id=tenant_id,
                target_role_code=target_role,
            )
            primary_uid = recipients[0][0] if recipients else None
            primary_notif_id: uuid.UUID | None = None
            primary_email_id: uuid.UUID | None = None

            full_url = f"{settings.lab_portal_url.rstrip('/')}{action_url}"
            for idx, (uid, u_email) in enumerate(recipients):
                notif = InAppNotification(
                    tenant_id=tenant_id,
                    recipient_user_id=uid,
                    target_role_code=target_role,
                    event_code=rule_code,
                    severity=severity,
                    title=f"SLA Breach ({level}): {stage_label}",
                    message=(
                        f"{entity_reference} has been pending {stage_label} for "
                        f"{elapsed_hours:.1f}h (SLA threshold: {threshold_hours}h)."
                    ),
                    entity_type=entity_type,
                    entity_id=entity_id,
                    action_url=action_url,
                    channels_dispatched=channels,
                    metadata_json={
                        "rule_code": rule_code,
                        "escalation_level": level,
                        "threshold_hours": threshold_hours,
                        "elapsed_hours": round(elapsed_hours, 2),
                    },
                    is_read=False,
                )
                db.add(notif)
                await db.flush()
                if idx == 0:
                    primary_notif_id = notif.id

                if email_service is not None and u_email:
                    subj, html_body, text_body = email_service.render_sla_escalation_email(
                        laboratory_name=lab_name,
                        escalation_level=level,
                        stage_label=stage_label,
                        entity_reference=entity_reference,
                        current_status=current_status,
                        threshold_hours=threshold_hours,
                        elapsed_hours=elapsed_hours,
                        escalated_to_role=target_role,
                        action_url=full_url,
                    )
                    e_log = EmailLog(
                        recipient_email=u_email,
                        template_name="sla_escalation",
                        subject=subj,
                        laboratory_id=lab.id if lab else None,
                        tenant_id=tenant_id,
                        status=EmailLogStatus.QUEUED.value,
                        retry_count=0,
                    )
                    db.add(e_log)
                    await db.flush()
                    if idx == 0:
                        primary_email_id = e_log.id
                    try:
                        provider_id = email_service.send_smtp_email(
                            recipient_email=u_email,
                            subject=subj,
                            html_content=html_body,
                            text_content=text_body,
                        )
                        e_log.status = EmailLogStatus.SENT.value
                        e_log.sent_at = datetime.now(UTC)
                        e_log.provider_message_id = provider_id
                    except Exception as exc:
                        e_log.status = EmailLogStatus.FAILED.value
                        e_log.error_message = str(exc)[:300]

            esc_row = EscalationLog(
                tenant_id=tenant_id,
                rule_code=rule_code,
                escalation_level=level,
                entity_type=entity_type,
                entity_id=entity_id,
                entity_reference=entity_reference,
                current_status=current_status,
                threshold_hours=threshold_hours,
                elapsed_hours=round(elapsed_hours, 2),
                escalated_to_role=target_role,
                escalated_to_user_id=primary_uid,
                triggered_by_user_id=triggered_by_user_id,
                notification_id=primary_notif_id,
                email_log_id=primary_email_id,
                channels_dispatched=channels,
                is_resolved=False,
                remarks=f"Automated SLA escalation ({elapsed_hours:.1f}h > {threshold_hours}h)",
            )
            db.add(esc_row)
            created_logs.append(esc_row)
            recent_cooldown_keys.add((rule_code, entity_id))

            if recipients:
                await ws_broker.broadcast_to_users(
                    tenant_id=tenant_id,
                    user_ids=[u[0] for u in recipients],
                    payload={
                        "type": "escalation",
                        "event_code": rule_code,
                        "severity": severity,
                        "title": f"SLA Breach ({level}): {stage_label}",
                        "entity_id": str(entity_id),
                        "entity_reference": entity_reference,
                        "action_url": action_url,
                    },
                )

        # 1. Level 1: Technical Review overdue (> 24h) -> Section Head
        tech_cutoff = now - timedelta(hours=rules.technical_review_overdue_hours)
        overdue_tech = (
            (
                await db.execute(
                    select(DatasheetRecord).where(
                        DatasheetRecord.tenant_id == tenant_id,
                        DatasheetRecord.status == "SUBMITTED",
                        func.coalesce(DatasheetRecord.submitted_at, DatasheetRecord.created_at)
                        <= tech_cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )
        for ds in overdue_tech:
            ref_dt = ds.submitted_at or ds.created_at
            elapsed = (now - ref_dt).total_seconds() / 3600.0
            before_cnt = len(created_logs)
            await _emit_escalation(
                rule_code="SLA_ESCALATION_TECHNICAL_REVIEW",
                level="LEVEL_1",
                stage_label="Technical Review",
                entity_type="DATASHEET",
                entity_id=ds.id,
                entity_reference=f"DS-{str(ds.id)[:8].upper()}",
                current_status=ds.status,
                threshold_hours=rules.technical_review_overdue_hours,
                elapsed_hours=elapsed,
                target_role="SECTION_HEAD",
                severity="WARNING",
                action_url="/lab/notifications",
            )
            if len(created_logs) > before_cnt:
                tech_count += 1

        # 2. Level 2: Quality Verification overdue (> 48h) -> Quality Manager
        qm_cutoff = now - timedelta(hours=rules.quality_verification_overdue_hours)
        overdue_qm = (
            (
                await db.execute(
                    select(DatasheetRecord).where(
                        DatasheetRecord.tenant_id == tenant_id,
                        DatasheetRecord.status == "APPROVED",
                        func.coalesce(
                            DatasheetRecord.approved_at,
                            DatasheetRecord.updated_at,
                            DatasheetRecord.submitted_at,
                            DatasheetRecord.created_at,
                        )
                        <= qm_cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )
        for ds in overdue_qm:
            ref_dt = ds.approved_at or ds.updated_at or ds.submitted_at or ds.created_at
            elapsed = (now - ref_dt).total_seconds() / 3600.0
            before_cnt = len(created_logs)
            await _emit_escalation(
                rule_code="SLA_ESCALATION_QUALITY_VERIFICATION",
                level="LEVEL_2",
                stage_label="Quality Manager Verification",
                entity_type="DATASHEET",
                entity_id=ds.id,
                entity_reference=f"DS-{str(ds.id)[:8].upper()}",
                current_status=ds.status,
                threshold_hours=rules.quality_verification_overdue_hours,
                elapsed_hours=elapsed,
                target_role="QUALITY_MANAGER",
                severity="HIGH",
                action_url="/lab/notifications",
            )
            if len(created_logs) > before_cnt:
                qm_count += 1

        # 3. Level 3: Report Release overdue (> 72h) -> Lab Director
        rel_cutoff = now - timedelta(hours=rules.report_release_overdue_hours)
        overdue_reports = (
            (
                await db.execute(
                    select(TestReport).where(
                        TestReport.tenant_id == tenant_id,
                        TestReport.status.in_(("PENDING_SIGNATORY", "SIGNED", "PENDING_RELEASE")),
                        func.coalesce(
                            TestReport.submitted_for_release_at,
                            TestReport.submitted_for_signatory_at,
                            TestReport.generated_at,
                            TestReport.created_at,
                        )
                        <= rel_cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )
        for rep in overdue_reports:
            ref_dt = (
                rep.submitted_for_release_at
                or rep.submitted_for_signatory_at
                or rep.generated_at
                or rep.created_at
            )
            elapsed = (now - ref_dt).total_seconds() / 3600.0
            before_cnt = len(created_logs)
            await _emit_escalation(
                rule_code="SLA_ESCALATION_REPORT_RELEASE",
                level="LEVEL_3",
                stage_label="Report Authorization & Release",
                entity_type="TEST_REPORT",
                entity_id=rep.id,
                entity_reference=rep.ulr_number,
                current_status=rep.status,
                threshold_hours=rules.report_release_overdue_hours,
                elapsed_hours=elapsed,
                target_role="LAB_DIRECTOR",
                severity="CRITICAL",
                action_url="/lab/reports/release-queue",
            )
            if len(created_logs) > before_cnt:
                release_count += 1

        await db.flush()
        return RunEscalationSweepResponse(
            evaluated_at=now,
            technical_review_escalations=tech_count,
            quality_verification_escalations=qm_count,
            report_release_escalations=release_count,
            auto_resolved_count=auto_resolved,
            total_escalations_triggered=len(created_logs),
            created_logs=[_serialize_escalation(item) for item in created_logs],
        )

    @classmethod
    async def list_user_notifications(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        unread_only: bool = False,
        severity: str | None = None,
        event_code: str | None = None,
        include_all_tenant: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> NotificationListResponse:
        await set_tenant_context(db, tenant_id)
        base_filter = [InAppNotification.tenant_id == tenant_id]
        if not include_all_tenant:
            base_filter.append(
                or_(
                    InAppNotification.recipient_user_id == user_id,
                    InAppNotification.recipient_user_id.is_(None),
                )
            )

        unread_count = int(
            (
                await db.execute(
                    select(func.count(InAppNotification.id)).where(
                        *base_filter, InAppNotification.is_read.is_(False)
                    )
                )
            ).scalar()
            or 0
        )

        stmt_filters = list(base_filter)
        if unread_only:
            stmt_filters.append(InAppNotification.is_read.is_(False))
        if severity:
            stmt_filters.append(InAppNotification.severity == severity.upper())
        if event_code:
            stmt_filters.append(InAppNotification.event_code == event_code.upper())

        total = int(
            (
                await db.execute(select(func.count(InAppNotification.id)).where(*stmt_filters))
            ).scalar()
            or 0
        )
        rows = (
            (
                await db.execute(
                    select(InAppNotification)
                    .where(*stmt_filters)
                    .order_by(InAppNotification.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return NotificationListResponse(
            items=[_serialize_notification(r) for r in rows],
            total=total,
            unread_count=unread_count,
            page=page,
            page_size=page_size,
        )

    @classmethod
    async def mark_notification_read(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        notification_id: uuid.UUID,
    ) -> MarkNotificationsReadResponse:
        await set_tenant_context(db, tenant_id)
        now = datetime.now(UTC)
        notif = (
            await db.execute(
                select(InAppNotification).where(
                    InAppNotification.tenant_id == tenant_id,
                    InAppNotification.id == notification_id,
                    InAppNotification.recipient_user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        updated = 0
        if notif is not None and not notif.is_read:
            notif.is_read = True
            notif.read_at = now
            notif.read_by_user_id = user_id
            updated = 1
            await db.flush()

        unread_count = int(
            (
                await db.execute(
                    select(func.count(InAppNotification.id)).where(
                        InAppNotification.tenant_id == tenant_id,
                        InAppNotification.recipient_user_id == user_id,
                        InAppNotification.is_read.is_(False),
                    )
                )
            ).scalar()
            or 0
        )
        return MarkNotificationsReadResponse(updated_count=updated, unread_count=unread_count)

    @classmethod
    async def mark_all_notifications_read(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> MarkNotificationsReadResponse:
        await set_tenant_context(db, tenant_id)
        now = datetime.now(UTC)
        res = await db.execute(
            update(InAppNotification)
            .where(
                InAppNotification.tenant_id == tenant_id,
                InAppNotification.recipient_user_id == user_id,
                InAppNotification.is_read.is_(False),
            )
            .values(is_read=True, read_at=now, read_by_user_id=user_id)
        )
        await db.flush()
        return MarkNotificationsReadResponse(
            updated_count=int(getattr(res, "rowcount", 0) or 0),
            unread_count=0,
        )

    @classmethod
    async def list_escalation_logs(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        rule_code: str | None = None,
        is_resolved: bool | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> EscalationLogListResponse:
        await set_tenant_context(db, tenant_id)
        filters = [EscalationLog.tenant_id == tenant_id]
        if rule_code:
            filters.append(EscalationLog.rule_code == rule_code)
        if is_resolved is not None:
            filters.append(EscalationLog.is_resolved.is_(is_resolved))

        total = int(
            (await db.execute(select(func.count(EscalationLog.id)).where(*filters))).scalar() or 0
        )
        open_count = int(
            (
                await db.execute(
                    select(func.count(EscalationLog.id)).where(
                        EscalationLog.tenant_id == tenant_id,
                        EscalationLog.is_resolved.is_(False),
                    )
                )
            ).scalar()
            or 0
        )
        rows = (
            (
                await db.execute(
                    select(EscalationLog)
                    .where(*filters)
                    .order_by(EscalationLog.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return EscalationLogListResponse(
            items=[_serialize_escalation(r) for r in rows],
            total=total,
            open_count=open_count,
            page=page,
            page_size=page_size,
        )
