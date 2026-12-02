"""Module 9 Part L9.5 — Financial Period Management, Approval Gating & Retention Policy Hooks."""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.models_config import ApprovalRequest
from app.modules.billing.models_ledger import (
    CreditNote,
    DebitNote,
    Expense,
    FinancialPeriod,
    Invoice,
    Payment,
)
from app.modules.billing.period_schemas import (
    FinancialPeriodCreateRequest,
    RetentionPolicyConfig,
)
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.configuration.numbering_service import NumberingService, compute_financial_year

_ZERO = Decimal("0.00")


class FinancialPeriodService:
    """Controls fiscal monthly period locks, closing summaries, and approval-gated reopens."""

    @staticmethod
    async def list_periods(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status: str | None = None,
    ) -> list[FinancialPeriod]:
        stmt = (
            select(FinancialPeriod)
            .where(FinancialPeriod.tenant_id == tenant_id)
            .order_by(FinancialPeriod.period_start.desc())
        )
        if status:
            stmt = stmt.where(FinancialPeriod.status == status.strip().upper())
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def get_period(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> FinancialPeriod:
        stmt = select(FinancialPeriod).where(
            FinancialPeriod.tenant_id == tenant_id,
            FinancialPeriod.id == period_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        period = (await db.execute(stmt)).scalar_one_or_none()
        if not period:
            raise NotFoundError(f"Financial period '{period_id}' was not found.")
        return period

    @staticmethod
    async def create_period(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: FinancialPeriodCreateRequest,
    ) -> FinancialPeriod:
        if payload.period_end < payload.period_start:
            raise ValidationError("period_end must be greater than or equal to period_start.")

        overlap = await db.scalar(
            select(FinancialPeriod.id).where(
                FinancialPeriod.tenant_id == tenant_id,
                FinancialPeriod.period_start <= payload.period_end,
                FinancialPeriod.period_end >= payload.period_start,
            )
        )
        if overlap:
            raise ConflictError("Financial period dates overlap an existing period.")

        dup_code = await db.scalar(
            select(FinancialPeriod.id).where(
                FinancialPeriod.tenant_id == tenant_id,
                FinancialPeriod.period_code == payload.period_code.strip().upper(),
            )
        )
        if dup_code:
            raise ConflictError(f"Financial period '{payload.period_code}' already exists.")

        period = FinancialPeriod(
            tenant_id=tenant_id,
            period_code=payload.period_code.strip().upper(),
            financial_year_label=payload.financial_year_label.strip(),
            period_start=payload.period_start,
            period_end=payload.period_end,
            status="OPEN",
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(period)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_PERIOD",
            entity_id=period.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "period_code": period.period_code,
                "period_start": str(period.period_start),
                "period_end": str(period.period_end),
            },
        )
        return period

    @staticmethod
    async def generate_fy_periods(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        anchor_date: date | None = None,
    ) -> list[FinancialPeriod]:
        local_today, fy_start_month = await NumberingService._get_tenant_calendar_context(
            db, tenant_id, as_of_date=anchor_date
        )
        start_year, _fy_short, fy_long = compute_financial_year(
            local_today, fy_start_month=fy_start_month
        )

        created_or_existing: list[FinancialPeriod] = []
        for offset in range(12):
            m_idx = ((fy_start_month - 1 + offset) % 12) + 1
            y_val = start_year + ((fy_start_month - 1 + offset) // 12)
            last_day = calendar.monthrange(y_val, m_idx)[1]
            p_start = date(y_val, m_idx, 1)
            p_end = date(y_val, m_idx, last_day)
            p_code = f"{y_val}-{m_idx:02d}"

            existing = await db.scalar(
                select(FinancialPeriod).where(
                    FinancialPeriod.tenant_id == tenant_id,
                    FinancialPeriod.period_code == p_code,
                )
            )
            if existing:
                created_or_existing.append(existing)
                continue

            period = FinancialPeriod(
                tenant_id=tenant_id,
                period_code=p_code,
                financial_year_label=fy_long,
                period_start=p_start,
                period_end=p_end,
                status="OPEN",
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(period)
            await db.flush()
            created_or_existing.append(period)

        return created_or_existing

    @staticmethod
    async def ensure_date_in_open_period(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        posting_date: date,
        document_type: str,
    ) -> None:
        """Raise ValidationError if posting_date falls inside a CLOSED/CLOSING financial period."""
        blocked_period = await db.scalar(
            select(FinancialPeriod).where(
                FinancialPeriod.tenant_id == tenant_id,
                FinancialPeriod.period_start <= posting_date,
                FinancialPeriod.period_end >= posting_date,
                FinancialPeriod.status.in_(("CLOSED", "CLOSING_PENDING_APPROVAL")),
            )
        )
        if blocked_period:
            raise ValidationError(
                f"Financial period '{blocked_period.period_code}' is '{blocked_period.status}'; "
                f"posting {document_type} on {posting_date.isoformat()} is blocked."
            )

    @staticmethod
    async def _compute_closing_summary(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period: FinancialPeriod,
    ) -> dict[str, Any]:
        inv_row = (
            await db.execute(
                select(
                    func.count(Invoice.id),
                    func.coalesce(func.sum(Invoice.total_amount), _ZERO),
                ).where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.is_locked.is_(True),
                    Invoice.cancelled_at.is_(None),
                    Invoice.invoice_date >= period.period_start,
                    Invoice.invoice_date <= period.period_end,
                )
            )
        ).one()
        pay_row = (
            await db.execute(
                select(
                    func.count(Payment.id),
                    func.coalesce(func.sum(Payment.amount), _ZERO),
                ).where(
                    Payment.tenant_id == tenant_id,
                    Payment.status == "VERIFIED",
                    Payment.payment_date >= period.period_start,
                    Payment.payment_date <= period.period_end,
                )
            )
        ).one()
        cn_row = (
            await db.execute(
                select(
                    func.count(CreditNote.id),
                    func.coalesce(func.sum(CreditNote.total_amount), _ZERO),
                ).where(
                    CreditNote.tenant_id == tenant_id,
                    CreditNote.is_locked.is_(True),
                    CreditNote.credit_note_date >= period.period_start,
                    CreditNote.credit_note_date <= period.period_end,
                )
            )
        ).one()
        dn_row = (
            await db.execute(
                select(
                    func.count(DebitNote.id),
                    func.coalesce(func.sum(DebitNote.total_amount), _ZERO),
                ).where(
                    DebitNote.tenant_id == tenant_id,
                    DebitNote.is_locked.is_(True),
                    DebitNote.debit_note_date >= period.period_start,
                    DebitNote.debit_note_date <= period.period_end,
                )
            )
        ).one()
        exp_row = (
            await db.execute(
                select(
                    func.count(Expense.id),
                    func.coalesce(func.sum(Expense.total_amount), _ZERO),
                ).where(
                    Expense.tenant_id == tenant_id,
                    Expense.status == "APPROVED",
                    Expense.expense_date >= period.period_start,
                    Expense.expense_date <= period.period_end,
                )
            )
        ).one()

        return {
            "period_code": period.period_code,
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "issued_invoices_count": int(inv_row[0] or 0),
            "issued_invoices_total": str(inv_row[1]),
            "verified_payments_count": int(pay_row[0] or 0),
            "verified_payments_total": str(pay_row[1]),
            "credit_notes_count": int(cn_row[0] or 0),
            "credit_notes_total": str(cn_row[1]),
            "debit_notes_count": int(dn_row[0] or 0),
            "debit_notes_total": str(dn_row[1]),
            "approved_expenses_count": int(exp_row[0] or 0),
            "approved_expenses_total": str(exp_row[1]),
        }

    @staticmethod
    async def request_period_close(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period_id: uuid.UUID,
        user_id: uuid.UUID,
        reason: str,
    ) -> tuple[FinancialPeriod, ApprovalRequest]:
        period = await FinancialPeriodService.get_period(db, tenant_id, period_id, lock=True)
        if period.status != "OPEN":
            raise ValidationError(
                f"Period '{period.period_code}' cannot be submitted for close from status '{period.status}'."
            )

        summary = await FinancialPeriodService._compute_closing_summary(db, tenant_id, period)
        period.closing_summary_json = summary
        period.status = "CLOSING_PENDING_APPROVAL"
        period.updated_by = user_id

        approval_req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="FINANCIAL_PERIOD_CLOSE",
            subject_id=period.id,
            requested_by_user_id=user_id,
            amount=_ZERO,
            reason=reason,
            metadata={"period_code": period.period_code, "closing_summary": summary},
        )
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_PERIOD",
            entity_id=period.id,
            action="REQUEST_CLOSE",
            changed_by_user_id=user_id,
            before_state={"status": "OPEN"},
            after_state={"status": period.status},
            change_reason=reason,
        )
        return period, approval_req

    @staticmethod
    async def decide_period_close(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period_id: uuid.UUID,
        user_id: uuid.UUID,
        decision: str,
        remarks: str | None = None,
    ) -> FinancialPeriod:
        period = await FinancialPeriodService.get_period(db, tenant_id, period_id, lock=True)
        if period.status != "CLOSING_PENDING_APPROVAL":
            raise ValidationError(
                f"Period '{period.period_code}' is '{period.status}', not pending close approval."
            )

        approval_req = await db.scalar(
            select(ApprovalRequest)
            .where(
                and_(
                    ApprovalRequest.tenant_id == tenant_id,
                    ApprovalRequest.subject_type == "FINANCIAL_PERIOD_CLOSE",
                    ApprovalRequest.subject_id == period.id,
                    ApprovalRequest.status == "PENDING",
                )
            )
            .order_by(ApprovalRequest.requested_at.desc())
        )
        if not approval_req:
            raise NotFoundError(
                f"No pending close approval request found for period '{period.period_code}'."
            )

        resolved = await BillingApprovalService.decide_approval(
            db, tenant_id, approval_req.id, user_id, decision, remarks=remarks
        )
        if resolved.status == "APPROVED":
            period.status = "CLOSED"
            period.closed_by_user_id = user_id
            period.closed_at = datetime.now(UTC)
        elif resolved.status == "REJECTED":
            period.status = "OPEN"
        period.updated_by = user_id

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_PERIOD",
            entity_id=period.id,
            action=f"CLOSE_{resolved.status}",
            changed_by_user_id=user_id,
            after_state={"status": period.status},
            change_reason=remarks,
        )
        return period

    @staticmethod
    async def request_period_reopen(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period_id: uuid.UUID,
        user_id: uuid.UUID,
        reason: str,
    ) -> tuple[FinancialPeriod, ApprovalRequest]:
        clean_reason = reason.strip()
        if len(clean_reason) < 5:
            raise ValidationError(
                "A written reason (at least 5 characters) is required to reopen a period."
            )

        period = await FinancialPeriodService.get_period(db, tenant_id, period_id, lock=True)
        if period.status != "CLOSED":
            raise ValidationError(
                f"Only a CLOSED financial period can be reopened (current status: '{period.status}')."
            )

        approval_req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="FINANCIAL_PERIOD_REOPEN",
            subject_id=period.id,
            requested_by_user_id=user_id,
            amount=_ZERO,
            reason=clean_reason,
            metadata={"period_code": period.period_code},
        )
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_PERIOD",
            entity_id=period.id,
            action="REQUEST_REOPEN",
            changed_by_user_id=user_id,
            after_state={"approval_request_id": str(approval_req.id)},
            change_reason=clean_reason,
        )
        return period, approval_req

    @staticmethod
    async def decide_period_reopen(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        period_id: uuid.UUID,
        user_id: uuid.UUID,
        decision: str,
        remarks: str | None = None,
    ) -> FinancialPeriod:
        period = await FinancialPeriodService.get_period(db, tenant_id, period_id, lock=True)
        if period.status != "CLOSED":
            raise ValidationError(f"Period '{period.period_code}' is not currently CLOSED.")

        approval_req = await db.scalar(
            select(ApprovalRequest)
            .where(
                and_(
                    ApprovalRequest.tenant_id == tenant_id,
                    ApprovalRequest.subject_type == "FINANCIAL_PERIOD_REOPEN",
                    ApprovalRequest.subject_id == period.id,
                    ApprovalRequest.status == "PENDING",
                )
            )
            .order_by(ApprovalRequest.requested_at.desc())
        )
        if not approval_req:
            raise NotFoundError(
                f"No pending reopen approval request found for period '{period.period_code}'."
            )

        resolved = await BillingApprovalService.decide_approval(
            db, tenant_id, approval_req.id, user_id, decision, remarks=remarks
        )
        if resolved.status == "APPROVED":
            period.status = "OPEN"
            period.reopened_by_user_id = user_id
            period.reopened_at = datetime.now(UTC)
            period.reopen_reason = approval_req.reason or remarks
            period.updated_by = user_id

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_PERIOD",
            entity_id=period.id,
            action=f"REOPEN_{resolved.status}",
            changed_by_user_id=user_id,
            before_state={"status": "CLOSED"},
            after_state={"status": period.status},
            change_reason=remarks or approval_req.reason,
        )
        return period

    @staticmethod
    async def get_retention_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> RetentionPolicyConfig:
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        custom = (settings.custom_settings or {}) if settings else {}
        stored = custom.get("financial_retention_policy")
        if isinstance(stored, dict):
            return RetentionPolicyConfig.model_validate(stored)
        catalogue = await load_policies_and_labels_catalogue()
        return RetentionPolicyConfig.model_validate(catalogue.get("default_retention_policy", {}))

    @staticmethod
    async def update_retention_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: RetentionPolicyConfig,
    ) -> RetentionPolicyConfig:
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        if not settings:
            raise NotFoundError("Laboratory operational settings not initialized for tenant.")

        custom = dict(settings.custom_settings or {})
        before = custom.get("financial_retention_policy")
        after = payload.model_dump()
        custom["financial_retention_policy"] = after
        settings.custom_settings = custom
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_RETENTION_POLICY",
            entity_id=settings.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state=after,
        )
        return payload
