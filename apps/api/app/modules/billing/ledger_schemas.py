"""Pydantic Schemas for Module 9 Part L9.9 — Customer Ledger, Ageing & Collections."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class LedgerStatementEntryItem(BaseModel):
    id: uuid.UUID
    transaction_date: date
    posted_at: datetime
    entry_type: str
    source_entity_type: str
    source_entity_id: uuid.UUID
    source_document_number: str | None = None
    particulars: str
    currency_code: str
    debit_amount: Decimal
    credit_amount: Decimal
    running_balance: Decimal
    reversal_of_entry_id: uuid.UUID | None = None


class CustomerLedgerStatementResponse(BaseModel):
    customer_id: uuid.UUID
    customer_name: str
    currency_code: str
    date_from: date | None = None
    date_to: date | None = None
    opening_balance_brought_forward: Decimal
    period_total_debit: Decimal
    period_total_credit: Decimal
    closing_balance: Decimal
    current_advance_balance: Decimal
    entries: list[LedgerStatementEntryItem]


class OpeningBalanceCreateRequest(BaseModel):
    customer_id: uuid.UUID
    as_of_date: date
    balance_side: Literal["DEBIT", "CREDIT"]
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    remarks: str | None = Field(default=None, max_length=500)
    change_reason: str | None = Field(default=None, max_length=500)


class OpeningBalanceDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=500)


class OpeningBalanceResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    as_of_date: date
    balance_side: str
    amount: Decimal
    currency_code: str
    remarks: str | None = None
    status: str
    approval_request_id: uuid.UUID | None = None
    posted_ledger_entry_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AgeingBucketConfigItem(BaseModel):
    id: uuid.UUID
    code: str
    label: str
    min_days_overdue: int
    max_days_overdue: int | None = None
    sort_order: int
    color_code: str | None = None
    is_active: bool

    model_config = {"from_attributes": True}


class AgeingBucketUpsertRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    label: str = Field(..., min_length=2, max_length=100)
    min_days_overdue: int = Field(..., ge=0)
    max_days_overdue: int | None = Field(default=None, ge=0)
    sort_order: int = Field(default=1, ge=1)
    color_code: str | None = Field(default=None, max_length=30)
    is_active: bool = True


class CollectionStatusConfigItem(BaseModel):
    id: uuid.UUID
    code: str
    display_name: str
    color_code: str | None = None
    is_terminal: bool
    sort_order: int
    is_active: bool

    model_config = {"from_attributes": True}


class CollectionStatusUpsertRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    display_name: str = Field(..., min_length=2, max_length=100)
    color_code: str | None = Field(default=None, max_length=30)
    is_terminal: bool = False
    sort_order: int = Field(default=1, ge=1)
    is_active: bool = True


class AgeingBucketSummaryItem(BaseModel):
    bucket_code: str
    label: str
    min_days_overdue: int
    max_days_overdue: int | None = None
    color_code: str | None = None
    invoice_count: int
    amount: Decimal


class OverdueInvoiceDetailItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    invoice_date: date
    due_date: date
    days_overdue: int
    bucket_code: str | None = None
    bucket_label: str | None = None
    total_amount: Decimal
    paid_amount: Decimal
    credited_amount: Decimal
    debited_amount: Decimal
    outstanding_amount: Decimal
    derived_payment_status: str


class CustomerAgeingResponse(BaseModel):
    customer_id: uuid.UUID
    customer_name: str
    currency_code: str
    as_of_date: date
    total_outstanding_invoices: Decimal
    total_overdue: Decimal
    total_not_due: Decimal
    buckets: list[AgeingBucketSummaryItem]
    overdue_invoices: list[OverdueInvoiceDetailItem]
    latest_collection_status_code: str | None = None
    latest_commitment_date: date | None = None


class CollectionFollowUpCreateRequest(BaseModel):
    customer_id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    collection_status_code: str = Field(..., min_length=2, max_length=40)
    commitment_date: date | None = None
    note_text: str = Field(..., min_length=3, max_length=2000)


class CollectionFollowUpResponse(BaseModel):
    id: uuid.UUID
    customer_id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    collection_status_code: str
    collection_status_label: str
    commitment_date: date | None = None
    note_text: str
    created_by: uuid.UUID | None = None
    created_at: datetime


class SendStatementEmailRequest(BaseModel):
    recipient_email: str | None = Field(default=None, max_length=255)
    date_from: date | None = None
    date_to: date | None = None
    message: str | None = Field(default=None, max_length=500)


class SendReminderRequest(BaseModel):
    recipient_email: str | None = Field(default=None, max_length=255)
    invoice_ids: list[uuid.UUID] | None = None
    message: str | None = Field(default=None, max_length=1000)


class ReminderDispatchResponse(BaseModel):
    customer_id: uuid.UUID
    dispatched_to_email: str
    overdue_invoice_count: int
    total_overdue_amount: Decimal
    email_log_id: uuid.UUID
    mutated_financial_balances: bool = False


class CustomerReconciliationItem(BaseModel):
    customer_id: uuid.UUID
    ledger_net_balance: Decimal
    derived_documents_net_balance: Decimal
    variance: Decimal
    allocation_consistency_ok: bool
    is_reconciled: bool
    breakdown: dict[str, Decimal]


class LedgerReconciliationReportResponse(BaseModel):
    checked_at: datetime
    currency_code: str
    total_customers_checked: int
    all_reconciled: bool
    mismatched_customers: list[CustomerReconciliationItem]
    customers: list[CustomerReconciliationItem]
