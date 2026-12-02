"""Pydantic Schemas for Module 9 Part L9.10 — Credit Notes, Debit Notes & Refunds."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class NoteLineInput(BaseModel):
    original_invoice_item_id: uuid.UUID | None = None
    description: str = Field(..., min_length=2, max_length=300)
    quantity: Decimal = Field(default=Decimal("1.000"), gt=Decimal("0"))
    unit_rate: Decimal = Field(..., ge=Decimal("0.00"))
    tax_configuration_id: uuid.UUID | None = None
    hsn_sac_id: uuid.UUID | None = None


class CreditDebitNoteCreateRequest(BaseModel):
    original_invoice_id: uuid.UUID
    note_date: date | None = None
    reason_id: uuid.UUID | None = None
    reason_text: str = Field(..., min_length=3, max_length=1000)
    submit_for_approval: bool = False
    lines: list[NoteLineInput] = Field(..., min_length=1)


class NoteDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)


class NoteLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    original_invoice_item_id: uuid.UUID | None = None
    description: str
    quantity: Decimal
    unit_rate: Decimal
    taxable_value: Decimal
    tax_amount: Decimal
    line_total: Decimal


class CreditNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    credit_note_number: str | None = None
    credit_note_date: date
    original_invoice_id: uuid.UUID
    customer_id: uuid.UUID
    reason_id: uuid.UUID | None = None
    reason_text: str
    currency_code: str
    taxable_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    tax_breakup_json: dict[str, Any]
    status: str
    approval_request_id: uuid.UUID | None = None
    is_locked: bool
    issued_at: datetime | None = None
    pdf_file_key: str | None = None
    items: list[NoteLineResponse] = Field(default_factory=list)


class DebitNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    debit_note_number: str | None = None
    debit_note_date: date
    original_invoice_id: uuid.UUID
    customer_id: uuid.UUID
    reason_id: uuid.UUID | None = None
    reason_text: str
    currency_code: str
    taxable_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    tax_breakup_json: dict[str, Any]
    status: str
    approval_request_id: uuid.UUID | None = None
    is_locked: bool
    issued_at: datetime | None = None
    pdf_file_key: str | None = None
    items: list[NoteLineResponse] = Field(default_factory=list)


class RefundCreateRequest(BaseModel):
    original_payment_id: uuid.UUID
    refund_date: date | None = None
    refund_amount: Decimal = Field(..., gt=Decimal("0.00"))
    refund_method_code: str = Field(..., min_length=2, max_length=40)
    reason_id: uuid.UUID | None = None
    reason_text: str = Field(..., min_length=3, max_length=1000)
    convert_to_customer_credit: bool = False
    supporting_attachment_key: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=120)


class RefundDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)
    auto_process: bool = False


class RefundProcessRequest(BaseModel):
    supporting_attachment_key: str | None = Field(default=None, max_length=500)
    remarks: str | None = Field(default=None, max_length=500)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    original_payment_id: uuid.UUID
    refund_date: date
    refund_amount: Decimal
    refund_method_code: str
    reason_id: uuid.UUID | None = None
    reason_text: str
    convert_to_customer_credit: bool
    supporting_attachment_key: str | None = None
    status: str
    approval_request_id: uuid.UUID | None = None
    processed_at: datetime | None = None
    idempotency_key: str | None = None
    created_at: datetime
    updated_at: datetime
