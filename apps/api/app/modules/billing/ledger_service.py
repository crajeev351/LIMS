"""Module 9 Part L9.9 — Customer Ledger, Ageing Breakdown & Collections Service."""

from __future__ import annotations

import html
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.document_utils import (
    build_safe_xlsx_bytes,
    generate_pdf_bytes_from_html,
    get_document_label,
    get_tenant_local_today_and_currency,
    record_billing_document_delivery,
    render_and_store_financial_pdf,
    resolve_customer_and_state,
)
from app.modules.billing.invoice_service import InvoiceService
from app.modules.billing.ledger_schemas import (
    AgeingBucketConfigItem,
    AgeingBucketSummaryItem,
    AgeingBucketUpsertRequest,
    CollectionFollowUpCreateRequest,
    CollectionFollowUpResponse,
    CollectionStatusConfigItem,
    CollectionStatusUpsertRequest,
    CustomerAgeingResponse,
    CustomerLedgerStatementResponse,
    CustomerReconciliationItem,
    LedgerReconciliationReportResponse,
    LedgerStatementEntryItem,
    OpeningBalanceCreateRequest,
    OpeningBalanceResponse,
    OverdueInvoiceDetailItem,
    ReminderDispatchResponse,
)
from app.modules.billing.models_config import AgeingBucketDefinition, CollectionStatusMaster
from app.modules.billing.models_ledger import (
    CollectionFollowUpNote,
    CreditNote,
    CustomerLedgerEntry,
    DebitNote,
    Invoice,
    OpeningBalanceEntry,
    Payment,
    PaymentAllocation,
    Refund,
)
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.customers.crypto import CustomerCrypto
from app.modules.licenses.models import EmailLog
from app.modules.scheduling.models import InAppNotification

_ZERO = Decimal("0.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"))


class LedgerAndCollectionsService:
    """Authoritative running-balance ledger, TZ-aware ageing & collections service."""

    @staticmethod
    async def get_customer_statement(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        entry_type: str | None = None,
        source_entity_type: str | None = None,
    ) -> CustomerLedgerStatementResponse:
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, customer_id)
        _, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        eff_currency = currency or customer.currency

        base_filters = [
            CustomerLedgerEntry.tenant_id == tenant_id,
            CustomerLedgerEntry.customer_id == customer_id,
        ]
        if entry_type:
            base_filters.append(CustomerLedgerEntry.entry_type == entry_type.strip().upper())
        if source_entity_type:
            base_filters.append(
                CustomerLedgerEntry.source_entity_type == source_entity_type.strip().upper()
            )

        brought_forward = _ZERO
        if date_from is not None:
            bf_row = (
                await db.execute(
                    select(
                        func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                        func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                    ).where(*base_filters, CustomerLedgerEntry.transaction_date < date_from)
                )
            ).one()
            brought_forward = _q2(Decimal(str(bf_row[0])) - Decimal(str(bf_row[1])))

        period_filters = list(base_filters)
        if date_from is not None:
            period_filters.append(CustomerLedgerEntry.transaction_date >= date_from)
        if date_to is not None:
            period_filters.append(CustomerLedgerEntry.transaction_date <= date_to)

        rows = list(
            (
                await db.scalars(
                    select(CustomerLedgerEntry)
                    .where(*period_filters)
                    .order_by(
                        CustomerLedgerEntry.transaction_date.asc(),
                        CustomerLedgerEntry.posted_at.asc(),
                        CustomerLedgerEntry.created_at.asc(),
                        CustomerLedgerEntry.id.asc(),
                    )
                )
            ).all()
        )

        running = brought_forward
        period_debit = _ZERO
        period_credit = _ZERO
        items: list[LedgerStatementEntryItem] = []

        for row in rows:
            debit = _q2(row.debit_amount)
            credit = _q2(row.credit_amount)
            running = _q2(running + debit - credit)
            period_debit = _q2(period_debit + debit)
            period_credit = _q2(period_credit + credit)
            items.append(
                LedgerStatementEntryItem(
                    id=row.id,
                    transaction_date=row.transaction_date,
                    posted_at=row.posted_at,
                    entry_type=row.entry_type,
                    source_entity_type=row.source_entity_type,
                    source_entity_id=row.source_entity_id,
                    source_document_number=row.source_document_number,
                    particulars=row.particulars,
                    currency_code=row.currency_code,
                    debit_amount=debit,
                    credit_amount=credit,
                    running_balance=running,
                    reversal_of_entry_id=row.reversal_of_entry_id,
                )
            )

        closing = running
        return CustomerLedgerStatementResponse(
            customer_id=customer_id,
            customer_name=customer.billing_name or customer.name,
            currency_code=eff_currency,
            date_from=date_from,
            date_to=date_to,
            opening_balance_brought_forward=brought_forward,
            period_total_debit=period_debit,
            period_total_credit=period_credit,
            closing_balance=closing,
            current_advance_balance=_q2(max(_ZERO, -closing)),
            entries=items,
        )

    @staticmethod
    def render_statement_html(
        *,
        title: str,
        statement: CustomerLedgerStatementResponse,
    ) -> str:
        rows_html = "".join(
            (
                "<tr>"
                f"<td>{e.transaction_date.isoformat()}</td>"
                f"<td>{html.escape(e.entry_type)}</td>"
                f"<td>{html.escape(e.source_document_number or '-')}</td>"
                f"<td>{html.escape(e.particulars)}</td>"
                f"<td style='text-align:right'>{e.debit_amount}</td>"
                f"<td style='text-align:right'>{e.credit_amount}</td>"
                f"<td style='text-align:right'>{e.running_balance}</td>"
                "</tr>"
            )
            for e in statement.entries
        )
        period_str = f"{statement.date_from or 'Beginning'} to {statement.date_to or 'Current'}"
        return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>{html.escape(title)} - {html.escape(statement.customer_name)}</title>
