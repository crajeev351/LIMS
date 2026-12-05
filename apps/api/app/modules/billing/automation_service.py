"""Module 9 Part L9.14 — Notifications, Templates, Sanitization & Scheduled Automations."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.billing.automation_schemas import (
    AutomationPolicyResponse,
    AutomationPolicyUpdateRequest,
    DispatchBillingEventResult,
    GatewayReconciliationSweepResponse,
    MonthlyClosingSummaryResponse,
    OverdueReminderSweepResponse,
    QuotationExpirySweepResponse,
)
from app.modules.billing.document_utils import (
    get_workflow_state,
    validate_workflow_transition,
)
from app.modules.billing.invoice_service import InvoiceService
from app.modules.billing.models_ledger import (
    Invoice,
    Payment,
    PaymentWebhookEvent,
    Quotation,
)
from app.modules.billing.reporting_service import FinancialReportingService
from app.modules.billing.seed_service import (
    ensure_billing_notification_templates,
    load_policies_and_labels_catalogue,
)
from app.modules.common.enums import EmailLogStatus
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.notifications.escalation_service import NotificationEscalationService
from app.modules.scheduling.models import (
    InAppNotification,
    NotificationTemplate,
    WorkflowStateDefinition,
)
from app.modules.users.models import UserTenantMembership


class _SafeFormatDict(dict[str, Any]):
    """Graceful format dict returning placeholder braces for omitted keys."""

    def __missing__(self, key: str) -> str:
        return f"{{{key}}}"


def _render_template(template_str: str, ctx: dict[str, Any]) -> str:
    safe_map = _SafeFormatDict({k: "" if v is None else str(v) for k, v in ctx.items()})
    return template_str.format_map(safe_map)


class BillingAutomationService:
    """Tenant-aware billing notification dispatcher and clock-injectable automation engine."""

    @staticmethod
    async def _resolve_datetime_and_currency(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        clock: datetime | None = None,
    ) -> tuple[datetime, date, str]:
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        tz_name = settings.timezone if settings and settings.timezone else "UTC"
        currency = settings.currency_code if settings and settings.currency_code else ""
        if not currency:
            raise ValidationError(
                "Laboratory operational currency setting must be configured before running billing automations."
            )
        base_dt = clock or datetime.now(UTC)
        if base_dt.tzinfo is None:
            base_dt = base_dt.replace(tzinfo=UTC)
        try:
            local_dt = base_dt.astimezone(ZoneInfo(tz_name))
        except Exception:
            local_dt = base_dt.astimezone(UTC)
        return base_dt, local_dt.date(), currency

    @staticmethod
    async def get_automation_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> AutomationPolicyResponse:
        catalogue = await load_policies_and_labels_catalogue()
        defaults = dict(catalogue.get("default_automation_policy", {}))
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        if settings and isinstance(settings.custom_settings, dict):
            override = settings.custom_settings.get("automation_policy")
            if isinstance(override, dict):
                defaults.update(override)
        return AutomationPolicyResponse(
            quotation_expiry_warning_days=[
                int(d) for d in defaults.get("quotation_expiry_warning_days", [])
            ],
            overdue_reminder_intervals_days=[
                int(d) for d in defaults.get("overdue_reminder_intervals_days", [])
            ],
            overdue_escalate_day_threshold=int(defaults.get("overdue_escalate_day_threshold", 0)),
            gateway_pending_lookback_hours=int(defaults.get("gateway_pending_lookback_hours", 0)),
            gateway_reconciliation_batch_limit=int(
                defaults.get("gateway_reconciliation_batch_limit", 0)
            ),
            monthly_summary_auto_send=bool(defaults.get("monthly_summary_auto_send", True)),
            customer_whatsapp_enabled=bool(defaults.get("customer_whatsapp_enabled", True)),
            auto_create_invoice_on_trigger=bool(
                defaults.get("auto_create_invoice_on_trigger", True)
            ),
            auto_issue_invoice_on_trigger=bool(defaults.get("auto_issue_invoice_on_trigger", True)),
            default_gst_applicable=bool(defaults.get("default_gst_applicable", True)),
            internal_note_strip_fields=[
                str(f) for f in defaults.get("internal_note_strip_fields", [])
            ],
        )

    @staticmethod
    async def update_automation_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: AutomationPolicyUpdateRequest,
    ) -> AutomationPolicyResponse:
        await set_tenant_context(db, tenant_id)
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        if not settings:
            raise ValidationError("Laboratory operational settings not found for tenant.")

        before_state = (
            await BillingAutomationService.get_automation_policy(db, tenant_id)
        ).model_dump()
        new_policy = payload.model_dump(exclude={"change_reason"})
        merged = dict(settings.custom_settings or {})
        merged["automation_policy"] = new_policy
        settings.custom_settings = merged
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="BILLING_AUTOMATION_POLICY",
            entity_id=settings.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before_state,
            after_state=new_policy,
            change_reason=payload.change_reason or "Updated billing automation policy",
        )
        return AutomationPolicyResponse(**new_policy)

    @staticmethod
    def sanitize_customer_context(
        context_data: dict[str, Any],
        strip_fields: list[str],
    ) -> dict[str, Any]:
        """Remove all internal/staff-only keys from customer-facing message contexts."""
        forbidden_tokens = {f.strip().lower() for f in strip_fields if f and f.strip()}
        sanitized: dict[str, Any] = {}
        for k, v in context_data.items():
            key_low = str(k).strip().lower()
            if key_low.startswith("internal_") or key_low.startswith("_"):
                continue
            if key_low in forbidden_tokens or any(tok in key_low for tok in forbidden_tokens):
                continue
            if isinstance(v, dict):
                sanitized[k] = BillingAutomationService.sanitize_customer_context(v, strip_fields)
            else:
                sanitized[k] = v
        return sanitized

    @staticmethod
    async def _resolve_template(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        event_code: str,
        channel: str,
    ) -> NotificationTemplate | None:
        code_up = event_code.strip().upper()
        chan_up = channel.strip().upper()
        tpl = await db.scalar(
            select(NotificationTemplate)
            .where(
                NotificationTemplate.event_code == code_up,
                NotificationTemplate.channel == chan_up,
                NotificationTemplate.is_active.is_(True),
                or_(
                    NotificationTemplate.tenant_id == tenant_id,
                    NotificationTemplate.tenant_id.is_(None),
                ),
            )
            .order_by(NotificationTemplate.tenant_id.desc().nullslast())
            .limit(1)
        )
        if tpl is None:
            await ensure_billing_notification_templates(db)
            tpl = await db.scalar(
                select(NotificationTemplate)
                .where(
                    NotificationTemplate.event_code == code_up,
                    NotificationTemplate.channel == chan_up,
                    NotificationTemplate.is_active.is_(True),
                    or_(
                        NotificationTemplate.tenant_id == tenant_id,
                        NotificationTemplate.tenant_id.is_(None),
                    ),
                )
                .order_by(NotificationTemplate.tenant_id.desc().nullslast())
                .limit(1)
            )
        return tpl

    @staticmethod
    async def dispatch_billing_event(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        event_code: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None,
        recipient_user_ids: list[uuid.UUID] | None = None,
        action_url: str | None = None,
        context_data: dict[str, Any] | None = None,
        actor_user_id: uuid.UUID | None = None,
    ) -> DispatchBillingEventResult:
        """Render templates & dispatch multi-channel alerts with strict customer note stripping."""
        await set_tenant_context(db, tenant_id)
        code_up = event_code.strip().upper()
        catalogue = await load_policies_and_labels_catalogue()
        events_list = catalogue.get("notification_events", [])
        evt_def = next(
            (e for e in events_list if str(e.get("event_code", "")).upper() == code_up),
            None,
        )
        if not evt_def:
            raise ValidationError(f"Unknown billing notification event_code '{event_code}'.")

        policy = await BillingAutomationService.get_automation_policy(db, tenant_id)
        raw_ctx = dict(context_data or {})

        customer_obj: Customer | None = None
        if customer_id is not None:
            customer_obj = await db.scalar(
                select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
            )
            if customer_obj and "customer_name" not in raw_ctx:
                raw_ctx["customer_name"] = customer_obj.billing_name or customer_obj.name

        channels = [str(c).upper() for c in evt_def.get("channels", [])]
        audience = str(evt_def.get("audience", "STAFF")).upper()
        target_role = evt_def.get("target_role")
        severity = str(evt_def.get("severity", "INFO")).upper()

        staff_inapp_tpl = await BillingAutomationService._resolve_template(
            db, tenant_id, code_up, "IN_APP"
        )
        title_tpl = (
            staff_inapp_tpl.title_template
            if staff_inapp_tpl
            else str(evt_def.get("title_template", code_up))
        )
        body_tpl = (
            staff_inapp_tpl.body_template
            if staff_inapp_tpl
            else str(evt_def.get("body_template", ""))
        )
        staff_title = _render_template(title_tpl, raw_ctx)[:200]
        staff_body = _render_template(body_tpl, raw_ctx)

        staff_created = 0
        email_queued = 0
        whatsapp_sent = False
        customer_email_subject: str | None = None
        customer_email_body: str | None = None
        customer_wa_body: str | None = None

        lab = (
            await db.execute(
                select(Laboratory)
                .join(Tenant, Tenant.laboratory_id == Laboratory.id)
                .where(Tenant.id == tenant_id)
            )
        ).scalar_one_or_none()
        lab_id = lab.id if lab else None

        # 1. Staff notifications (IN_APP + optional staff EMAIL for STAFF-only alerts)
        staff_recipients = await NotificationEscalationService._resolve_target_users(
            db=db,
            tenant_id=tenant_id,
            target_role_code=target_role,
            explicit_user_ids=recipient_user_ids,
        )
        if "IN_APP" in channels and staff_recipients:
            for uid, u_email in staff_recipients:
                notif = InAppNotification(
                    tenant_id=tenant_id,
                    recipient_user_id=uid,
                    target_role_code=target_role,
                    event_code=code_up,
                    severity=severity,
                    title=staff_title,
                    message=staff_body,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    action_url=action_url,
                    channels_dispatched=channels,
                    metadata_json={
                        k: str(v) if isinstance(v, uuid.UUID | Decimal | date | datetime) else v
                        for k, v in raw_ctx.items()
                    },
                    is_read=False,
                )
                db.add(notif)
                staff_created += 1

                if audience == "STAFF" and "EMAIL" in channels and u_email:
                    db.add(
                        EmailLog(
                            recipient_email=u_email,
                            template_name=f"BILLING_{code_up}",
                            subject=staff_title,
                            laboratory_id=lab_id,
                            tenant_id=tenant_id,
                            status=EmailLogStatus.QUEUED.value,
                            retry_count=0,
                        )
                    )
                    email_queued += 1

        # 2. Customer notifications (strictly stripped of internal notes!)
        if audience in {"CUSTOMER", "BOTH"} and customer_obj is not None:
            public_ctx = BillingAutomationService.sanitize_customer_context(
                raw_ctx, policy.internal_note_strip_fields
            )
            cust_email_tpl = await BillingAutomationService._resolve_template(
                db, tenant_id, code_up, "EMAIL"
            )
            e_title_tpl = (
                cust_email_tpl.title_template
                if cust_email_tpl
                else str(evt_def.get("title_template", code_up))
            )
            e_body_tpl = (
                cust_email_tpl.body_template
                if cust_email_tpl
                else str(evt_def.get("body_template", ""))
            )
            customer_email_subject = _render_template(e_title_tpl, public_ctx)[:200]
            customer_email_body = _render_template(e_body_tpl, public_ctx)

            decrypted_email = CustomerCrypto.decrypt_field(customer_obj.encrypted_email)
            if "EMAIL" in channels and decrypted_email:
                db.add(
                    EmailLog(
                        recipient_email=decrypted_email.strip(),
                        template_name=f"BILLING_{code_up}",
                        subject=customer_email_subject,
                        laboratory_id=lab_id,
                        tenant_id=tenant_id,
                        status=EmailLogStatus.QUEUED.value,
                        retry_count=0,
                    )
                )
                email_queued += 1

            decrypted_mobile = CustomerCrypto.decrypt_field(customer_obj.encrypted_mobile)
            if "WHATSAPP" in channels and policy.customer_whatsapp_enabled and decrypted_mobile:
                wa_tpl_row = await BillingAutomationService._resolve_template(
                    db, tenant_id, code_up, "WHATSAPP"
                )
                wa_tpl = (
                    wa_tpl_row.body_template
                    if wa_tpl_row
                    else str(evt_def.get("whatsapp_template") or e_body_tpl)
                )
                if wa_tpl.strip():
                    customer_wa_body = _render_template(wa_tpl, public_ctx)
                    whatsapp_sent = True
                    eff_actor = actor_user_id or (
                        staff_recipients[0][0] if staff_recipients else None
                    )
                    if eff_actor is not None:
                        await ConfigurationAuditService.log_change(
                            db=db,
                            tenant_id=tenant_id,
                            entity_type="WHATSAPP_DISPATCH",
                            entity_id=entity_id or customer_obj.id,
                            action="DISPATCH",
                            changed_by_user_id=eff_actor,
                            after_state={
                                "event_code": code_up,
                                "customer_id": str(customer_obj.id),
                                "message": customer_wa_body,
                            },
                        )

        await db.flush()
        return DispatchBillingEventResult(
            event_code=code_up,
            staff_notifications_created=staff_created,
            email_logs_queued=email_queued,
            whatsapp_dispatched=whatsapp_sent,
            customer_email_subject=customer_email_subject,
            customer_email_body=customer_email_body,
            customer_whatsapp_body=customer_wa_body,
        )

    @staticmethod
    async def run_quotation_expiry_sweep(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        clock: datetime | None = None,
        actor_user_id: uuid.UUID | None = None,
        dry_run: bool = False,
    ) -> QuotationExpirySweepResponse:
        """Send upcoming quotation expiry warnings & expire overdue open quotations."""
        await set_tenant_context(db, tenant_id)
        _, lab_today, _ = await BillingAutomationService._resolve_datetime_and_currency(
            db, tenant_id, clock
        )
        policy = await BillingAutomationService.get_automation_policy(db, tenant_id)
        warning_days = set(policy.quotation_expiry_warning_days)

        non_terminal_states = list(
            (
                await db.scalars(
                    select(WorkflowStateDefinition.state_code).where(
                        or_(
                            WorkflowStateDefinition.tenant_id == tenant_id,
                            WorkflowStateDefinition.tenant_id.is_(None),
                        ),
                        WorkflowStateDefinition.workflow_code == "QUOTATION",
                        WorkflowStateDefinition.is_terminal.is_(False),
                    )
                )
            ).all()
        )
        open_quotes = list(
            (
                await db.scalars(
                    select(Quotation).where(
                        Quotation.tenant_id == tenant_id,
                        Quotation.status.in_(non_terminal_states or ["SENT"]),
                    )
                )
            ).all()
        )

        # Find configured financial-terminal expiry state dynamically via WorkflowStateDefinition
        expired_state_row = await db.scalar(
            select(WorkflowStateDefinition)
            .where(
                or_(
                    WorkflowStateDefinition.tenant_id == tenant_id,
                    WorkflowStateDefinition.tenant_id.is_(None),
                ),
                WorkflowStateDefinition.workflow_code == "QUOTATION",
                WorkflowStateDefinition.is_terminal.is_(True),
                WorkflowStateDefinition.allows_billing.is_(False),
                WorkflowStateDefinition.state_code == "EXPIRED",
            )
            .order_by(WorkflowStateDefinition.tenant_id.desc().nullslast())
            .limit(1)
        )
        expired_state_code = expired_state_row.state_code if expired_state_row else "EXPIRED"

        warnings_sent = 0
        expired_count = 0
        processed_ids: list[str] = []

        for q in open_quotes:
            days_remaining = (q.validity_date - lab_today).days
            q_state = await get_workflow_state(db, tenant_id, "QUOTATION", q.status)
            if days_remaining < 0:
                if not dry_run:
                    # Validate configured workflow transition if defined; skip non-transitionable states cleanly
                    try:
                        target_state = await validate_workflow_transition(
                            db,
                            tenant_id,
                            "QUOTATION",
                            q.status,
                            expired_state_code,
                        )
                    except ValidationError:
                        if not q_state.locks_editing:
                            continue
                        target_state = await get_workflow_state(
                            db, tenant_id, "QUOTATION", expired_state_code
                        )
                    q.status = target_state.state_code
                    if target_state.locks_editing:
                        q.is_locked = True
                    await db.flush()
                    await BillingAutomationService.dispatch_billing_event(
                        db,
                        tenant_id,
                        event_code="QUOTATION_EXPIRED",
                        entity_type="QUOTATION",
                        entity_id=q.id,
                        customer_id=q.customer_id,
                        actor_user_id=actor_user_id,
                        context_data={
                            "document_number": q.quotation_number,
                            "validity_date": q.validity_date.isoformat(),
                            "currency_code": q.currency_code,
                            "total_amount": str(q.total_payable_amount),
                            "status": q.status,
                        },
                    )
                expired_count += 1
                processed_ids.append(str(q.id))
            elif days_remaining in warning_days:
                if not dry_run:
                    existing_warn = await db.scalar(
                        select(InAppNotification.id).where(
                            InAppNotification.tenant_id == tenant_id,
                            InAppNotification.entity_id == q.id,
                            InAppNotification.event_code == "QUOTATION_EXPIRY_WARNING",
                        )
                    )
                    if existing_warn is not None:
                        continue
                    await BillingAutomationService.dispatch_billing_event(
                        db,
                        tenant_id,
                        event_code="QUOTATION_EXPIRY_WARNING",
                        entity_type="QUOTATION",
                        entity_id=q.id,
                        customer_id=q.customer_id,
                        actor_user_id=actor_user_id,
                        context_data={
                            "document_number": q.quotation_number,
                            "validity_date": q.validity_date.isoformat(),
                            "days_remaining": days_remaining,
                            "currency_code": q.currency_code,
                            "total_amount": str(q.total_payable_amount),
                        },
                    )
                warnings_sent += 1
                processed_ids.append(str(q.id))

        return QuotationExpirySweepResponse(
            evaluated_date=lab_today.isoformat(),
            warnings_sent=warnings_sent,
            expired_count=expired_count,
            processed_quotation_ids=processed_ids,
        )

    @staticmethod
    async def run_overdue_ageing_and_reminders(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        clock: datetime | None = None,
        actor_user_id: uuid.UUID | None = None,
        dry_run: bool = False,
    ) -> OverdueReminderSweepResponse:
        """Read-only overdue evaluation & multi-channel payment reminder dispatcher."""
        await set_tenant_context(db, tenant_id)
        _, lab_today, _ = await BillingAutomationService._resolve_datetime_and_currency(
            db, tenant_id, clock
        )
        policy = await BillingAutomationService.get_automation_policy(db, tenant_id)
        intervals = set(policy.overdue_reminder_intervals_days)
        escalate_day = policy.overdue_escalate_day_threshold

        locked_invs = list(
            (
                await db.scalars(
                    select(Invoice)
                    .where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.is_locked.is_(True),
                        Invoice.cancelled_at.is_(None),
                        Invoice.due_date < lab_today,
                    )
                    .order_by(Invoice.due_date.asc())
                )
            ).all()
        )
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, locked_invs)

        reminders_sent = 0
        escalations_sent = 0
        for inv in enriched:
            if inv.outstanding_amount <= Decimal("0.00"):
                continue
            days_overdue = (lab_today - inv.due_date).days
            if days_overdue <= 0:
                continue
            should_remind = days_overdue in intervals or days_overdue >= escalate_day
            if not should_remind:
                continue
            if not dry_run:
                await BillingAutomationService.dispatch_billing_event(
                    db,
                    tenant_id,
                    event_code="INVOICE_OVERDUE_REMINDER",
                    entity_type="TAX_INVOICE",
                    entity_id=inv.id,
                    customer_id=inv.customer_id,
                    actor_user_id=actor_user_id,
                    context_data={
                        "document_number": inv.invoice_number or inv.draft_reference,
                        "due_date": inv.due_date.isoformat(),
                        "days_overdue": days_overdue,
                        "currency_code": inv.currency_code,
                        "outstanding_amount": str(inv.outstanding_amount),
                    },
                )
            reminders_sent += 1
            if days_overdue >= escalate_day:
                escalations_sent += 1

        return OverdueReminderSweepResponse(
            evaluated_date=lab_today.isoformat(),
            evaluated_invoices=len(enriched),
            reminders_sent=reminders_sent,
            escalations_sent=escalations_sent,
            balance_mutated=False,
        )

    @staticmethod
    async def run_gateway_webhook_reconciliation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        clock: datetime | None = None,
        actor_user_id: uuid.UUID | None = None,
    ) -> GatewayReconciliationSweepResponse:
        """Reconcile pending/unmatched payment gateway webhook events safely."""
        await set_tenant_context(db, tenant_id)
        eval_dt, _, _ = await BillingAutomationService._resolve_datetime_and_currency(
            db, tenant_id, clock
        )
        policy = await BillingAutomationService.get_automation_policy(db, tenant_id)
        cutoff = eval_dt - timedelta(hours=policy.gateway_pending_lookback_hours)

        events = list(
            (
                await db.scalars(
                    select(PaymentWebhookEvent)
                    .where(
                        PaymentWebhookEvent.tenant_id == tenant_id,
                        PaymentWebhookEvent.created_at >= cutoff,
                        PaymentWebhookEvent.processing_status != "PROCESSED",
                    )
                    .order_by(PaymentWebhookEvent.created_at.asc())
                    .limit(policy.gateway_reconciliation_batch_limit)
                )
            ).all()
        )

        reconciled_ids: list[str] = []
        flagged = 0
        for evt in events:
            if evt.payment_id is not None and evt.signature_verified:
                pay = await db.scalar(
                    select(Payment).where(
                        Payment.tenant_id == tenant_id,
                        Payment.id == evt.payment_id,
                    )
                )
                if pay is not None:
                    evt.processing_status = "PROCESSED"
                    reconciled_ids.append(str(evt.id))
                    continue
            flagged += 1
            if evt.processing_status == "PENDING":
                evt.processing_status = "REQUIRES_REVIEW"
            await BillingAutomationService.dispatch_billing_event(
                db,
                tenant_id,
                event_code="PAYMENT_FAILED_OR_BOUNCED",
                entity_type="PAYMENT_WEBHOOK",
                entity_id=evt.id,
                actor_user_id=actor_user_id,
                context_data={
                    "document_number": evt.provider_event_id,
                    "currency_code": "",
                    "amount": "",
                    "customer_name": evt.provider_code,
                    "status": evt.processing_status,
                },
            )

        await db.flush()
        return GatewayReconciliationSweepResponse(
            evaluated_at=eval_dt.isoformat(),
            checked_events=len(events),
            flagged_unmatched=flagged,
            reconciled_ids=reconciled_ids,
        )

    @staticmethod
    async def run_monthly_closing_summary(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        clock: datetime | None = None,
        actor_user_id: uuid.UUID | None = None,
    ) -> MonthlyClosingSummaryResponse:
        """Compute financial closing summary for the simulated/active date and notify managers."""
        await set_tenant_context(db, tenant_id)
        _, lab_today, currency = await BillingAutomationService._resolve_datetime_and_currency(
            db, tenant_id, clock
        )
        kpis = await FinancialReportingService.get_dashboard_kpis(
            db, tenant_id, as_of_date=lab_today
        )
        period_label = lab_today.strftime("%Y-%m")
        month_expenses = next(
            (pt.expenses for pt in kpis.monthly_revenue_trend if pt.month_key == period_label),
            kpis.approved_expenses_fy,
        )
        res = await BillingAutomationService.dispatch_billing_event(
            db,
            tenant_id,
            event_code="MONTHLY_CLOSING_SUMMARY",
            entity_type="FINANCIAL_PERIOD",
            actor_user_id=actor_user_id,
            context_data={
                "period_label": period_label,
                "currency_code": currency,
                "total_billed": str(kpis.total_billed_this_month),
                "total_collected": str(kpis.total_collected_this_month),
                "total_outstanding": str(kpis.total_open_invoice_outstanding),
                "total_expenses": str(month_expenses),
            },
        )
        return MonthlyClosingSummaryResponse(
            evaluated_date=lab_today.isoformat(),
            period_label=period_label,
            currency_code=currency,
            total_billed=str(kpis.total_billed_this_month),
            total_collected=str(kpis.total_collected_this_month),
            total_outstanding=str(kpis.total_open_invoice_outstanding),
            total_expenses=str(month_expenses),
            notifications_created=res.staff_notifications_created,
        )


async def get_default_system_actor_id(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    """Resolve active initial admin / member user_id for automated audit entries."""
    uid = await db.scalar(
        select(UserTenantMembership.user_id)
        .where(
            UserTenantMembership.tenant_id == tenant_id,
            UserTenantMembership.status == "ACTIVE",
        )
        .order_by(
            UserTenantMembership.is_initial_admin.desc(),
            UserTenantMembership.created_at.asc(),
        )
        .limit(1)
    )
    return uid
