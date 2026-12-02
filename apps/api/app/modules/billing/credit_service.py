"""Module 9 Part L9.4 — Customer Credit Settings, Derived Exposure & Inward Credit Policy Hook."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.access_control.models import Role, UserRole
from app.modules.billing.credit_schemas import (
    CreditPolicyUpdateRequest,
    CustomerCreditSettingsUpdateRequest,
    CustomerCreditSummaryResponse,
    CustomerInvoiceTabItem,
    CustomerLedgerTabItem,
    CustomerPaymentTabItem,
    InwardCreditEvaluationResult,
)
from app.modules.billing.models_config import CreditPolicy
from app.modules.billing.models_ledger import (
    BillingLink,
    CreditNote,
    CustomerLedgerEntry,
    Invoice,
    Payment,
    PaymentAllocation,
)
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.catalogues.models import LaboratoryEnabledTest
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import Customer, CustomerActivityLog, PaymentTermMaster
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.scheduling.models import InAppNotification
from app.modules.users.models import UserTenantMembership

_ZERO = Decimal("0.00")


class CreditControlService:
    """Authoritative credit policy enforcement & derived exposure calculations."""

    @staticmethod
    async def get_credit_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> CreditPolicy:
        policy = await db.scalar(select(CreditPolicy).where(CreditPolicy.tenant_id == tenant_id))
        if not policy:
            catalogue = await load_policies_and_labels_catalogue()
            default_cfg = catalogue.get("default_credit_policy", {})
            policy = CreditPolicy(
                tenant_id=tenant_id,
                limit_exceeded_action=str(default_cfg.get("limit_exceeded_action", "WARN")),
                check_on_inward_create=bool(default_cfg.get("check_on_inward_create", True)),
                check_on_inward_accept=bool(default_cfg.get("check_on_inward_accept", True)),
                require_reason_for_override=bool(
                    default_cfg.get("require_reason_for_override", True)
                ),
                alert_accounts_manager=bool(default_cfg.get("alert_accounts_manager", True)),
                is_active=True,
            )
            db.add(policy)
            await db.flush()
        return policy

    @staticmethod
    async def update_credit_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CreditPolicyUpdateRequest,
    ) -> CreditPolicy:
        policy = await CreditControlService.get_credit_policy(db, tenant_id)
        before = {
            "limit_exceeded_action": policy.limit_exceeded_action,
            "check_on_inward_create": policy.check_on_inward_create,
            "check_on_inward_accept": policy.check_on_inward_accept,
        }
        policy.limit_exceeded_action = payload.limit_exceeded_action
        policy.check_on_inward_create = payload.check_on_inward_create
        policy.check_on_inward_accept = payload.check_on_inward_accept
        policy.require_reason_for_override = payload.require_reason_for_override
        policy.alert_accounts_manager = payload.alert_accounts_manager
        policy.updated_by = user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CREDIT_POLICY",
            entity_id=policy.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "limit_exceeded_action": policy.limit_exceeded_action,
                "check_on_inward_create": policy.check_on_inward_create,
                "check_on_inward_accept": policy.check_on_inward_accept,
                "require_reason_for_override": policy.require_reason_for_override,
                "alert_accounts_manager": policy.alert_accounts_manager,
            },
            change_reason=payload.change_reason,
        )
        return policy

    @staticmethod
    async def get_customer_credit_summary(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> CustomerCreditSummaryResponse:
        customer = await db.scalar(
            select(Customer).where(
                Customer.id == customer_id,
                Customer.tenant_id == tenant_id,
                Customer.deleted_at.is_(None),
            )
        )
        if not customer:
            raise NotFoundError(f"Customer '{customer_id}' was not found.")

        policy = await CreditControlService.get_credit_policy(db, tenant_id)
        op_settings = await db.scalar(
            select(LaboratoryOperationalSettings)
            .where(LaboratoryOperationalSettings.tenant_id == tenant_id)
            .limit(1)
        )
        lab_tz = op_settings.timezone if op_settings and op_settings.timezone else "UTC"
        today_local = datetime.now(ZoneInfo(lab_tz)).date()
        currency_code = (
            op_settings.currency_code
            if op_settings and op_settings.currency_code
            else customer.currency
        )

        # Effective payment term days
        term_code: str | None = None
        term_days = 0
        if customer.payment_term_id is not None:
            term = await db.scalar(
                select(PaymentTermMaster).where(PaymentTermMaster.id == customer.payment_term_id)
            )
            if term:
                term_code = term.code
                term_days = term.credit_days
        eff_days = (
            customer.credit_period_days_override
            if customer.credit_period_days_override is not None
            else term_days
        )

        # 1. Authoritative ledger balance = SUM(debit - credit)
        ledger_sums = (
            await db.execute(
                select(
                    func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                    func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                ).where(
                    CustomerLedgerEntry.tenant_id == tenant_id,
                    CustomerLedgerEntry.customer_id == customer_id,
                )
            )
        ).one()
        ledger_net = Decimal(str(ledger_sums[0])) - Decimal(str(ledger_sums[1]))
        outstanding_balance = max(_ZERO, ledger_net)
        advance_balance = max(_ZERO, -ledger_net)

        # 2. Overdue balance derived from locked open invoices past due_date minus allocations/credit notes
        open_overdue_invs = list(
            (
                await db.scalars(
                    select(Invoice).where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.customer_id == customer_id,
                        Invoice.is_locked.is_(True),
                        Invoice.cancelled_at.is_(None),
                        Invoice.due_date < today_local,
                    )
                )
            ).all()
        )
        overdue_balance = _ZERO
        if open_overdue_invs:
            inv_ids = [inv.id for inv in open_overdue_invs]
            alloc_rows = (
                await db.execute(
                    select(
                        PaymentAllocation.invoice_id,
                        func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO),
                    )
                    .where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.invoice_id.in_(inv_ids),
                        PaymentAllocation.is_reversed.is_(False),
                    )
                    .group_by(PaymentAllocation.invoice_id)
                )
            ).all()
            alloc_by_inv = {r[0]: Decimal(str(r[1])) for r in alloc_rows}

            cn_rows = (
                await db.execute(
                    select(
                        CreditNote.original_invoice_id,
                        func.coalesce(func.sum(CreditNote.total_amount), _ZERO),
                    )
                    .where(
                        CreditNote.tenant_id == tenant_id,
                        CreditNote.original_invoice_id.in_(inv_ids),
                        CreditNote.is_locked.is_(True),
                    )
                    .group_by(CreditNote.original_invoice_id)
                )
            ).all()
            cn_by_inv = {r[0]: Decimal(str(r[1])) for r in cn_rows}

            for inv in open_overdue_invs:
                settled = alloc_by_inv.get(inv.id, _ZERO) + cn_by_inv.get(inv.id, _ZERO)
                overdue_balance += max(_ZERO, inv.total_amount - settled)

        # 3. Open unbilled pending inward exposure
        billed_irt_subq = select(BillingLink.source_id).where(
            BillingLink.tenant_id == tenant_id,
            BillingLink.source_type == "INWARD_REQUESTED_TEST",
            BillingLink.is_active_invoice_bill.is_(True),
            BillingLink.invoice_item_id.is_not(None),
        )
        inw_rows = (
            await db.execute(
                select(InwardRequestedTest.quoted_price, LaboratoryEnabledTest.standard_price)
                .join(Sample, InwardRequestedTest.sample_id == Sample.id)
                .join(InwardItem, Sample.inward_item_id == InwardItem.id)
                .join(InwardEntry, InwardItem.inward_entry_id == InwardEntry.id)
                .join(
                    LaboratoryEnabledTest,
                    InwardRequestedTest.lab_test_id == LaboratoryEnabledTest.id,
                )
                .where(
                    InwardEntry.tenant_id == tenant_id,
                    InwardEntry.customer_id == customer_id,
                    InwardEntry.deleted_at.is_(None),
                    InwardEntry.status.notin_(("REJECTED", "CANCELLED")),
                    InwardRequestedTest.status != "CANCELLED",
                    InwardRequestedTest.id.notin_(billed_irt_subq),
                )
            )
        ).all()
        open_inward_val = _ZERO
        for q_price, std_price in inw_rows:
            line_price = q_price if q_price and q_price > _ZERO else std_price
            open_inward_val += Decimal(str(line_price or _ZERO))

        total_exposure = outstanding_balance + open_inward_val
        has_limit = customer.credit_limit > _ZERO
        available_credit = (customer.credit_limit - total_exposure) if has_limit else None
        limit_exceeded = bool(
            customer.credit_hold_status in ("ON_HOLD", "CREDIT_BLOCKED")
            or (has_limit and total_exposure > customer.credit_limit)
        )

        return CustomerCreditSummaryResponse(
            customer_id=customer.id,
            customer_code=customer.customer_code,
            customer_name=customer.name,
            billing_name=customer.billing_name,
            state_code=customer.state_code,
            currency_code=currency_code,
            payment_term_code=term_code,
            effective_credit_days=eff_days,
            credit_limit=customer.credit_limit,
            credit_period_days_override=customer.credit_period_days_override,
            credit_hold_status=customer.credit_hold_status,
            outstanding_balance=outstanding_balance,
            overdue_balance=overdue_balance,
            advance_balance=advance_balance,
            open_pending_inward_value=open_inward_val,
            total_exposure=total_exposure,
            available_credit=available_credit,
            is_credit_limit_exceeded=limit_exceeded,
            policy_action=policy.limit_exceeded_action,
        )

    @staticmethod
    async def update_customer_credit_settings(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        customer_id: uuid.UUID,
        payload: CustomerCreditSettingsUpdateRequest,
    ) -> CustomerCreditSummaryResponse:
        customer = await db.scalar(
            select(Customer).where(
                Customer.id == customer_id,
                Customer.tenant_id == tenant_id,
                Customer.deleted_at.is_(None),
            )
        )
        if not customer:
            raise NotFoundError(f"Customer '{customer_id}' was not found.")

        before = {
            "credit_limit": str(customer.credit_limit),
            "credit_period_days_override": customer.credit_period_days_override,
            "credit_hold_status": customer.credit_hold_status,
            "state_code": customer.state_code,
            "billing_name": customer.billing_name,
        }
        if payload.billing_name is not None:
            customer.billing_name = payload.billing_name.strip() or None
        if payload.state_code is not None:
            customer.state_code = payload.state_code.strip() or None
        if payload.credit_limit is not None:
            customer.credit_limit = payload.credit_limit
        if payload.credit_period_days_override is not None:
            customer.credit_period_days_override = payload.credit_period_days_override
        if payload.credit_hold_status is not None:
            customer.credit_hold_status = payload.credit_hold_status
        if payload.payment_term_code is not None:
            term = await db.scalar(
                select(PaymentTermMaster).where(
                    PaymentTermMaster.code == payload.payment_term_code.strip().upper(),
                    or_(
                        PaymentTermMaster.tenant_id.is_(None),
                        PaymentTermMaster.tenant_id == tenant_id,
                    ),
                )
            )
            if not term:
                raise NotFoundError(
                    f"Payment term code '{payload.payment_term_code}' was not found."
                )
            customer.payment_term_id = term.id

        after = {
            "credit_limit": str(customer.credit_limit),
            "credit_period_days_override": customer.credit_period_days_override,
            "credit_hold_status": customer.credit_hold_status,
            "state_code": customer.state_code,
            "billing_name": customer.billing_name,
        }
        db.add(
            CustomerActivityLog(
                tenant_id=tenant_id,
                customer_id=customer.id,
                actor_id=user_id,
                action="CREDIT_SETTINGS_UPDATED",
                details={"before": before, "after": after, "reason": payload.reason},
            )
        )
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CUSTOMER_CREDIT_SETTINGS",
            entity_id=customer.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state=after,
            change_reason=payload.reason,
        )
        return await CreditControlService.get_customer_credit_summary(db, tenant_id, customer_id)

    @staticmethod
    async def _send_accounts_manager_credit_alert(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        customer_name: str,
        title: str,
        message: str,
    ) -> None:
        recipient_rows = (
            (
                await db.execute(
                    select(UserTenantMembership.user_id)
                    .join(UserRole, UserRole.membership_id == UserTenantMembership.id)
                    .join(Role, UserRole.role_id == Role.id)
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.status == "ACTIVE",
                        or_(
                            Role.code.like("ACCOUNTS_MGR%"),
                            Role.code.like("LAB_ADMIN%"),
                            UserTenantMembership.is_initial_admin.is_(True),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        unique_recipients = set(recipient_rows)
        for uid in unique_recipients:
            db.add(
                InAppNotification(
                    tenant_id=tenant_id,
                    recipient_user_id=uid,
                    event_code="CUSTOMER_CREDIT_LIMIT_ALERT",
                    target_role_code="ACCOUNTS_MGR",
                    severity="WARNING",
                    title=title,
                    message=f"{customer_name}: {message}",
                    entity_type="CUSTOMER",
                    entity_id=customer_id,
                    channels_dispatched=["IN_APP"],
                )
            )

    @staticmethod
    async def user_has_credit_override_permission(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Resolve whether a tenant user holds billing credit-override authority."""
        from app.modules.access_control.enums import PermissionAction, PermissionModule
        from app.modules.access_control.permission_engine import get_permission_engine

        membership = await db.scalar(
            select(UserTenantMembership).where(
                UserTenantMembership.tenant_id == tenant_id,
                UserTenantMembership.user_id == user_id,
                UserTenantMembership.status == "ACTIVE",
            )
        )
        if not membership:
            return False
        effective = await get_permission_engine().get_effective_permissions(
            db=db,
            membership_id=membership.id,
            tenant_id=tenant_id,
            permission_version=membership.permission_version,
        )
        return bool(
            effective.has_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
            or effective.has_permission(PermissionModule.BILLING.value, "override_credit")
        )

    @staticmethod
    async def evaluate_inward_credit_hook(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        stage: str,
        incremental_amount: Decimal = _ZERO,
        override_credit_limit: bool = False,
        override_reason: str | None = None,
        can_override_credit: bool = False,
    ) -> InwardCreditEvaluationResult:
        """Evaluate laboratory CreditPolicy before inward creation or quality acceptance."""
        policy = await CreditControlService.get_credit_policy(db, tenant_id)
        summary = await CreditControlService.get_customer_credit_summary(db, tenant_id, customer_id)

        stage_enabled = (
            policy.check_on_inward_create
            if stage == "INWARD_CREATE"
            else policy.check_on_inward_accept
        )
        if not policy.is_active or not stage_enabled:
            return InwardCreditEvaluationResult(summary=summary)

        projected = summary.total_exposure + max(_ZERO, incremental_amount)
        is_hold = summary.credit_hold_status in ("ON_HOLD", "CREDIT_BLOCKED")
        is_over_limit = summary.credit_limit > _ZERO and projected > summary.credit_limit
        triggered = is_hold or is_over_limit

        if not triggered:
            return InwardCreditEvaluationResult(summary=summary)

        reason_label = (
            f"Customer credit status is '{summary.credit_hold_status}'"
            if is_hold
            else (
                f"Projected exposure ({projected} {summary.currency_code}) exceeds "
                f"credit limit ({summary.credit_limit} {summary.currency_code})"
            )
        )

        eff_action = (
            "BLOCK"
            if summary.credit_hold_status == "CREDIT_BLOCKED"
            else policy.limit_exceeded_action
        )

        if override_credit_limit:
            if not can_override_credit:
                raise ForbiddenError(
                    "Permission denied: overriding customer credit hold/limit requires credit override approval privilege."
                )
            if policy.require_reason_for_override and (
                not override_reason or len(override_reason.strip()) < 5
            ):
                raise ValidationError(
                    "A written override reason (at least 5 characters) is required when overriding credit limits."
                )
            db.add(
                CustomerActivityLog(
                    tenant_id=tenant_id,
                    customer_id=customer_id,
                    actor_id=actor_id,
                    action="CREDIT_LIMIT_OVERRIDDEN",
                    details={
                        "stage": stage,
                        "projected_exposure": str(projected),
                        "credit_limit": str(summary.credit_limit),
                        "reason": override_reason,
                    },
                )
            )
            await ConfigurationAuditService.log_change(
                db=db,
                tenant_id=tenant_id,
                entity_type="CREDIT_OVERRIDE",
                entity_id=customer_id,
                action="OVERRIDE",
                changed_by_user_id=actor_id,
                after_state={"stage": stage, "projected_exposure": str(projected)},
                change_reason=override_reason,
            )
            if policy.alert_accounts_manager:
                await CreditControlService._send_accounts_manager_credit_alert(
                    db,
                    tenant_id,
                    customer_id,
                    summary.customer_name,
                    "Credit Limit Override Used",
                    f"{reason_label}. Overridden at {stage}. Reason: {override_reason}",
                )
            return InwardCreditEvaluationResult(
                credit_limit_exceeded=True,
                action_applied="OVERRIDE",
                override_used=True,
                warning_message=f"Credit override applied: {reason_label}",
                summary=summary,
            )

        if eff_action == "NONE":
            return InwardCreditEvaluationResult(
                credit_limit_exceeded=True,
                action_applied="NONE",
                summary=summary,
            )

        if policy.alert_accounts_manager:
            await CreditControlService._send_accounts_manager_credit_alert(
                db,
                tenant_id,
                customer_id,
                summary.customer_name,
                "Customer Credit Threshold Reached",
                f"{reason_label} at {stage} (policy action: {eff_action}).",
            )

        if eff_action == "WARN":
            return InwardCreditEvaluationResult(
                credit_limit_exceeded=True,
                action_applied="WARN",
                warning_message=f"Credit warning: {reason_label}.",
                summary=summary,
            )

        if eff_action == "MOVE_TO_ON_HOLD":
            return InwardCreditEvaluationResult(
                credit_limit_exceeded=True,
                action_applied="MOVE_TO_ON_HOLD",
                move_to_on_hold=True,
                warning_message=f"Moved to ON_HOLD due to credit policy: {reason_label}.",
                summary=summary,
            )

        # BLOCK
        raise ValidationError(
            f"Credit limit policy blocked {stage}: {reason_label}. Supply authorized credit override or clear overdue balance."
        )

    # ------------------------------------------------------------------
    # Customer Profile Billing Tabs Queries (Invoices, Payments, Ledger)
    # ------------------------------------------------------------------

    @staticmethod
    async def list_customer_invoices(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> list[CustomerInvoiceTabItem]:
        invs = list(
            (
                await db.scalars(
                    select(Invoice)
                    .where(Invoice.tenant_id == tenant_id, Invoice.customer_id == customer_id)
                    .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc())
                )
            ).all()
        )
        if not invs:
            return []
        inv_ids = [i.id for i in invs]
        alloc_rows = (
            await db.execute(
                select(
                    PaymentAllocation.invoice_id,
                    func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO),
                )
                .where(
                    PaymentAllocation.tenant_id == tenant_id,
                    PaymentAllocation.invoice_id.in_(inv_ids),
                    PaymentAllocation.is_reversed.is_(False),
                )
                .group_by(PaymentAllocation.invoice_id)
            )
        ).all()
        alloc_map = {r[0]: Decimal(str(r[1])) for r in alloc_rows}

        res: list[CustomerInvoiceTabItem] = []
        for inv in invs:
            paid = alloc_map.get(inv.id, _ZERO)
            outstanding = max(_ZERO, inv.total_amount - paid) if inv.cancelled_at is None else _ZERO
            res.append(
                CustomerInvoiceTabItem(
                    id=inv.id,
                    invoice_number=inv.invoice_number,
                    draft_reference=inv.draft_reference,
                    invoice_date=inv.invoice_date,
                    due_date=inv.due_date,
                    currency_code=inv.currency_code,
                    total_amount=inv.total_amount,
                    paid_amount=paid,
                    outstanding_amount=outstanding,
                    status=inv.status,
                    is_locked=inv.is_locked,
                )
            )
        return res

    @staticmethod
    async def list_customer_payments(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> list[CustomerPaymentTabItem]:
        rows = list(
            (
                await db.scalars(
                    select(Payment)
                    .where(Payment.tenant_id == tenant_id, Payment.customer_id == customer_id)
                    .order_by(Payment.payment_date.desc(), Payment.created_at.desc())
                )
            ).all()
        )
        return [CustomerPaymentTabItem.model_validate(r) for r in rows]

    @staticmethod
    async def list_customer_ledger_preview(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> list[CustomerLedgerTabItem]:
        rows = list(
            (
                await db.scalars(
                    select(CustomerLedgerEntry)
                    .where(
                        CustomerLedgerEntry.tenant_id == tenant_id,
                        CustomerLedgerEntry.customer_id == customer_id,
                    )
                    .order_by(
                        CustomerLedgerEntry.transaction_date.asc(),
                        CustomerLedgerEntry.posted_at.asc(),
                        CustomerLedgerEntry.created_at.asc(),
                    )
                )
            ).all()
        )
        running = _ZERO
        res: list[CustomerLedgerTabItem] = []
        for entry in rows:
            running += entry.debit_amount - entry.credit_amount
            res.append(
                CustomerLedgerTabItem(
                    id=entry.id,
                    transaction_date=entry.transaction_date,
                    posted_at=entry.posted_at,
                    entry_type=entry.entry_type,
                    source_document_number=entry.source_document_number,
                    particulars=entry.particulars,
                    currency_code=entry.currency_code,
                    debit_amount=entry.debit_amount,
                    credit_amount=entry.credit_amount,
                    running_balance=running,
                )
            )
        return res
