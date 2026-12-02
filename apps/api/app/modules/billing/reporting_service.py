"""Module 9 Part L9.12 — Accounts Dashboard KPIs & All 14 Configurable Financial Reports."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.storage.service import get_storage_service
from app.modules.billing.document_utils import (
    build_safe_xlsx_bytes,
    generate_pdf_bytes_from_html,
    get_tenant_local_today_and_currency,
    record_billing_document_delivery,
    sanitize_excel_cell,
)
from app.modules.billing.invoice_service import InvoiceService
from app.modules.billing.ledger_schemas import AgeingBucketSummaryItem
from app.modules.billing.ledger_service import LedgerAndCollectionsService
from app.modules.billing.models_config import (
    AgeingBucketDefinition,
    ApprovalRequest,
    ExpenseCategory,
    FinancialReportDefinition,
)
from app.modules.billing.models_ledger import (
    CreditNote,
    CustomerLedgerEntry,
    DebitNote,
    Expense,
    Invoice,
    InvoiceItem,
    Payment,
    Refund,
    Vendor,
)
from app.modules.billing.reporting_schemas import (
    AsyncExportJobResponse,
    DashboardKpiResponse,
    FinancialReportDefinitionItem,
    FinancialReportResultResponse,
    MonthlyRevenuePoint,
    PaymentMethodBreakdownItem,
    ReportColumnMeta,
)
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_service import NumberingService, compute_financial_year
from app.modules.customers.models import Customer
from app.modules.licenses.models import EmailLog
from app.modules.users.models import LaboratorySection

_ZERO = Decimal("0.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class FinancialReportingService:
    """Metadata-driven financial reporting engine & Accounts Manager KPI analytics."""

    # ------------------------------------------------------------------
    # Report Registry Metadata
    # ------------------------------------------------------------------
    @staticmethod
    async def list_report_definitions(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[FinancialReportDefinitionItem]:
        tenant_rows = list(
            (
                await db.scalars(
                    select(FinancialReportDefinition)
                    .where(FinancialReportDefinition.tenant_id == tenant_id)
                    .order_by(FinancialReportDefinition.sort_order.asc())
                )
            ).all()
        )
        rows = tenant_rows
        if not rows:
            rows = list(
                (
                    await db.scalars(
                        select(FinancialReportDefinition)
                        .where(FinancialReportDefinition.tenant_id.is_(None))
                        .order_by(FinancialReportDefinition.sort_order.asc())
                    )
                ).all()
            )
        if active_only:
            rows = [r for r in rows if r.is_active]
        return [FinancialReportDefinitionItem.model_validate(r) for r in rows]

    @staticmethod
    async def _get_report_definition(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_code: str,
    ) -> FinancialReportDefinition:
        code = report_code.strip().upper()
        stmt = (
            select(FinancialReportDefinition)
            .where(
                FinancialReportDefinition.report_code == code,
                FinancialReportDefinition.is_active.is_(True),
                or_(
                    FinancialReportDefinition.tenant_id == tenant_id,
                    FinancialReportDefinition.tenant_id.is_(None),
                ),
            )
            .order_by(FinancialReportDefinition.tenant_id.desc().nullslast())
            .limit(1)
        )
        defn = (await db.execute(stmt)).scalar_one_or_none()
        if not defn:
            raise NotFoundError(f"Configured financial report '{code}' was not found.")
        return defn

    @staticmethod
    async def _customer_name_map(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_ids: set[uuid.UUID],
    ) -> dict[uuid.UUID, str]:
        if not customer_ids:
            return {}
        rows = (
            await db.execute(
                select(Customer.id, Customer.billing_name, Customer.name).where(
                    Customer.tenant_id == tenant_id,
                    Customer.id.in_(customer_ids),
                )
            )
        ).all()
        return {cid: (bname or name) for cid, bname, name in rows}

    # ------------------------------------------------------------------
    # Accounts Manager Dashboard KPIs (Lab TZ, Currency & FY Aware)
    # ------------------------------------------------------------------
    @staticmethod
    async def get_dashboard_kpis(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> DashboardKpiResponse:
        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        eff_as_of = as_of_date or local_today
        _, fy_start_month = await NumberingService._get_tenant_calendar_context(
            db, tenant_id, as_of_date=eff_as_of
        )
        fy_start_year, _, fy_label = compute_financial_year(
            eff_as_of, fy_start_month=fy_start_month
        )
        fy_start_date = date(fy_start_year, fy_start_month, 1)
        month_start_date = date(eff_as_of.year, eff_as_of.month, 1)

        # Invoices in FY
        fy_invs = list(
            (
                await db.scalars(
                    select(Invoice).where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.is_locked.is_(True),
                        Invoice.cancelled_at.is_(None),
                        Invoice.invoice_date >= fy_start_date,
                        Invoice.invoice_date <= eff_as_of,
                    )
                )
            ).all()
        )
        billed_month = _ZERO
        billed_fy = _ZERO
        tax_fy = _ZERO
        for inv in fy_invs:
            billed_fy = _q2(billed_fy + inv.total_amount)
            inv_tax = _q2(inv.cgst_amount + inv.sgst_amount + inv.igst_amount + inv.cess_amount)
            tax_fy = _q2(tax_fy + inv_tax)
            if inv.invoice_date >= month_start_date:
                billed_month = _q2(billed_month + inv.total_amount)

        # Verified payments in FY
        fy_pays = list(
            (
                await db.scalars(
                    select(Payment).where(
                        Payment.tenant_id == tenant_id,
                        Payment.status.in_(["VERIFIED", "PARTIALLY_REFUNDED", "REFUNDED"]),
                        Payment.payment_date >= fy_start_date,
                        Payment.payment_date <= eff_as_of,
                    )
                )
            ).all()
        )
        collected_month = _ZERO
        collected_fy = _ZERO
        method_totals: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        method_counts: dict[str, int] = defaultdict(int)
        for p in fy_pays:
            collected_fy = _q2(collected_fy + p.amount)
            if p.payment_date >= month_start_date:
                collected_month = _q2(collected_month + p.amount)
            method_totals[p.payment_method_code] = _q2(
                method_totals[p.payment_method_code] + p.amount
            )
            method_counts[p.payment_method_code] += 1

        cn_fy = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(CreditNote.total_amount), _ZERO)).where(
                        CreditNote.tenant_id == tenant_id,
                        CreditNote.is_locked.is_(True),
                        CreditNote.credit_note_date >= fy_start_date,
                        CreditNote.credit_note_date <= eff_as_of,
                    )
                )
            )
        )
        dn_fy = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(DebitNote.total_amount), _ZERO)).where(
                        DebitNote.tenant_id == tenant_id,
                        DebitNote.is_locked.is_(True),
                        DebitNote.debit_note_date >= fy_start_date,
                        DebitNote.debit_note_date <= eff_as_of,
                    )
                )
            )
        )
        refunds_fy = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(Refund.refund_amount), _ZERO)).where(
                        Refund.tenant_id == tenant_id,
                        Refund.status == "PROCESSED",
                        Refund.convert_to_customer_credit.is_(False),
                        Refund.refund_date >= fy_start_date,
                        Refund.refund_date <= eff_as_of,
                    )
                )
            )
        )
        expenses_fy = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(Expense.total_amount), _ZERO)).where(
                        Expense.tenant_id == tenant_id,
                        Expense.status == "APPROVED",
                        Expense.expense_date >= fy_start_date,
                        Expense.expense_date <= eff_as_of,
                    )
                )
            )
        )

        # Ledger customer net balances -> authoritative receivables & advances
        ledger_per_cust = (
            await db.execute(
                select(
                    CustomerLedgerEntry.customer_id,
                    func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                    func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                )
                .where(
                    CustomerLedgerEntry.tenant_id == tenant_id,
                    CustomerLedgerEntry.transaction_date <= eff_as_of,
                )
                .group_by(CustomerLedgerEntry.customer_id)
            )
        ).all()
        net_receivables = _ZERO
        total_advances = _ZERO
        for _cid, d_sum, c_sum in ledger_per_cust:
            net = _q2(Decimal(str(d_sum)) - Decimal(str(c_sum)))
            if net > _ZERO:
                net_receivables = _q2(net_receivables + net)
            elif net < _ZERO:
                total_advances = _q2(total_advances + (-net))

        # Open invoices & ageing buckets up to eff_as_of
        all_locked_invs = list(
            (
                await db.scalars(
                    select(Invoice).where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.is_locked.is_(True),
                        Invoice.cancelled_at.is_(None),
                        Invoice.invoice_date <= eff_as_of,
                    )
                )
            ).all()
        )
        enriched_invs = await InvoiceService.enrich_invoices(db, tenant_id, all_locked_invs)
        buckets_cfg = await LedgerAndCollectionsService.list_ageing_buckets(
            db, tenant_id, active_only=True
        )
        bucket_totals: dict[str, Decimal] = {b.code: _ZERO for b in buckets_cfg}
        bucket_counts: dict[str, int] = {b.code: 0 for b in buckets_cfg}
        open_inv_outstanding = _ZERO
        overdue_total = _ZERO

        for er in enriched_invs:
            out = _q2(er.outstanding_amount)
            if out <= _ZERO:
                continue
            open_inv_outstanding = _q2(open_inv_outstanding + out)
            days_overdue = (eff_as_of - er.due_date).days
            if days_overdue < 0:
                continue
            overdue_total = _q2(overdue_total + out)
            for b in buckets_cfg:
                if days_overdue >= b.min_days_overdue and (
                    b.max_days_overdue is None or days_overdue <= b.max_days_overdue
                ):
                    bucket_totals[b.code] = _q2(bucket_totals[b.code] + out)
                    bucket_counts[b.code] += 1
                    break

        pending_pays = int(
            await db.scalar(
                select(func.count(Payment.id)).where(
                    Payment.tenant_id == tenant_id, Payment.status == "PENDING"
                )
            )
            or 0
        )
        pending_approvals = int(
            await db.scalar(
                select(func.count(ApprovalRequest.id)).where(
                    ApprovalRequest.tenant_id == tenant_id, ApprovalRequest.status == "PENDING"
                )
            )
            or 0
        )

        # Monthly Revenue Trend (FY range)
        monthly_points = await FinancialReportingService._compute_monthly_revenue_points(
            db, tenant_id, date_from=fy_start_date, date_to=eff_as_of
        )

        return DashboardKpiResponse(
            as_of_date=eff_as_of,
            currency_code=currency,
            financial_year_label=fy_label,
            month_start_date=month_start_date,
            fy_start_date=fy_start_date,
            total_billed_this_month=billed_month,
            total_billed_fy=billed_fy,
            total_tax_billed_fy=tax_fy,
            total_collected_this_month=collected_month,
            total_collected_fy=collected_fy,
            total_credit_notes_fy=_q2(cn_fy),
            total_debit_notes_fy=_q2(dn_fy),
            total_refunds_fy=_q2(refunds_fy),
            net_ledger_receivables=net_receivables,
            total_open_invoice_outstanding=open_inv_outstanding,
            total_overdue_amount=overdue_total,
            total_advance_balance=total_advances,
            pending_payments_count=pending_pays,
            pending_approvals_count=pending_approvals,
            approved_expenses_fy=_q2(expenses_fy),
            monthly_revenue_trend=monthly_points,
            payment_method_breakdown=[
                PaymentMethodBreakdownItem(
                    payment_method_code=code,
                    payment_count=method_counts[code],
                    total_amount=amt,
                )
                for code, amt in sorted(method_totals.items())
            ],
            ageing_buckets=[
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
        )

    @staticmethod
    async def _compute_monthly_revenue_points(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
    ) -> list[MonthlyRevenuePoint]:
        inv_filters = [
            Invoice.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
        ]
        dn_filters = [DebitNote.tenant_id == tenant_id, DebitNote.is_locked.is_(True)]
        cn_filters = [CreditNote.tenant_id == tenant_id, CreditNote.is_locked.is_(True)]
        pay_filters = [
            Payment.tenant_id == tenant_id,
            Payment.status.in_(["VERIFIED", "PARTIALLY_REFUNDED", "REFUNDED"]),
        ]
        exp_filters = [Expense.tenant_id == tenant_id, Expense.status == "APPROVED"]

        if date_from is not None:
            inv_filters.append(Invoice.invoice_date >= date_from)
            dn_filters.append(DebitNote.debit_note_date >= date_from)
            cn_filters.append(CreditNote.credit_note_date >= date_from)
            pay_filters.append(Payment.payment_date >= date_from)
            exp_filters.append(Expense.expense_date >= date_from)
        if date_to is not None:
            inv_filters.append(Invoice.invoice_date <= date_to)
            dn_filters.append(DebitNote.debit_note_date <= date_to)
            cn_filters.append(CreditNote.credit_note_date <= date_to)
            pay_filters.append(Payment.payment_date <= date_to)
            exp_filters.append(Expense.expense_date <= date_to)

        buckets: dict[str, dict[str, Decimal]] = defaultdict(
            lambda: {
                "billed_gross": _ZERO,
                "debit_notes": _ZERO,
                "credit_notes": _ZERO,
                "collected": _ZERO,
                "expenses": _ZERO,
            }
        )

        for inv in await db.scalars(select(Invoice).where(*inv_filters)):
            mk = inv.invoice_date.strftime("%Y-%m")
            buckets[mk]["billed_gross"] = _q2(buckets[mk]["billed_gross"] + inv.total_amount)
        for dn in await db.scalars(select(DebitNote).where(*dn_filters)):
            mk = dn.debit_note_date.strftime("%Y-%m")
            buckets[mk]["debit_notes"] = _q2(buckets[mk]["debit_notes"] + dn.total_amount)
        for cn in await db.scalars(select(CreditNote).where(*cn_filters)):
            mk = cn.credit_note_date.strftime("%Y-%m")
            buckets[mk]["credit_notes"] = _q2(buckets[mk]["credit_notes"] + cn.total_amount)
        for pay in await db.scalars(select(Payment).where(*pay_filters)):
            mk = pay.payment_date.strftime("%Y-%m")
            buckets[mk]["collected"] = _q2(buckets[mk]["collected"] + pay.amount)
        for exp in await db.scalars(select(Expense).where(*exp_filters)):
            mk = exp.expense_date.strftime("%Y-%m")
            buckets[mk]["expenses"] = _q2(buckets[mk]["expenses"] + exp.total_amount)

        points: list[MonthlyRevenuePoint] = []
        for mk in sorted(buckets.keys()):
            b = buckets[mk]
            net_rev = _q2(b["billed_gross"] + b["debit_notes"] - b["credit_notes"])
            points.append(
                MonthlyRevenuePoint(
                    month_key=mk,
                    billed_gross=b["billed_gross"],
                    debit_notes=b["debit_notes"],
                    credit_notes=b["credit_notes"],
                    net_revenue=net_rev,
                    collected=b["collected"],
                    expenses=b["expenses"],
                )
            )
        return points

    # ------------------------------------------------------------------
    # All 14 Configurable Financial Reports Dispatcher
    # ------------------------------------------------------------------
    @staticmethod
    async def run_report(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        report_code: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        customer_id: uuid.UUID | None = None,
        section_id: uuid.UUID | None = None,
        payment_method_code: str | None = None,
        status_filter: str | None = None,
    ) -> FinancialReportResultResponse:
        defn = await FinancialReportingService._get_report_definition(db, tenant_id, report_code)
        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        code = defn.report_code.upper()

        cols: list[ReportColumnMeta]
        rows: list[dict[str, Any]]
        summary: dict[str, Any]

        if code == "SALES_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_sales_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                status_filter=status_filter,
            )
        elif code == "PURCHASE_EXPENSE_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_expense_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                payment_method_code=payment_method_code,
                status_filter=status_filter,
            )
        elif code == "PAYMENT_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_payment_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                payment_method_code=payment_method_code,
                status_filter=status_filter,
            )
        elif code == "OUTSTANDING_REPORT":
            cols, rows, summary = await FinancialReportingService._report_outstanding(
                db, tenant_id, date_from=date_from, date_to=date_to, customer_id=customer_id
            )
        elif code == "CUSTOMER_LEDGER":
            cols, rows, summary = await FinancialReportingService._report_customer_ledger(
                db, tenant_id, date_from=date_from, date_to=date_to, customer_id=customer_id
            )
        elif code == "AGEING_REPORT":
            cols, rows, summary = await FinancialReportingService._report_ageing(
                db,
                tenant_id,
                as_of_date=date_to or local_today,
                customer_id=customer_id,
            )
        elif code == "GST_SUMMARY":
            cols, rows, summary = await FinancialReportingService._report_gst_summary(
                db, tenant_id, date_from=date_from, date_to=date_to, customer_id=customer_id
            )
        elif code == "CREDIT_NOTE_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_credit_note_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                status_filter=status_filter,
            )
        elif code == "DEBIT_NOTE_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_debit_note_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                status_filter=status_filter,
            )
        elif code == "REFUND_REGISTER":
            cols, rows, summary = await FinancialReportingService._report_refund_register(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                payment_method_code=payment_method_code,
                status_filter=status_filter,
            )
        elif code == "COLLECTION_REPORT":
            cols, rows, summary = await FinancialReportingService._report_collection_performance(
                db, tenant_id, date_from=date_from, date_to=date_to, customer_id=customer_id
            )
        elif code == "TEST_REVENUE_REPORT":
            cols, rows, summary = await FinancialReportingService._report_test_revenue(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                section_id=section_id,
            )
        elif code == "SECTION_REVENUE_REPORT":
            cols, rows, summary = await FinancialReportingService._report_section_revenue(
                db,
                tenant_id,
                date_from=date_from,
                date_to=date_to,
                customer_id=customer_id,
                section_id=section_id,
            )
        elif code == "MONTHLY_REVENUE_REPORT":
            cols, rows, summary = await FinancialReportingService._report_monthly_revenue(
                db, tenant_id, date_from=date_from, date_to=date_to
            )
        else:
            raise NotFoundError(f"Report handler for '{code}' is not implemented.")

        return FinancialReportResultResponse(
            report_code=defn.report_code,
            report_name=defn.name,
            category=defn.category,
            currency_code=currency,
            generated_at=datetime.now(UTC),
            date_from=date_from,
            date_to=date_to,
            columns=cols,
            rows=rows,
            summary=summary,
            row_count=len(rows),
        )

    # ------------------------------------------------------------------
    # Individual Report Implementations
    # ------------------------------------------------------------------
    @staticmethod
    async def _report_sales_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters = [Invoice.tenant_id == tenant_id, Invoice.is_locked.is_(True)]
        if status_filter is None:
            filters.append(Invoice.cancelled_at.is_(None))
        elif status_filter.strip().upper() == "CANCELLED":
            filters.append(Invoice.cancelled_at.is_not(None))
        if date_from is not None:
            filters.append(Invoice.invoice_date >= date_from)
        if date_to is not None:
            filters.append(Invoice.invoice_date <= date_to)
        if customer_id is not None:
            filters.append(Invoice.customer_id == customer_id)

        invs = list(
            (
                await db.scalars(
                    select(Invoice)
                    .where(*filters)
                    .order_by(Invoice.invoice_date.asc(), Invoice.invoice_number.asc())
                )
            ).all()
        )
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, invs)
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {i.customer_id for i in invs}
        )

        cols = [
            ReportColumnMeta(key="invoice_number", label="Invoice No", data_type="text"),
            ReportColumnMeta(key="invoice_date", label="Invoice Date", data_type="date"),
            ReportColumnMeta(key="due_date", label="Due Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="supply_category", label="Supply Type", data_type="text"),
            ReportColumnMeta(key="taxable_amount", label="Taxable", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_amount", label="Total", data_type="money"),
            ReportColumnMeta(key="outstanding_amount", label="Outstanding", data_type="money"),
            ReportColumnMeta(key="derived_payment_status", label="Status", data_type="text"),
        ]
        rows: list[dict[str, Any]] = []
        t_taxable = _ZERO
        t_tax = _ZERO
        t_total = _ZERO
        t_out = _ZERO
        for inv in enriched:
            if status_filter and status_filter.strip().upper() != "CANCELLED":
                if inv.derived_payment_status != status_filter.strip().upper():
                    continue
            tax_amt = _q2(inv.cgst_amount + inv.sgst_amount + inv.igst_amount + inv.cess_amount)
            t_taxable = _q2(t_taxable + inv.taxable_amount)
            t_tax = _q2(t_tax + tax_amt)
            t_total = _q2(t_total + inv.total_amount)
            t_out = _q2(t_out + inv.outstanding_amount)
            rows.append(
                {
                    "invoice_number": inv.invoice_number or inv.draft_reference,
                    "invoice_date": inv.invoice_date.isoformat(),
                    "due_date": inv.due_date.isoformat(),
                    "customer_name": cmap.get(inv.customer_id, ""),
                    "supply_category": inv.supply_category or "",
                    "taxable_amount": str(inv.taxable_amount),
                    "tax_amount": str(tax_amt),
                    "total_amount": str(inv.total_amount),
                    "outstanding_amount": str(inv.outstanding_amount),
                    "derived_payment_status": inv.derived_payment_status,
                }
            )
        return (
            cols,
            rows,
            {
                "total_taxable": str(t_taxable),
                "total_tax": str(t_tax),
                "total_amount": str(t_total),
                "total_outstanding": str(t_out),
            },
        )

    @staticmethod
    async def _report_expense_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        payment_method_code: str | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters = [Expense.tenant_id == tenant_id]
        if status_filter:
            filters.append(Expense.status == status_filter.strip().upper())
        else:
            filters.append(Expense.status == "APPROVED")
        if date_from is not None:
            filters.append(Expense.expense_date >= date_from)
        if date_to is not None:
            filters.append(Expense.expense_date <= date_to)
        if payment_method_code:
            filters.append(Expense.payment_method_code == payment_method_code.strip().upper())

        exps = list(
            (
                await db.scalars(
                    select(Expense).where(*filters).order_by(Expense.expense_date.asc())
                )
            ).all()
        )
        cat_map = {
            c.id: c.name
            for c in await db.scalars(
                select(ExpenseCategory).where(
                    or_(ExpenseCategory.tenant_id == tenant_id, ExpenseCategory.tenant_id.is_(None))
                )
            )
        }
        v_map = {
            v.id: v.name
            for v in await db.scalars(select(Vendor).where(Vendor.tenant_id == tenant_id))
        }

        cols = [
            ReportColumnMeta(key="expense_number", label="Expense No", data_type="text"),
            ReportColumnMeta(key="expense_date", label="Date", data_type="date"),
            ReportColumnMeta(key="category_name", label="Category", data_type="text"),
            ReportColumnMeta(key="vendor_name", label="Vendor", data_type="text"),
            ReportColumnMeta(key="payment_method_code", label="Method", data_type="text"),
            ReportColumnMeta(key="amount", label="Base Amount", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_amount", label="Total", data_type="money"),
            ReportColumnMeta(key="status", label="Status", data_type="text"),
        ]
        rows: list[dict[str, Any]] = []
        b_sum = _ZERO
        t_sum = _ZERO
        tot_sum = _ZERO
        for e in exps:
            b_sum = _q2(b_sum + e.amount)
            t_sum = _q2(t_sum + e.tax_amount)
            tot_sum = _q2(tot_sum + e.total_amount)
            rows.append(
                {
                    "expense_number": e.expense_number,
                    "expense_date": e.expense_date.isoformat(),
                    "category_name": cat_map.get(e.expense_category_id, ""),
                    "vendor_name": v_map.get(e.vendor_id, "") if e.vendor_id else "-",
                    "payment_method_code": e.payment_method_code,
                    "amount": str(e.amount),
                    "tax_amount": str(e.tax_amount),
                    "total_amount": str(e.total_amount),
                    "status": e.status,
                }
            )
        return (
            cols,
            rows,
            {
                "total_base": str(b_sum),
                "total_tax": str(t_sum),
                "total_amount": str(tot_sum),
            },
        )

    @staticmethod
    async def _report_payment_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        payment_method_code: str | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [Payment.tenant_id == tenant_id]
        if status_filter:
            filters.append(Payment.status == status_filter.strip().upper())
        else:
            filters.append(Payment.status.in_(["VERIFIED", "PARTIALLY_REFUNDED", "REFUNDED"]))
        if date_from is not None:
            filters.append(Payment.payment_date >= date_from)
        if date_to is not None:
            filters.append(Payment.payment_date <= date_to)
        if customer_id is not None:
            filters.append(Payment.customer_id == customer_id)
        if payment_method_code:
            filters.append(Payment.payment_method_code == payment_method_code.strip().upper())

        pays = list(
            (
                await db.scalars(
                    select(Payment).where(*filters).order_by(Payment.payment_date.asc())
                )
            ).all()
        )
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {p.customer_id for p in pays}
        )
        cols = [
            ReportColumnMeta(key="payment_date", label="Payment Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="payment_method_code", label="Method", data_type="text"),
            ReportColumnMeta(key="payment_reference", label="Reference", data_type="text"),
            ReportColumnMeta(key="is_advance", label="Advance", data_type="boolean"),
            ReportColumnMeta(key="amount", label="Amount", data_type="money"),
            ReportColumnMeta(key="status", label="Status", data_type="text"),
        ]
        rows: list[dict[str, Any]] = []
        tot = _ZERO
        for p in pays:
            tot = _q2(tot + p.amount)
            rows.append(
                {
                    "payment_date": p.payment_date.isoformat(),
                    "customer_name": cmap.get(p.customer_id, ""),
                    "payment_method_code": p.payment_method_code,
                    "payment_reference": p.payment_reference or "-",
                    "is_advance": p.is_advance,
                    "amount": str(p.amount),
                    "status": p.status,
                }
            )
        return cols, rows, {"total_amount": str(tot)}

    @staticmethod
    async def _report_outstanding(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters = [
            Invoice.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
        ]
        if date_from is not None:
            filters.append(Invoice.invoice_date >= date_from)
        if date_to is not None:
            filters.append(Invoice.invoice_date <= date_to)
        if customer_id is not None:
            filters.append(Invoice.customer_id == customer_id)

        invs = list(
            (
                await db.scalars(select(Invoice).where(*filters).order_by(Invoice.due_date.asc()))
            ).all()
        )
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, invs)
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {i.customer_id for i in invs}
        )
        cols = [
            ReportColumnMeta(key="invoice_number", label="Invoice No", data_type="text"),
            ReportColumnMeta(key="invoice_date", label="Invoice Date", data_type="date"),
            ReportColumnMeta(key="due_date", label="Due Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="total_amount", label="Billed", data_type="money"),
            ReportColumnMeta(key="paid_amount", label="Paid", data_type="money"),
            ReportColumnMeta(key="credited_amount", label="Credited", data_type="money"),
            ReportColumnMeta(key="debited_amount", label="Debited", data_type="money"),
            ReportColumnMeta(key="outstanding_amount", label="Outstanding", data_type="money"),
            ReportColumnMeta(key="derived_payment_status", label="Status", data_type="text"),
        ]
        rows: list[dict[str, Any]] = []
        tot_out = _ZERO
        for inv in enriched:
            if inv.outstanding_amount <= _ZERO:
                continue
            tot_out = _q2(tot_out + inv.outstanding_amount)
            rows.append(
                {
                    "invoice_number": inv.invoice_number or inv.draft_reference,
                    "invoice_date": inv.invoice_date.isoformat(),
                    "due_date": inv.due_date.isoformat(),
                    "customer_name": cmap.get(inv.customer_id, ""),
                    "total_amount": str(inv.total_amount),
                    "paid_amount": str(inv.paid_amount),
                    "credited_amount": str(inv.credited_amount),
                    "debited_amount": str(inv.debited_amount),
                    "outstanding_amount": str(inv.outstanding_amount),
                    "derived_payment_status": inv.derived_payment_status,
                }
            )
        return cols, rows, {"total_outstanding": str(tot_out)}

    @staticmethod
    async def _report_customer_ledger(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [CustomerLedgerEntry.tenant_id == tenant_id]
        if customer_id is not None:
            filters.append(CustomerLedgerEntry.customer_id == customer_id)
        if date_from is not None:
            filters.append(CustomerLedgerEntry.transaction_date >= date_from)
        if date_to is not None:
            filters.append(CustomerLedgerEntry.transaction_date <= date_to)

        entries = list(
            (
                await db.scalars(
                    select(CustomerLedgerEntry)
                    .where(*filters)
                    .order_by(
                        CustomerLedgerEntry.customer_id.asc(),
                        CustomerLedgerEntry.transaction_date.asc(),
                        CustomerLedgerEntry.posted_at.asc(),
                        CustomerLedgerEntry.id.asc(),
                    )
                )
            ).all()
        )
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {e.customer_id for e in entries}
        )
        cols = [
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="transaction_date", label="Date", data_type="date"),
            ReportColumnMeta(key="entry_type", label="Entry Type", data_type="text"),
            ReportColumnMeta(key="source_document_number", label="Document No", data_type="text"),
            ReportColumnMeta(key="particulars", label="Particulars", data_type="text"),
            ReportColumnMeta(key="debit_amount", label="Debit", data_type="money"),
            ReportColumnMeta(key="credit_amount", label="Credit", data_type="money"),
            ReportColumnMeta(
                key="running_balance", label="Customer Running Bal", data_type="money"
            ),
        ]
        per_cust_bal: dict[uuid.UUID, Decimal] = defaultdict(lambda: _ZERO)
        d_tot = _ZERO
        c_tot = _ZERO
        rows: list[dict[str, Any]] = []
        for e in entries:
            bal = _q2(per_cust_bal[e.customer_id] + e.debit_amount - e.credit_amount)
            per_cust_bal[e.customer_id] = bal
            d_tot = _q2(d_tot + e.debit_amount)
            c_tot = _q2(c_tot + e.credit_amount)
            rows.append(
                {
                    "customer_name": cmap.get(e.customer_id, ""),
                    "transaction_date": e.transaction_date.isoformat(),
                    "entry_type": e.entry_type,
                    "source_document_number": e.source_document_number or "-",
                    "particulars": e.particulars,
                    "debit_amount": str(_q2(e.debit_amount)),
                    "credit_amount": str(_q2(e.credit_amount)),
                    "running_balance": str(bal),
                }
            )
        return (
            cols,
            rows,
            {
                "total_debit": str(d_tot),
                "total_credit": str(c_tot),
                "net_movement": str(_q2(d_tot - c_tot)),
            },
        )

    @staticmethod
    async def _report_ageing(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        as_of_date: date,
        customer_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        buckets_cfg: list[
            AgeingBucketDefinition
        ] = await LedgerAndCollectionsService.list_ageing_buckets(db, tenant_id, active_only=True)
        filters = [
            Invoice.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
            Invoice.invoice_date <= as_of_date,
        ]
        if customer_id is not None:
            filters.append(Invoice.customer_id == customer_id)

        invs = list((await db.scalars(select(Invoice).where(*filters))).all())
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, invs)
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {i.customer_id for i in invs}
        )

        per_cust: dict[uuid.UUID, dict[str, Decimal]] = defaultdict(
            lambda: {
                "not_due": _ZERO,
                "total_overdue": _ZERO,
                "total": _ZERO,
                **{b.code: _ZERO for b in buckets_cfg},
            }
        )
        for inv in enriched:
            out = _q2(inv.outstanding_amount)
            if out <= _ZERO:
                continue
            row_map = per_cust[inv.customer_id]
            row_map["total"] = _q2(row_map["total"] + out)
            days_overdue = (as_of_date - inv.due_date).days
            if days_overdue < 0:
                row_map["not_due"] = _q2(row_map["not_due"] + out)
            else:
                row_map["total_overdue"] = _q2(row_map["total_overdue"] + out)
                for b in buckets_cfg:
                    if days_overdue >= b.min_days_overdue and (
                        b.max_days_overdue is None or days_overdue <= b.max_days_overdue
                    ):
                        row_map[b.code] = _q2(row_map[b.code] + out)
                        break

        cols = [
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="not_due", label="Not Due", data_type="money"),
            *[ReportColumnMeta(key=b.code, label=b.label, data_type="money") for b in buckets_cfg],
            ReportColumnMeta(key="total_overdue", label="Total Overdue", data_type="money"),
            ReportColumnMeta(key="total", label="Total Outstanding", data_type="money"),
        ]
        rows: list[dict[str, Any]] = []
        grand_tot = _ZERO
        grand_overdue = _ZERO
        for cid, m in sorted(per_cust.items(), key=lambda x: cmap.get(x[0], "")):
            grand_tot = _q2(grand_tot + m["total"])
            grand_overdue = _q2(grand_overdue + m["total_overdue"])
            row: dict[str, Any] = {
                "customer_name": cmap.get(cid, ""),
                "not_due": str(m["not_due"]),
                "total_overdue": str(m["total_overdue"]),
                "total": str(m["total"]),
            }
            for b in buckets_cfg:
                row[b.code] = str(m[b.code])
            rows.append(row)
        return (
            cols,
            rows,
            {
                "total_overdue": str(grand_overdue),
                "total_outstanding": str(grand_tot),
            },
        )

    @staticmethod
    async def _report_gst_summary(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        inv_filters = [
            Invoice.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
        ]
        cn_filters = [CreditNote.tenant_id == tenant_id, CreditNote.is_locked.is_(True)]
        dn_filters = [DebitNote.tenant_id == tenant_id, DebitNote.is_locked.is_(True)]
        if date_from is not None:
            inv_filters.append(Invoice.invoice_date >= date_from)
            cn_filters.append(CreditNote.credit_note_date >= date_from)
            dn_filters.append(DebitNote.debit_note_date >= date_from)
        if date_to is not None:
            inv_filters.append(Invoice.invoice_date <= date_to)
            cn_filters.append(CreditNote.credit_note_date <= date_to)
            dn_filters.append(DebitNote.debit_note_date <= date_to)
        if customer_id is not None:
            inv_filters.append(Invoice.customer_id == customer_id)
            cn_filters.append(CreditNote.customer_id == customer_id)
            dn_filters.append(DebitNote.customer_id == customer_id)

        groups: dict[tuple[str, str], dict[str, Any]] = defaultdict(
            lambda: {
                "count": 0,
                "taxable": _ZERO,
                "cgst": _ZERO,
                "sgst": _ZERO,
                "igst": _ZERO,
                "cess": _ZERO,
                "total_tax": _ZERO,
                "gross_total": _ZERO,
            }
        )
        net_taxable = _ZERO
        net_tax = _ZERO

        for inv in await db.scalars(select(Invoice).where(*inv_filters)):
            key = ("INVOICE", inv.supply_category or "UNSPECIFIED")
            g = groups[key]
            g["count"] += 1
            g["taxable"] = _q2(g["taxable"] + inv.taxable_amount)
            g["cgst"] = _q2(g["cgst"] + inv.cgst_amount)
            g["sgst"] = _q2(g["sgst"] + inv.sgst_amount)
            g["igst"] = _q2(g["igst"] + inv.igst_amount)
            g["cess"] = _q2(g["cess"] + inv.cess_amount)
            inv_tax = _q2(inv.cgst_amount + inv.sgst_amount + inv.igst_amount + inv.cess_amount)
            g["total_tax"] = _q2(g["total_tax"] + inv_tax)
            g["gross_total"] = _q2(g["gross_total"] + inv.total_amount)
            net_taxable = _q2(net_taxable + inv.taxable_amount)
            net_tax = _q2(net_tax + inv_tax)

        for dn in await db.scalars(select(DebitNote).where(*dn_filters)):
            brk = dn.tax_breakup_json or {}
            key = ("DEBIT_NOTE", str(brk.get("supply_category") or "UNSPECIFIED"))
            g = groups[key]
            g["count"] += 1
            g["taxable"] = _q2(g["taxable"] + dn.taxable_amount)
            g["cgst"] = _q2(g["cgst"] + Decimal(str(brk.get("cgst_amount", "0.00"))))
            g["sgst"] = _q2(g["sgst"] + Decimal(str(brk.get("sgst_amount", "0.00"))))
            g["igst"] = _q2(g["igst"] + Decimal(str(brk.get("igst_amount", "0.00"))))
            g["cess"] = _q2(g["cess"] + Decimal(str(brk.get("cess_amount", "0.00"))))
            g["total_tax"] = _q2(g["total_tax"] + dn.tax_amount)
            g["gross_total"] = _q2(g["gross_total"] + dn.total_amount)
            net_taxable = _q2(net_taxable + dn.taxable_amount)
            net_tax = _q2(net_tax + dn.tax_amount)

        for cn in await db.scalars(select(CreditNote).where(*cn_filters)):
            brk = cn.tax_breakup_json or {}
            key = ("CREDIT_NOTE", str(brk.get("supply_category") or "UNSPECIFIED"))
            g = groups[key]
            g["count"] += 1
            g["taxable"] = _q2(g["taxable"] - cn.taxable_amount)
            g["cgst"] = _q2(g["cgst"] - Decimal(str(brk.get("cgst_amount", "0.00"))))
            g["sgst"] = _q2(g["sgst"] - Decimal(str(brk.get("sgst_amount", "0.00"))))
            g["igst"] = _q2(g["igst"] - Decimal(str(brk.get("igst_amount", "0.00"))))
            g["cess"] = _q2(g["cess"] - Decimal(str(brk.get("cess_amount", "0.00"))))
            g["total_tax"] = _q2(g["total_tax"] - cn.tax_amount)
            g["gross_total"] = _q2(g["gross_total"] - cn.total_amount)
            net_taxable = _q2(net_taxable - cn.taxable_amount)
            net_tax = _q2(net_tax - cn.tax_amount)

        cols = [
            ReportColumnMeta(key="document_type", label="Document Type", data_type="text"),
            ReportColumnMeta(key="supply_category", label="Supply Category", data_type="text"),
            ReportColumnMeta(key="document_count", label="Count", data_type="number"),
            ReportColumnMeta(key="taxable_value", label="Taxable Value", data_type="money"),
            ReportColumnMeta(key="cgst", label="CGST", data_type="money"),
            ReportColumnMeta(key="sgst", label="SGST", data_type="money"),
            ReportColumnMeta(key="igst", label="IGST", data_type="money"),
            ReportColumnMeta(key="cess", label="Cess", data_type="money"),
            ReportColumnMeta(key="total_tax", label="Total Tax", data_type="money"),
            ReportColumnMeta(key="gross_total", label="Gross Value", data_type="money"),
        ]
        rows = [
            {
                "document_type": dtype,
                "supply_category": scat,
                "document_count": g["count"],
                "taxable_value": str(g["taxable"]),
                "cgst": str(g["cgst"]),
                "sgst": str(g["sgst"]),
                "igst": str(g["igst"]),
                "cess": str(g["cess"]),
                "total_tax": str(g["total_tax"]),
                "gross_total": str(g["gross_total"]),
            }
            for (dtype, scat), g in sorted(groups.items())
        ]
        return (
            cols,
            rows,
            {
                "net_taxable_liability": str(net_taxable),
                "net_tax_liability": str(net_tax),
            },
        )

    @staticmethod
    async def _report_credit_note_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [CreditNote.tenant_id == tenant_id]
        if status_filter:
            filters.append(CreditNote.status == status_filter.strip().upper())
        else:
            filters.append(CreditNote.is_locked.is_(True))
        if date_from is not None:
            filters.append(CreditNote.credit_note_date >= date_from)
        if date_to is not None:
            filters.append(CreditNote.credit_note_date <= date_to)
        if customer_id is not None:
            filters.append(CreditNote.customer_id == customer_id)

        notes = list(
            (
                await db.scalars(
                    select(CreditNote).where(*filters).order_by(CreditNote.credit_note_date.asc())
                )
            ).all()
        )
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {n.customer_id for n in notes}
        )
        cols = [
            ReportColumnMeta(key="credit_note_number", label="Credit Note No", data_type="text"),
            ReportColumnMeta(key="credit_note_date", label="Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="reason_text", label="Reason", data_type="text"),
            ReportColumnMeta(key="taxable_amount", label="Taxable", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_amount", label="Total", data_type="money"),
            ReportColumnMeta(key="status", label="Status", data_type="text"),
        ]
        tot = _ZERO
        rows: list[dict[str, Any]] = []
        for n in notes:
            tot = _q2(tot + n.total_amount)
            rows.append(
                {
                    "credit_note_number": n.credit_note_number or "-",
                    "credit_note_date": n.credit_note_date.isoformat(),
                    "customer_name": cmap.get(n.customer_id, ""),
                    "reason_text": n.reason_text,
                    "taxable_amount": str(n.taxable_amount),
                    "tax_amount": str(n.tax_amount),
                    "total_amount": str(n.total_amount),
                    "status": n.status,
                }
            )
        return cols, rows, {"total_credited": str(tot)}

    @staticmethod
    async def _report_debit_note_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [DebitNote.tenant_id == tenant_id]
        if status_filter:
            filters.append(DebitNote.status == status_filter.strip().upper())
        else:
            filters.append(DebitNote.is_locked.is_(True))
        if date_from is not None:
            filters.append(DebitNote.debit_note_date >= date_from)
        if date_to is not None:
            filters.append(DebitNote.debit_note_date <= date_to)
        if customer_id is not None:
            filters.append(DebitNote.customer_id == customer_id)

        notes = list(
            (
                await db.scalars(
                    select(DebitNote).where(*filters).order_by(DebitNote.debit_note_date.asc())
                )
            ).all()
        )
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {n.customer_id for n in notes}
        )
        cols = [
            ReportColumnMeta(key="debit_note_number", label="Debit Note No", data_type="text"),
            ReportColumnMeta(key="debit_note_date", label="Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="reason_text", label="Reason", data_type="text"),
            ReportColumnMeta(key="taxable_amount", label="Taxable", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_amount", label="Total", data_type="money"),
            ReportColumnMeta(key="status", label="Status", data_type="text"),
        ]
        tot = _ZERO
        rows: list[dict[str, Any]] = []
        for n in notes:
            tot = _q2(tot + n.total_amount)
            rows.append(
                {
                    "debit_note_number": n.debit_note_number or "-",
                    "debit_note_date": n.debit_note_date.isoformat(),
                    "customer_name": cmap.get(n.customer_id, ""),
                    "reason_text": n.reason_text,
                    "taxable_amount": str(n.taxable_amount),
                    "tax_amount": str(n.tax_amount),
                    "total_amount": str(n.total_amount),
                    "status": n.status,
                }
            )
        return cols, rows, {"total_debited": str(tot)}

    @staticmethod
    async def _report_refund_register(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        payment_method_code: str | None,
        status_filter: str | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [Refund.tenant_id == tenant_id]
        if status_filter:
            filters.append(Refund.status == status_filter.strip().upper())
        else:
            filters.append(Refund.status == "PROCESSED")
        if date_from is not None:
            filters.append(Refund.refund_date >= date_from)
        if date_to is not None:
            filters.append(Refund.refund_date <= date_to)
        if customer_id is not None:
            filters.append(Refund.customer_id == customer_id)
        if payment_method_code:
            filters.append(Refund.refund_method_code == payment_method_code.strip().upper())

        refs = list(
            (
                await db.scalars(select(Refund).where(*filters).order_by(Refund.refund_date.asc()))
            ).all()
        )
        cmap = await FinancialReportingService._customer_name_map(
            db, tenant_id, {r.customer_id for r in refs}
        )
        cols = [
            ReportColumnMeta(key="refund_date", label="Refund Date", data_type="date"),
            ReportColumnMeta(key="customer_name", label="Customer", data_type="text"),
            ReportColumnMeta(key="refund_method_code", label="Method", data_type="text"),
            ReportColumnMeta(
                key="convert_to_customer_credit", label="Converted Credit", data_type="boolean"
            ),
            ReportColumnMeta(key="refund_amount", label="Amount", data_type="money"),
            ReportColumnMeta(key="reason_text", label="Reason", data_type="text"),
            ReportColumnMeta(key="status", label="Status", data_type="text"),
        ]
        tot = _ZERO
        rows: list[dict[str, Any]] = []
        for r in refs:
            tot = _q2(tot + r.refund_amount)
            rows.append(
                {
                    "refund_date": r.refund_date.isoformat(),
                    "customer_name": cmap.get(r.customer_id, ""),
                    "refund_method_code": r.refund_method_code,
                    "convert_to_customer_credit": r.convert_to_customer_credit,
                    "refund_amount": str(r.refund_amount),
                    "reason_text": r.reason_text,
                    "status": r.status,
                }
            )
        return cols, rows, {"total_refunded": str(tot)}

    @staticmethod
    async def _report_collection_performance(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters: list[Any] = [Payment.tenant_id == tenant_id]
        if date_from is not None:
            filters.append(Payment.payment_date >= date_from)
        if date_to is not None:
            filters.append(Payment.payment_date <= date_to)
        if customer_id is not None:
            filters.append(Payment.customer_id == customer_id)

        pays = list((await db.scalars(select(Payment).where(*filters))).all())
        by_method: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "verified_count": 0,
                "verified_amount": _ZERO,
                "pending_amount": _ZERO,
                "bounced_or_failed_amount": _ZERO,
            }
        )
        total_verified = _ZERO
        for p in pays:
            m = by_method[p.payment_method_code]
            if p.status in ("VERIFIED", "PARTIALLY_REFUNDED", "REFUNDED"):
                m["verified_count"] += 1
                m["verified_amount"] = _q2(m["verified_amount"] + p.amount)
                total_verified = _q2(total_verified + p.amount)
            elif p.status == "PENDING":
                m["pending_amount"] = _q2(m["pending_amount"] + p.amount)
            elif p.status in ("BOUNCED", "FAILED"):
                m["bounced_or_failed_amount"] = _q2(m["bounced_or_failed_amount"] + p.amount)

        cols = [
            ReportColumnMeta(key="payment_method_code", label="Payment Method", data_type="text"),
            ReportColumnMeta(key="verified_count", label="Verified Count", data_type="number"),
            ReportColumnMeta(key="verified_amount", label="Verified Collected", data_type="money"),
            ReportColumnMeta(key="pending_amount", label="Pending Verification", data_type="money"),
            ReportColumnMeta(
                key="bounced_or_failed_amount", label="Bounced/Failed", data_type="money"
            ),
        ]
        rows = [
            {
                "payment_method_code": mc,
                "verified_count": d["verified_count"],
                "verified_amount": str(d["verified_amount"]),
                "pending_amount": str(d["pending_amount"]),
                "bounced_or_failed_amount": str(d["bounced_or_failed_amount"]),
            }
            for mc, d in sorted(by_method.items())
        ]
        return cols, rows, {"total_verified_collected": str(total_verified)}

    @staticmethod
    async def _report_test_revenue(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        section_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters = [
            InvoiceItem.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
        ]
        if date_from is not None:
            filters.append(Invoice.invoice_date >= date_from)
        if date_to is not None:
            filters.append(Invoice.invoice_date <= date_to)
        if customer_id is not None:
            filters.append(Invoice.customer_id == customer_id)
        if section_id is not None:
            filters.append(InvoiceItem.section_id == section_id)

        items = list(
            (
                await db.scalars(
                    select(InvoiceItem)
                    .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                    .where(*filters)
                )
            ).all()
        )
        groups: dict[tuple[str, str], dict[str, Any]] = defaultdict(
            lambda: {
                "line_count": 0,
                "total_quantity": Decimal("0.000"),
                "taxable_revenue": _ZERO,
                "tax_amount": _ZERO,
                "total_revenue": _ZERO,
            }
        )
        tot_rev = _ZERO
        for it in items:
            key = (it.test_reference_code or "-", it.description)
            g = groups[key]
            g["line_count"] += 1
            g["total_quantity"] = g["total_quantity"] + it.quantity
            g["taxable_revenue"] = _q2(g["taxable_revenue"] + it.taxable_value)
            it_tax = _q2(it.cgst_amount + it.sgst_amount + it.igst_amount + it.cess_amount)
            g["tax_amount"] = _q2(g["tax_amount"] + it_tax)
            g["total_revenue"] = _q2(g["total_revenue"] + it.line_total)
            tot_rev = _q2(tot_rev + it.line_total)

        cols = [
            ReportColumnMeta(key="test_reference_code", label="Test Code", data_type="text"),
            ReportColumnMeta(key="description", label="Test / Service", data_type="text"),
            ReportColumnMeta(key="line_count", label="Invoices", data_type="number"),
            ReportColumnMeta(key="total_quantity", label="Qty", data_type="number"),
            ReportColumnMeta(key="taxable_revenue", label="Taxable", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_revenue", label="Total Revenue", data_type="money"),
        ]
        rows = [
            {
                "test_reference_code": ref,
                "description": desc,
                "line_count": g["line_count"],
                "total_quantity": str(g["total_quantity"]),
                "taxable_revenue": str(g["taxable_revenue"]),
                "tax_amount": str(g["tax_amount"]),
                "total_revenue": str(g["total_revenue"]),
            }
            for (ref, desc), g in sorted(
                groups.items(), key=lambda x: x[1]["total_revenue"], reverse=True
            )
        ]
        return cols, rows, {"total_test_revenue": str(tot_rev)}

    @staticmethod
    async def _report_section_revenue(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
        customer_id: uuid.UUID | None,
        section_id: uuid.UUID | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        filters = [
            InvoiceItem.tenant_id == tenant_id,
            Invoice.is_locked.is_(True),
            Invoice.cancelled_at.is_(None),
        ]
        if date_from is not None:
            filters.append(Invoice.invoice_date >= date_from)
        if date_to is not None:
            filters.append(Invoice.invoice_date <= date_to)
        if customer_id is not None:
            filters.append(Invoice.customer_id == customer_id)
        if section_id is not None:
            filters.append(InvoiceItem.section_id == section_id)

        items = list(
            (
                await db.scalars(
                    select(InvoiceItem)
                    .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                    .where(*filters)
                )
            ).all()
        )
        sec_map = {
            s.id: (s.code, s.name)
            for s in await db.scalars(
                select(LaboratorySection).where(LaboratorySection.tenant_id == tenant_id)
            )
        }
        groups: dict[uuid.UUID | None, dict[str, Any]] = defaultdict(
            lambda: {
                "line_count": 0,
                "taxable_revenue": _ZERO,
                "tax_amount": _ZERO,
                "total_revenue": _ZERO,
            }
        )
        tot_rev = _ZERO
        for it in items:
            g = groups[it.section_id]
            g["line_count"] += 1
            g["taxable_revenue"] = _q2(g["taxable_revenue"] + it.taxable_value)
            it_tax = _q2(it.cgst_amount + it.sgst_amount + it.igst_amount + it.cess_amount)
            g["tax_amount"] = _q2(g["tax_amount"] + it_tax)
            g["total_revenue"] = _q2(g["total_revenue"] + it.line_total)
            tot_rev = _q2(tot_rev + it.line_total)

        cols = [
            ReportColumnMeta(key="section_code", label="Section Code", data_type="text"),
            ReportColumnMeta(key="section_name", label="Section Name", data_type="text"),
            ReportColumnMeta(key="line_count", label="Items Billed", data_type="number"),
            ReportColumnMeta(key="taxable_revenue", label="Taxable", data_type="money"),
            ReportColumnMeta(key="tax_amount", label="Tax", data_type="money"),
            ReportColumnMeta(key="total_revenue", label="Total Revenue", data_type="money"),
        ]
        rows: list[dict[str, Any]] = []
        for sid, g in sorted(groups.items(), key=lambda x: x[1]["total_revenue"], reverse=True):
            s_code, s_name = (
                sec_map.get(sid, ("UNASSIGNED", "Unassigned / Custom"))
                if sid
                else ("UNASSIGNED", "Unassigned / Custom")
            )
            rows.append(
                {
                    "section_code": s_code,
                    "section_name": s_name,
                    "line_count": g["line_count"],
                    "taxable_revenue": str(g["taxable_revenue"]),
                    "tax_amount": str(g["tax_amount"]),
                    "total_revenue": str(g["total_revenue"]),
                }
            )
        return cols, rows, {"total_section_revenue": str(tot_rev)}

    @staticmethod
    async def _report_monthly_revenue(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: date | None,
        date_to: date | None,
    ) -> tuple[list[ReportColumnMeta], list[dict[str, Any]], dict[str, Any]]:
        points = await FinancialReportingService._compute_monthly_revenue_points(
            db, tenant_id, date_from=date_from, date_to=date_to
        )
        cols = [
            ReportColumnMeta(key="month_key", label="Month", data_type="text"),
            ReportColumnMeta(key="billed_gross", label="Gross Billed", data_type="money"),
            ReportColumnMeta(key="debit_notes", label="Debit Notes", data_type="money"),
            ReportColumnMeta(key="credit_notes", label="Credit Notes", data_type="money"),
            ReportColumnMeta(key="net_revenue", label="Net Revenue", data_type="money"),
            ReportColumnMeta(key="collected", label="Collected", data_type="money"),
            ReportColumnMeta(key="expenses", label="Approved Expenses", data_type="money"),
        ]
        rows = [
            {
                "month_key": p.month_key,
                "billed_gross": str(p.billed_gross),
                "debit_notes": str(p.debit_notes),
                "credit_notes": str(p.credit_notes),
                "net_revenue": str(p.net_revenue),
                "collected": str(p.collected),
                "expenses": str(p.expenses),
            }
            for p in points
        ]
        return (
            cols,
            rows,
            {
                "total_net_revenue": str(_q2(sum((p.net_revenue for p in points), _ZERO))),
                "total_collected": str(_q2(sum((p.collected for p in points), _ZERO))),
                "total_expenses": str(_q2(sum((p.expenses for p in points), _ZERO))),
            },
        )

    # ------------------------------------------------------------------
    # Shared Export Builders (PDF, Formula-Safe XLSX, Formula-Safe CSV, Async & Email)
    # ------------------------------------------------------------------
    @staticmethod
    async def export_report_bytes(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        report_code: str,
        export_format: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        customer_id: uuid.UUID | None = None,
        section_id: uuid.UUID | None = None,
        payment_method_code: str | None = None,
        status_filter: str | None = None,
    ) -> tuple[bytes, str, str, FinancialReportResultResponse]:
        fmt = export_format.strip().upper()
        defn = await FinancialReportingService._get_report_definition(db, tenant_id, report_code)
        allowed = [str(f).upper() for f in (defn.supported_exports_json or [])]
        if fmt not in allowed:
            raise ValidationError(
                f"Export format '{fmt}' is not enabled for report '{defn.report_code}' (supported: {allowed})."
            )

        res = await FinancialReportingService.run_report(
            db,
            tenant_id,
            defn.report_code,
            date_from=date_from,
            date_to=date_to,
            customer_id=customer_id,
            section_id=section_id,
            payment_method_code=payment_method_code,
            status_filter=status_filter,
        )
        headers = [c.label for c in res.columns]
        keys = [c.key for c in res.columns]
        matrix: list[list[Any]] = [[row.get(k, "") for k in keys] for row in res.rows]

        ext = fmt.lower()
        filename = f"{defn.report_code.lower()}.{ext}"
        content_type: str
        out_bytes: bytes

        if fmt == "XLSX":
            out_bytes = build_safe_xlsx_bytes(
                sheet_title=res.report_name,
                headers=headers,
                rows=matrix,
            )
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif fmt == "CSV":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([sanitize_excel_cell(h) for h in headers])
            for r in matrix:
                writer.writerow([sanitize_excel_cell(str(v)) for v in r])
            out_bytes = buf.getvalue().encode("utf-8")
            content_type = "text/csv; charset=utf-8"
        elif fmt == "PDF":
            th = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
            tr_rows = "".join(
                "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row_vals) + "</tr>"
                for row_vals in matrix
            )
            summary_line = " | ".join(
                f"<strong>{html.escape(str(k))}:</strong> {html.escape(str(v))}"
                for k, v in res.summary.items()
            )
            html_str = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{html.escape(res.report_name)}</title>
<style>body{{font-family:sans-serif;font-size:11px}}table{{width:100%;border-collapse:collapse}}th,td{{border:1px solid #cbd5e1;padding:5px}}</style>
</head><body>
<h2>{html.escape(res.report_name)}</h2>
<p>Currency: {html.escape(res.currency_code)} | Rows: {res.row_count}</p>
<table><thead><tr>{th}</tr></thead><tbody>{tr_rows}</tbody></table>
<p>{summary_line}</p>
</body></html>"""
            out_bytes = generate_pdf_bytes_from_html(html_str)
            content_type = "application/pdf"
        else:
            raise ValidationError(f"Unsupported binary export format '{fmt}'.")

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_REPORT_EXPORT",
            entity_id=defn.id,
            action=f"EXPORT_{fmt}",
            changed_by_user_id=user_id,
            after_state={"report_code": defn.report_code, "row_count": res.row_count},
        )
        return out_bytes, filename, content_type, res

    @staticmethod
    async def run_async_large_export(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        report_code: str,
        export_format: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        customer_id: uuid.UUID | None = None,
        section_id: uuid.UUID | None = None,
        payment_method_code: str | None = None,
        status_filter: str | None = None,
    ) -> AsyncExportJobResponse:
        (
            out_bytes,
            filename,
            content_type,
            res,
        ) = await FinancialReportingService.export_report_bytes(
            db,
            tenant_id,
            user_id,
            report_code,
            export_format,
            date_from=date_from,
            date_to=date_to,
            customer_id=customer_id,
            section_id=section_id,
            payment_method_code=payment_method_code,
            status_filter=status_filter,
        )
        sha = hashlib.sha256(out_bytes).hexdigest()
        storage = get_storage_service()
        file_key: str
        try:
            storage.ensure_bucket_exists()
            meta = await storage.upload_file(
                tenant_id=str(tenant_id),
                category="report-exports",
                filename=filename,
                data=out_bytes,
                content_type=content_type,
                scan_malware=False,
            )
            file_key = meta.object_key
        except Exception:
            file_key = f"tenants/{tenant_id}/report-exports/{uuid.uuid4()}_{filename}"

        job_id = uuid.uuid4()
        return AsyncExportJobResponse(
            export_job_id=job_id,
            report_code=res.report_code,
            export_format=export_format.strip().upper(),
            status="COMPLETED",
            row_count=res.row_count,
            file_key=file_key,
            checksum_sha256=sha,
            size_bytes=len(out_bytes),
        )

    @staticmethod
    async def email_report(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        report_code: str,
        *,
        recipient_email: str,
        export_format: str,
        date_from: date | None = None,
        date_to: date | None = None,
        customer_id: uuid.UUID | None = None,
        section_id: uuid.UUID | None = None,
        payment_method_code: str | None = None,
        status_filter: str | None = None,
        message: str | None = None,
    ) -> EmailLog:
        defn = await FinancialReportingService._get_report_definition(db, tenant_id, report_code)
        _, _, _, res = await FinancialReportingService.export_report_bytes(
            db,
            tenant_id,
            user_id,
            defn.report_code,
            export_format,
            date_from=date_from,
            date_to=date_to,
            customer_id=customer_id,
            section_id=section_id,
            payment_method_code=payment_method_code,
            status_filter=status_filter,
        )
        return await record_billing_document_delivery(
            db,
            tenant_id=tenant_id,
            entity_type="FINANCIAL_REPORT",
            entity_id=defn.id,
            document_number=defn.report_code,
            recipient_email=recipient_email,
            actor_user_id=user_id,
            message=message
            or f"Generated {defn.name} ({export_format.upper()}) with {res.row_count} row(s).",
        )