<style>body{{font-family:sans-serif;font-size:12px}}table{{width:100%;border-collapse:collapse}}th,td{{border:1px solid #cbd5e1;padding:6px}}</style>
</head>
<body>
<h2>{html.escape(title)}</h2>
<p><strong>Customer:</strong> {html.escape(statement.customer_name)} | <strong>Currency:</strong> {html.escape(statement.currency_code)} | <strong>Period:</strong> {html.escape(period_str)}</p>
<p><strong>Opening Balance Brought Forward:</strong> {html.escape(statement.currency_code)} {statement.opening_balance_brought_forward}</p>
<table>
<thead><tr><th>Date</th><th>Type</th><th>Document No</th><th>Particulars</th><th>Debit</th><th>Credit</th><th>Running Balance</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
<p style="text-align:right">
Period Debit: {html.escape(statement.currency_code)} {statement.period_total_debit} |
Period Credit: {html.escape(statement.currency_code)} {statement.period_total_credit} |
<strong>Closing Balance: {html.escape(statement.currency_code)} {statement.closing_balance}</strong>
</p>
</body>
</html>"""

    @staticmethod
    async def export_statement_pdf(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> tuple[bytes, str, str]:
        statement = await LedgerAndCollectionsService.get_customer_statement(
            db, tenant_id, customer_id, date_from=date_from, date_to=date_to
        )
        title_lbl = await get_document_label(db, tenant_id, "LEDGER_STATEMENT_TITLE")
        html_str = LedgerAndCollectionsService.render_statement_html(
            title=title_lbl.label_text, statement=statement
        )
        pdf_bytes = generate_pdf_bytes_from_html(html_str)
        filename = f"ledger_statement_{customer_id}.pdf"
        await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="ledger-statements",
            filename=filename,
            html_content=html_str,
        )
        return pdf_bytes, filename, title_lbl.label_text

    @staticmethod
    async def export_statement_xlsx(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> tuple[bytes, str]:
        statement = await LedgerAndCollectionsService.get_customer_statement(
            db, tenant_id, customer_id, date_from=date_from, date_to=date_to
        )
        headers = [
            "Transaction Date",
            "Customer Name",
            "Entry Type",
            "Source Document No",
            "Particulars",
            "Currency",
            "Debit Amount",
            "Credit Amount",
            "Running Balance",
        ]
        rows: list[list[Any]] = [
            [
                statement.date_from.isoformat() if statement.date_from else "",
                statement.customer_name,
                "BROUGHT_FORWARD",
                "",
                "Opening Balance Brought Forward",
                statement.currency_code,
                statement.opening_balance_brought_forward
                if statement.opening_balance_brought_forward > _ZERO
                else _ZERO,
                abs(statement.opening_balance_brought_forward)
                if statement.opening_balance_brought_forward < _ZERO
                else _ZERO,
                statement.opening_balance_brought_forward,
            ]
        ]
        for entry in statement.entries:
            rows.append(
                [
                    entry.transaction_date.isoformat(),
                    statement.customer_name,
                    entry.entry_type,
                    entry.source_document_number or "",
                    entry.particulars,
                    entry.currency_code,
                    entry.debit_amount,
                    entry.credit_amount,
                    entry.running_balance,
                ]
            )
        xlsx_bytes = build_safe_xlsx_bytes(
            sheet_title="Customer Ledger",
            headers=headers,
            rows=rows,
        )
        return xlsx_bytes, f"ledger_statement_{customer_id}.xlsx"

    @staticmethod
    async def send_statement_email(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        recipient_email: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        message: str | None = None,
    ) -> EmailLog:
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, customer_id)
        cust_name = customer.billing_name or customer.name
        target_email = (
            recipient_email.strip()
            if recipient_email and recipient_email.strip()
            else CustomerCrypto.decrypt_field(customer.encrypted_email)
        )
        if not target_email:
            raise ValidationError(
                "No recipient email configured on customer or provided in request."
            )
        statement = await LedgerAndCollectionsService.get_customer_statement(
            db, tenant_id, customer_id, date_from=date_from, date_to=date_to
        )
        summary_msg = (
            message
            or f"Ledger statement for {cust_name}: closing balance {statement.currency_code} {statement.closing_balance}."
        )
        log = await record_billing_document_delivery(
            db,
            tenant_id=tenant_id,
            entity_type="CUSTOMER_LEDGER",
            entity_id=customer.id,
            document_number=f"STMT-{customer.id.hex[:8].upper()}",
            recipient_email=target_email,
            actor_user_id=user_id,
            message=summary_msg,
        )
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CUSTOMER_LEDGER",
            entity_id=customer.id,
            action="SEND_STATEMENT",
            changed_by_user_id=user_id,
            after_state={"closing_balance": str(statement.closing_balance)},
        )
        return log

    # ------------------------------------------------------------------
    # Controlled Opening Balance Onboarding (Maker-Checker Approved)
    # ------------------------------------------------------------------
    @staticmethod
    async def create_opening_balance(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: OpeningBalanceCreateRequest,
    ) -> OpeningBalanceResponse:
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, payload.customer_id)
        _, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        eff_currency = currency or customer.currency

        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, payload.as_of_date, "OPENING_BALANCE"
        )

        entry = OpeningBalanceEntry(
            tenant_id=tenant_id,
            customer_id=customer.id,
            as_of_date=payload.as_of_date,
            balance_side=payload.balance_side,
            amount=_q2(payload.amount),
            currency_code=eff_currency,
            remarks=payload.remarks,
            status="PENDING",
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(entry)
        await db.flush()

        approval_req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="OPENING_BALANCE",
            subject_id=entry.id,
            requested_by_user_id=user_id,
            amount=entry.amount,
            reason=payload.change_reason
            or payload.remarks
            or "Customer opening balance onboarding",
        )
        if approval_req is not None:
            entry.approval_request_id = approval_req.id
            await db.flush()
        else:
            await LedgerAndCollectionsService._post_approved_opening_balance(
                db, tenant_id, entry, approver_user_id=user_id
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="OPENING_BALANCE",
            entity_id=entry.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "balance_side": entry.balance_side,
                "amount": str(entry.amount),
                "status": entry.status,
            },
            change_reason=payload.change_reason,
        )
        return OpeningBalanceResponse.model_validate(entry)

    @staticmethod
    async def decide_opening_balance(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        opening_balance_id: uuid.UUID,
        approver_user_id: uuid.UUID,
        decision: str,
        reason: str | None = None,
    ) -> OpeningBalanceResponse:
        entry = await db.scalar(
            select(OpeningBalanceEntry)
            .where(
                OpeningBalanceEntry.tenant_id == tenant_id,
                OpeningBalanceEntry.id == opening_balance_id,
            )
            .with_for_update()
        )
        if not entry:
            raise NotFoundError(f"Opening balance entry '{opening_balance_id}' was not found.")
        if entry.status != "PENDING":
            raise ConflictError(
                f"Opening balance entry is already '{entry.status}' and cannot be modified."
            )

        if entry.approval_request_id is None:
            raise ValidationError("Opening balance entry has no pending approval request.")

        normalized = (
            "APPROVED" if decision.strip().upper() in ("APPROVE", "APPROVED") else "REJECTED"
        )
        req = await BillingApprovalService.decide_approval(
            db,
            tenant_id,
            approval_request_id=entry.approval_request_id,
            actor_user_id=approver_user_id,
            decision=normalized,
            remarks=reason,
        )
        if req.status == "APPROVED":
            await FinancialPeriodService.ensure_date_in_open_period(
                db, tenant_id, entry.as_of_date, "OPENING_BALANCE"
            )
            await LedgerAndCollectionsService._post_approved_opening_balance(
                db, tenant_id, entry, approver_user_id=approver_user_id
            )
        elif req.status == "REJECTED":
            entry.status = "REJECTED"
            entry.updated_by = approver_user_id
            await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="OPENING_BALANCE",
            entity_id=entry.id,
            action=decision,
            changed_by_user_id=approver_user_id,
            after_state={"status": entry.status},
            change_reason=reason,
        )
        return OpeningBalanceResponse.model_validate(entry)

    @staticmethod
    async def _post_approved_opening_balance(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entry: OpeningBalanceEntry,
        *,
        approver_user_id: uuid.UUID,
    ) -> None:
        ledger_row = CustomerLedgerEntry(
            tenant_id=tenant_id,
            customer_id=entry.customer_id,
            transaction_date=entry.as_of_date,
            entry_type="OPENING_BALANCE",
            source_entity_type="OPENING_BALANCE",
            source_entity_id=entry.id,
            source_document_number=f"OB-{entry.id.hex[:8].upper()}",
            particulars=entry.remarks or f"Approved Opening Balance ({entry.balance_side})",
            currency_code=entry.currency_code,
            debit_amount=entry.amount if entry.balance_side == "DEBIT" else _ZERO,
            credit_amount=entry.amount if entry.balance_side == "CREDIT" else _ZERO,
            posted_by_user_id=approver_user_id,
        )
        db.add(ledger_row)
        await db.flush()
        entry.status = "APPROVED"
        entry.posted_ledger_entry_id = ledger_row.id
        entry.updated_by = approver_user_id
        await db.flush()

    @staticmethod
    async def list_opening_balances(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID | None = None,
    ) -> list[OpeningBalanceResponse]:
        stmt = select(OpeningBalanceEntry).where(OpeningBalanceEntry.tenant_id == tenant_id)
        if customer_id is not None:
            stmt = stmt.where(OpeningBalanceEntry.customer_id == customer_id)
        rows = list((await db.scalars(stmt.order_by(OpeningBalanceEntry.created_at.desc()))).all())
        return [OpeningBalanceResponse.model_validate(r) for r in rows]

    # ------------------------------------------------------------------
    # Configurable Ageing Buckets & Collection Status Master
    # ------------------------------------------------------------------
    @staticmethod
    async def list_ageing_buckets(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        active_only: bool = False,
    ) -> list[AgeingBucketDefinition]:
        tenant_rows = list(
            (
                await db.scalars(
                    select(AgeingBucketDefinition)
                    .where(AgeingBucketDefinition.tenant_id == tenant_id)
                    .order_by(AgeingBucketDefinition.sort_order.asc())
                )
            ).all()
        )
        source_rows = tenant_rows
        if not source_rows:
            source_rows = list(
                (
                    await db.scalars(
                        select(AgeingBucketDefinition)
                        .where(AgeingBucketDefinition.tenant_id.is_(None))
                        .order_by(AgeingBucketDefinition.sort_order.asc())
                    )
                ).all()
            )
        if active_only:
            return [r for r in source_rows if r.is_active]
        return source_rows

    @staticmethod
    async def upsert_ageing_bucket(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: AgeingBucketUpsertRequest,
    ) -> AgeingBucketConfigItem:
        if (
            payload.max_days_overdue is not None
            and payload.max_days_overdue < payload.min_days_overdue
        ):
            raise ValidationError("max_days_overdue cannot be less than min_days_overdue.")

        code = payload.code.strip().upper()
        # Copy-on-write clone of platform defaults on first tenant customization
        existing_tenant_count = await db.scalar(
            select(func.count(AgeingBucketDefinition.id)).where(
                AgeingBucketDefinition.tenant_id == tenant_id
            )
        )
        if not existing_tenant_count:
            defaults = await db.scalars(
                select(AgeingBucketDefinition).where(AgeingBucketDefinition.tenant_id.is_(None))
            )
            for d in defaults:
                db.add(
                    AgeingBucketDefinition(
                        tenant_id=tenant_id,
                        code=d.code,
                        label=d.label,
                        min_days_overdue=d.min_days_overdue,
                        max_days_overdue=d.max_days_overdue,
                        sort_order=d.sort_order,
                        color_code=d.color_code,
                        is_active=d.is_active,
                    )
                )
            await db.flush()

        bucket = await db.scalar(
            select(AgeingBucketDefinition).where(
                AgeingBucketDefinition.tenant_id == tenant_id,
                AgeingBucketDefinition.code == code,
            )
        )
        if bucket is None:
            bucket = AgeingBucketDefinition(
                tenant_id=tenant_id,
                code=code,
                label=payload.label.strip(),
                min_days_overdue=payload.min_days_overdue,
                max_days_overdue=payload.max_days_overdue,
                sort_order=payload.sort_order,
                color_code=payload.color_code,
                is_active=payload.is_active,
            )
            db.add(bucket)
            action = "CREATE"
        else:
            bucket.label = payload.label.strip()
            bucket.min_days_overdue = payload.min_days_overdue
            bucket.max_days_overdue = payload.max_days_overdue
            bucket.sort_order = payload.sort_order
            if payload.color_code is not None:
                bucket.color_code = payload.color_code
            bucket.is_active = payload.is_active
            action = "UPDATE"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="AGEING_BUCKET",
            entity_id=bucket.id,
            action=action,
            changed_by_user_id=user_id,
            after_state={
                "code": bucket.code,
                "min_days_overdue": bucket.min_days_overdue,
                "max_days_overdue": bucket.max_days_overdue,
            },
        )
        return AgeingBucketConfigItem.model_validate(bucket)

    @staticmethod
    async def list_collection_statuses(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        active_only: bool = False,
    ) -> list[CollectionStatusMaster]:
        tenant_rows = list(
            (
                await db.scalars(
                    select(CollectionStatusMaster)
                    .where(CollectionStatusMaster.tenant_id == tenant_id)
                    .order_by(CollectionStatusMaster.sort_order.asc())
                )
            ).all()
        )
        source_rows = tenant_rows
        if not source_rows:
            source_rows = list(
                (
                    await db.scalars(
                        select(CollectionStatusMaster)
                        .where(CollectionStatusMaster.tenant_id.is_(None))
                        .order_by(CollectionStatusMaster.sort_order.asc())
                    )
                ).all()
            )
        if active_only:
            return [r for r in source_rows if r.is_active]
        return source_rows

    @staticmethod
    async def upsert_collection_status(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CollectionStatusUpsertRequest,
    ) -> CollectionStatusConfigItem:
        code = payload.code.strip().upper()
        existing_tenant_count = await db.scalar(
            select(func.count(CollectionStatusMaster.id)).where(
                CollectionStatusMaster.tenant_id == tenant_id
            )
        )
        if not existing_tenant_count:
            defaults = await db.scalars(
                select(CollectionStatusMaster).where(CollectionStatusMaster.tenant_id.is_(None))
            )
            for d in defaults:
                db.add(
                    CollectionStatusMaster(
                        tenant_id=tenant_id,
                        code=d.code,
                        display_name=d.display_name,
                        color_code=d.color_code,
                        is_terminal=d.is_terminal,
                        sort_order=d.sort_order,
                        is_active=d.is_active,
                    )
                )
            await db.flush()

        item = await db.scalar(
            select(CollectionStatusMaster).where(
                CollectionStatusMaster.tenant_id == tenant_id,
                CollectionStatusMaster.code == code,
            )
        )
        if item is None:
            item = CollectionStatusMaster(
                tenant_id=tenant_id,
                code=code,
                display_name=payload.display_name.strip(),
                color_code=payload.color_code,
                is_terminal=payload.is_terminal,
                sort_order=payload.sort_order,
                is_active=payload.is_active,
            )
            db.add(item)
            action = "CREATE"
        else:
            item.display_name = payload.display_name.strip()
            if payload.color_code is not None:
                item.color_code = payload.color_code
            item.is_terminal = payload.is_terminal
            item.sort_order = payload.sort_order
            item.is_active = payload.is_active
            action = "UPDATE"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="COLLECTION_STATUS",
            entity_id=item.id,
            action=action,
            changed_by_user_id=user_id,
            after_state={"code": item.code, "display_name": item.display_name},
        )
        return CollectionStatusConfigItem.model_validate(item)

    # ------------------------------------------------------------------
    # Dynamic TZ-Aware Overdue Ageing & Collections Follow-Up
    # ------------------------------------------------------------------
    @staticmethod
    async def get_customer_ageing(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> CustomerAgeingResponse:
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, customer_id)
        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        eff_as_of = as_of_date or local_today
        eff_currency = currency or customer.currency

        buckets_cfg = await LedgerAndCollectionsService.list_ageing_buckets(
            db, tenant_id, active_only=True
        )
        bucket_totals: dict[str, Decimal] = {b.code: _ZERO for b in buckets_cfg}
        bucket_counts: dict[str, int] = {b.code: 0 for b in buckets_cfg}

        locked_invs = list(
            (
                await db.scalars(
                    select(Invoice)
                    .where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.customer_id == customer_id,
                        Invoice.is_locked.is_(True),
                        Invoice.cancelled_at.is_(None),
                    )
                    .order_by(Invoice.due_date.asc(), Invoice.invoice_date.asc())
                )
            ).all()
        )
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, locked_invs)

        total_outstanding = _ZERO
        total_overdue = _ZERO
        total_not_due = _ZERO
        overdue_details: list[OverdueInvoiceDetailItem] = []

        for inv_res in enriched:
            out_amt = _q2(inv_res.outstanding_amount)
            if out_amt <= _ZERO:
                continue
            total_outstanding = _q2(total_outstanding + out_amt)
            days_overdue = (eff_as_of - inv_res.due_date).days
            if days_overdue < 0:
                total_not_due = _q2(total_not_due + out_amt)
                continue

            total_overdue = _q2(total_overdue + out_amt)
            matched_bucket: AgeingBucketDefinition | None = None
            for b in buckets_cfg:
                if days_overdue >= b.min_days_overdue and (
                    b.max_days_overdue is None or days_overdue <= b.max_days_overdue
                ):
                    matched_bucket = b
                    break

            if matched_bucket is not None:
                bucket_totals[matched_bucket.code] = _q2(
                    bucket_totals[matched_bucket.code] + out_amt
                )
                bucket_counts[matched_bucket.code] += 1

            overdue_details.append(
                OverdueInvoiceDetailItem(
                    invoice_id=inv_res.id,
                    invoice_number=inv_res.invoice_number or inv_res.draft_reference,
                    invoice_date=inv_res.invoice_date,
                    due_date=inv_res.due_date,
                    days_overdue=days_overdue,
                    bucket_code=matched_bucket.code if matched_bucket else None,
                    bucket_label=matched_bucket.label if matched_bucket else None,
                    total_amount=inv_res.total_amount,
                    paid_amount=inv_res.paid_amount,
                    credited_amount=inv_res.credited_amount,
                    debited_amount=inv_res.debited_amount,
                    outstanding_amount=out_amt,
                    derived_payment_status=inv_res.derived_payment_status,
                )
            )

        latest_note = await db.scalar(
            select(CollectionFollowUpNote)
            .where(
                CollectionFollowUpNote.tenant_id == tenant_id,
                CollectionFollowUpNote.customer_id == customer_id,
            )
            .order_by(CollectionFollowUpNote.created_at.desc())
            .limit(1)
        )

        return CustomerAgeingResponse(
            customer_id=customer_id,
            customer_name=customer.billing_name or customer.name,
            currency_code=eff_currency,
            as_of_date=eff_as_of,
            total_outstanding_invoices=total_outstanding,
            total_overdue=total_overdue,
            total_not_due=total_not_due,
            buckets=[
                AgeingBucketSummaryItem(
                    bucket_code=b.code,
                    label=b.label,
                    min_days_overdue=b.min_days_overdue,
                    max_days_overdue=b.max_days_overdue,
                    color_code=b.color_code,
                    invoice_count=bucket_counts[b.code],
                    amount=bucket_totals[b.code],
                )
                for b in buckets_cfg
            ],
            overdue_invoices=overdue_details,
            latest_collection_status_code=latest_note.collection_status_code
            if latest_note
            else None,
            latest_commitment_date=latest_note.commitment_date if latest_note else None,
        )

    @staticmethod
    async def add_collection_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CollectionFollowUpCreateRequest,
    ) -> CollectionFollowUpResponse:
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, payload.customer_id)
        if payload.invoice_id is not None:
            inv = await db.scalar(
                select(Invoice).where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.id == payload.invoice_id,
                    Invoice.customer_id == customer.id,
                )
            )
            if not inv:
                raise NotFoundError(
                    f"Invoice '{payload.invoice_id}' was not found for this customer."
                )

        statuses = await LedgerAndCollectionsService.list_collection_statuses(
            db, tenant_id, active_only=True
        )
        status_map = {s.code.upper(): s for s in statuses}
        code = payload.collection_status_code.strip().upper()
        matched_status = status_map.get(code)
        if matched_status is None:
            raise ValidationError(
                f"Collection status '{payload.collection_status_code}' is not active or configured."
            )

        note = CollectionFollowUpNote(
            tenant_id=tenant_id,
            customer_id=customer.id,
            invoice_id=payload.invoice_id,
            collection_status_code=matched_status.code,
            commitment_date=payload.commitment_date,
            note_text=payload.note_text.strip(),
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(note)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="COLLECTION_FOLLOW_UP",
            entity_id=note.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "customer_id": str(customer.id),
                "collection_status_code": note.collection_status_code,
                "commitment_date": note.commitment_date.isoformat()
                if note.commitment_date
                else None,
            },
        )

        return CollectionFollowUpResponse(
            id=note.id,
            customer_id=note.customer_id,
            invoice_id=note.invoice_id,
            collection_status_code=note.collection_status_code,
            collection_status_label=matched_status.display_name,
            commitment_date=note.commitment_date,
            note_text=note.note_text,
            created_by=note.created_by,
            created_at=note.created_at,
        )

    @staticmethod
    async def list_collection_notes(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> list[CollectionFollowUpResponse]:
        await resolve_customer_and_state(db, tenant_id, customer_id)
        statuses = await LedgerAndCollectionsService.list_collection_statuses(
            db, tenant_id, active_only=False
        )
        label_map = {s.code.upper(): s.display_name for s in statuses}
        rows = list(
            (
                await db.scalars(
                    select(CollectionFollowUpNote)
                    .where(
                        CollectionFollowUpNote.tenant_id == tenant_id,
                        CollectionFollowUpNote.customer_id == customer_id,
                    )
                    .order_by(CollectionFollowUpNote.created_at.desc())
                )
            ).all()
        )
        return [
            CollectionFollowUpResponse(
                id=r.id,
                customer_id=r.customer_id,
                invoice_id=r.invoice_id,
                collection_status_code=r.collection_status_code,
                collection_status_label=label_map.get(
                    r.collection_status_code.upper(), r.collection_status_code
                ),
                commitment_date=r.commitment_date,
                note_text=r.note_text,
                created_by=r.created_by,
                created_at=r.created_at,
            )
            for r in rows
        ]

    @staticmethod
    async def send_overdue_reminder(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        recipient_email: str | None = None,
        invoice_ids: list[uuid.UUID] | None = None,
        message: str | None = None,
    ) -> ReminderDispatchResponse:
        """Read-only reminder dispatcher: sends email + in-app alert WITHOUT mutating financial balances."""
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, customer_id)
        cust_name = customer.billing_name or customer.name
        ageing = await LedgerAndCollectionsService.get_customer_ageing(db, tenant_id, customer_id)

        target_overdue = ageing.overdue_invoices
        if invoice_ids:
            id_set = set(invoice_ids)
            target_overdue = [o for o in target_overdue if o.invoice_id in id_set]
        if not target_overdue:
            raise ValidationError("No overdue invoices matched for payment reminder dispatch.")

        target_email = (
            recipient_email.strip()
            if recipient_email and recipient_email.strip()
            else CustomerCrypto.decrypt_field(customer.encrypted_email)
        )
        if not target_email:
            raise ValidationError(
                "No recipient email configured on customer or provided in request."
            )

        overdue_total = _q2(sum((o.outstanding_amount for o in target_overdue), _ZERO))
        inv_numbers = ", ".join(o.invoice_number for o in target_overdue)
        reminder_body = (
            message.strip()
            if message and message.strip()
            else (
                f"Payment reminder for {cust_name}: {len(target_overdue)} overdue invoice(s) "
                f"({inv_numbers}) totalling {ageing.currency_code} {overdue_total}."
            )
        )

        email_log = EmailLog(
            recipient_email=target_email,
            template_name="BILLING_OVERDUE_REMINDER",
            subject=f"Overdue Payment Reminder - {cust_name}",
            tenant_id=tenant_id,
            status="QUEUED",
            retry_count=0,
        )
        db.add(email_log)
        db.add(
            InAppNotification(
                tenant_id=tenant_id,
                recipient_user_id=user_id,
                event_code="BILLING_OVERDUE_REMINDER_SENT",
                target_role_code="ACCOUNTS_MGR",
                severity="INFO",
                title=f"Overdue Reminder Sent: {cust_name}",
                message=reminder_body,
                entity_type="CUSTOMER",
                entity_id=customer.id,
                channels_dispatched=["EMAIL", "IN_APP"],
            )
        )
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="OVERDUE_REMINDER",
            entity_id=customer.id,
            action="SEND_REMINDER",
            changed_by_user_id=user_id,
            after_state={
                "overdue_invoice_count": len(target_overdue),
                "total_overdue_amount": str(overdue_total),
                "dispatched_to_email": target_email,
            },
        )
        return ReminderDispatchResponse(
            customer_id=customer.id,
            dispatched_to_email=target_email,
            overdue_invoice_count=len(target_overdue),
            total_overdue_amount=overdue_total,
            email_log_id=email_log.id,
            mutated_financial_balances=False,
        )

    # ------------------------------------------------------------------
    # Ledger-to-Document Reconciliation Verification Job
    # ------------------------------------------------------------------
    @staticmethod
    async def reconcile_customer_ledger(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID | None = None,
    ) -> LedgerReconciliationReportResponse:
        """Verify CustomerLedgerEntry net sums match source documents & allocation invariants."""
        _, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        if customer_id is not None:
            await resolve_customer_and_state(db, tenant_id, customer_id)
            target_ids = [customer_id]
        else:
            id_set: set[uuid.UUID] = set()
            for model in (
                CustomerLedgerEntry,
                Invoice,
                Payment,
                OpeningBalanceEntry,
                CreditNote,
                DebitNote,
                Refund,
            ):
                rows = await db.scalars(
                    select(model.customer_id).where(model.tenant_id == tenant_id).distinct()
                )
                id_set.update(rows.all())
            target_ids = sorted(id_set, key=str)

        items: list[CustomerReconciliationItem] = []
        mismatched: list[CustomerReconciliationItem] = []

        for cid in target_ids:
            ledger_row = (
                await db.execute(
                    select(
                        func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                        func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                    ).where(
                        CustomerLedgerEntry.tenant_id == tenant_id,
                        CustomerLedgerEntry.customer_id == cid,
                    )
                )
            ).one()
            ledger_net = _q2(Decimal(str(ledger_row[0])) - Decimal(str(ledger_row[1])))

            ob_debit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(OpeningBalanceEntry.amount), _ZERO)).where(
                            OpeningBalanceEntry.tenant_id == tenant_id,
                            OpeningBalanceEntry.customer_id == cid,
                            OpeningBalanceEntry.status == "APPROVED",
                            OpeningBalanceEntry.balance_side == "DEBIT",
                        )
                    )
                )
            )
            ob_credit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(OpeningBalanceEntry.amount), _ZERO)).where(
                            OpeningBalanceEntry.tenant_id == tenant_id,
                            OpeningBalanceEntry.customer_id == cid,
                            OpeningBalanceEntry.status == "APPROVED",
                            OpeningBalanceEntry.balance_side == "CREDIT",
                        )
                    )
                )
            )
            inv_debit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(Invoice.total_amount), _ZERO)).where(
                            Invoice.tenant_id == tenant_id,
                            Invoice.customer_id == cid,
                            Invoice.is_locked.is_(True),
                            Invoice.cancelled_at.is_(None),
                        )
                    )
                )
            )
            dn_debit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(DebitNote.total_amount), _ZERO)).where(
                            DebitNote.tenant_id == tenant_id,
                            DebitNote.customer_id == cid,
                            DebitNote.is_locked.is_(True),
                        )
                    )
                )
            )
            cn_credit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(CreditNote.total_amount), _ZERO)).where(
                            CreditNote.tenant_id == tenant_id,
                            CreditNote.customer_id == cid,
                            CreditNote.is_locked.is_(True),
                        )
                    )
                )
            )
            pay_credit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(Payment.amount), _ZERO)).where(
                            Payment.tenant_id == tenant_id,
                            Payment.customer_id == cid,
                            Payment.status.in_(["VERIFIED", "PARTIALLY_REFUNDED", "REFUNDED"]),
                        )
                    )
                )
            )
            refund_debit = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(Refund.refund_amount), _ZERO)).where(
                            Refund.tenant_id == tenant_id,
                            Refund.customer_id == cid,
                            Refund.status == "PROCESSED",
                            Refund.convert_to_customer_credit.is_(False),
                        )
                    )
                )
            )
            # Standalone manual ledger ADJUSTMENT rows (excluding INVOICE_CANCEL which pairs with Invoice)
            manual_adj = (
                await db.execute(
                    select(
                        func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                        func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                    ).where(
                        and_(
                            CustomerLedgerEntry.tenant_id == tenant_id,
                            CustomerLedgerEntry.customer_id == cid,
                            CustomerLedgerEntry.entry_type == "ADJUSTMENT",
                            CustomerLedgerEntry.source_entity_type != "INVOICE_CANCEL",
                        )
                    )
                )
            ).one()
            manual_adj_net = Decimal(str(manual_adj[0])) - Decimal(str(manual_adj[1]))

            derived_net = _q2(
                ob_debit
                - ob_credit
                + inv_debit
                + dn_debit
                - cn_credit
                - pay_credit
                + refund_debit
                + manual_adj_net
            )
            variance = _q2(ledger_net - derived_net)

            active_alloc_sum = Decimal(
                str(
                    await db.scalar(
                        select(func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO))
                        .join(Payment, PaymentAllocation.payment_id == Payment.id)
                        .where(
                            PaymentAllocation.tenant_id == tenant_id,
                            Payment.customer_id == cid,
                            PaymentAllocation.is_reversed.is_(False),
                        )
                    )
                )
            )
            alloc_ok = active_alloc_sum <= pay_credit

            reconciled = variance == _ZERO and alloc_ok
            rec_item = CustomerReconciliationItem(
                customer_id=cid,
                ledger_net_balance=ledger_net,
                derived_documents_net_balance=derived_net,
                variance=variance,
                allocation_consistency_ok=alloc_ok,
                is_reconciled=reconciled,
                breakdown={
                    "opening_balance_debit": _q2(ob_debit),
                    "opening_balance_credit": _q2(ob_credit),
                    "active_invoices": _q2(inv_debit),
                    "debit_notes": _q2(dn_debit),
                    "credit_notes": _q2(cn_credit),
                    "verified_payments": _q2(pay_credit),
                    "completed_refunds": _q2(refund_debit),
                    "active_allocations": _q2(active_alloc_sum),
                },
            )
            items.append(rec_item)
            if not reconciled:
                mismatched.append(rec_item)

        return LedgerReconciliationReportResponse(
            checked_at=datetime.now(UTC),
            currency_code=currency,
            total_customers_checked=len(items),
            all_reconciled=len(mismatched) == 0,
            mismatched_customers=mismatched,
            customers=items,
        )
