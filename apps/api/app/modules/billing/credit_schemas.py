"""Pydantic v2 Schemas for Module 9 Part L9.4 — Customer Credit Control & Inward Policy Hook."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CreditPolicyUpdateRequest(BaseModel):
    limit_exceeded_action: str = Field(..., pattern="^(NONE|WARN|BLOCK|MOVE_TO_ON_HOLD)$")
    check_on_inward_create: bool = True
    check_on_inward_accept: bool = True
    require_reason_for_override: bool = True
    alert_accounts_manager: bool = True
    change_reason: str | None = None


class CreditPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    limit_exceeded_action: str
    check_on_inward_create: bool
    check_on_inward_accept: bool
    require_reason_for_override: bool
    alert_accounts_manager: bool
    is_active: bool
    updated_at: datetime


class CustomerCreditSettingsUpdateRequest(BaseModel):
    billing_name: str | None = Field(default=None, max_length=255)
    state_code: str | None = Field(default=None, max_length=10)
    payment_term_code: str | None = Field(default=None, max_length=50)
    credit_limit: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    credit_period_days_override: int | None = Field(default=None, ge=0, le=365)
    credit_hold_status: str | None = Field(
        default=None,
        pattern="^(ACTIVE|ON_HOLD|CREDIT_BLOCKED)$",
    )
    reason: str | None = Field(default=None, max_length=500)


class CustomerCreditSummaryResponse(BaseModel):
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    billing_name: str | None
    state_code: str | None
    currency_code: str
    payment_term_code: str | None
    effective_credit_days: int
    credit_limit: Decimal
    credit_period_days_override: int | None
    credit_hold_status: str
    outstanding_balance: Decimal
    overdue_balance: Decimal
    advance_balance: Decimal
    open_pending_inward_value: Decimal
    total_exposure: Decimal
    available_credit: Decimal | None
    is_credit_limit_exceeded: bool
    policy_action: str


class InwardCreditEvaluationResult(BaseModel):
    credit_limit_exceeded: bool = False
    action_applied: str = "NONE"
    move_to_on_hold: bool = False
    override_used: bool = False
    warning_message: str | None = None
    summary: CustomerCreditSummaryResponse


class CustomerInvoiceTabItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_number: str | None
    draft_reference: str
    invoice_date: date
    due_date: date
    currency_code: str
    total_amount: Decimal
    paid_amount: Decimal
    outstanding_amount: Decimal
    status: str
    is_locked: bool


class CustomerPaymentTabItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_date: date
    amount: Decimal
    currency_code: str
    payment_method_code: str
    payment_reference: str | None
    is_advance: bool
    status: str


class CustomerLedgerTabItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transaction_date: date
    posted_at: datetime
    entry_type: str
    source_document_number: str | None
    particulars: str
    currency_code: str
    debit_amount: Decimal
    credit_amount: Decimal
    running_balance: Decimal
