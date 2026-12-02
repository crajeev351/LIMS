"""Pydantic Schemas for Module 9 Part L9.12 — Accounts Dashboard KPIs & 14 Financial Reports."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.billing.ledger_schemas import AgeingBucketSummaryItem


class FinancialReportDefinitionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_code: str
    name: str
    description: str
    category: str
    supported_exports_json: list[str]
    required_permission_code: str
    sort_order: int
    is_active: bool


class MonthlyRevenuePoint(BaseModel):
    month_key: str
    billed_gross: Decimal
    debit_notes: Decimal
    credit_notes: Decimal
    net_revenue: Decimal
    collected: Decimal
    expenses: Decimal


class PaymentMethodBreakdownItem(BaseModel):
    payment_method_code: str
    payment_count: int
    total_amount: Decimal


class DashboardKpiResponse(BaseModel):
    as_of_date: date
    currency_code: str
    financial_year_label: str
    month_start_date: date
    fy_start_date: date
    total_billed_this_month: Decimal
    total_billed_fy: Decimal
    total_tax_billed_fy: Decimal
    total_collected_this_month: Decimal
    total_collected_fy: Decimal
    total_credit_notes_fy: Decimal
    total_debit_notes_fy: Decimal
    total_refunds_fy: Decimal
    net_ledger_receivables: Decimal
    total_open_invoice_outstanding: Decimal
    total_overdue_amount: Decimal
    total_advance_balance: Decimal
    pending_payments_count: int
    pending_approvals_count: int
    approved_expenses_fy: Decimal
    monthly_revenue_trend: list[MonthlyRevenuePoint]
    payment_method_breakdown: list[PaymentMethodBreakdownItem]
    ageing_buckets: list[AgeingBucketSummaryItem]


class ReportColumnMeta(BaseModel):
    key: str
    label: str
    data_type: Literal["text", "date", "money", "number", "boolean"] = "text"


class FinancialReportResultResponse(BaseModel):
    report_code: str
    report_name: str
    category: str
    currency_code: str
    generated_at: datetime
    date_from: date | None = None
    date_to: date | None = None
    columns: list[ReportColumnMeta]
    rows: list[dict[str, Any]]
    summary: dict[str, Any]
    row_count: int


class AsyncExportJobResponse(BaseModel):
    export_job_id: uuid.UUID
    report_code: str
    export_format: str
    status: str
    row_count: int
    file_key: str
    checksum_sha256: str
    size_bytes: int


class SendReportEmailRequest(BaseModel):
    recipient_email: str = Field(..., min_length=5, max_length=255)
    export_format: Literal["PDF", "XLSX", "CSV"] = "PDF"
    date_from: date | None = None
    date_to: date | None = None
    customer_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    payment_method_code: str | None = None
    status: str | None = None
    message: str | None = Field(default=None, max_length=500)
