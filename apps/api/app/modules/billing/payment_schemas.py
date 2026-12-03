"""Pydantic v2 Schemas for Module 9 Part L9.8 — Payments, Verification, Allocations, Receipts & Gateway."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PaymentVerificationPolicyUpsertRequest(BaseModel):
    payment_method_code: str = Field(..., min_length=2, max_length=40)
    auto_verify_up_to_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    require_second_person_verification: bool = True
    require_gateway_webhook: bool = False
    allowed_verifier_roles_json: list[str] = Field(default_factory=list)
    is_active: bool = True


class PaymentVerificationPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    payment_method_code: str
    auto_verify_up_to_amount: Decimal
    require_second_person_verification: bool
    require_gateway_webhook: bool
    allowed_verifier_roles_json: list[str]
    is_active: bool


class PaymentAllocationInput(BaseModel):
    invoice_id: uuid.UUID
    allocated_amount: Decimal = Field(..., gt=Decimal("0.00"))


class PaymentCreateRequest(BaseModel):
    customer_id: uuid.UUID
    primary_invoice_id: uuid.UUID | None = None
    payment_date: date | None = None
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    payment_method_code: str = Field(..., min_length=2, max_length=40)
    payment_reference: str | None = Field(default=None, max_length=150)
    bank_details_json: dict[str, Any] | None = None
    cheque_number: str | None = Field(default=None, max_length=60)
    cheque_date: date | None = None
    attachment_file_key: str | None = Field(default=None, max_length=500)
    is_advance: bool = False
    auto_allocate_fifo: bool = False
    remarks: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    allocations: list[PaymentAllocationInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_allocations_sum(self) -> PaymentCreateRequest:
        total_alloc = sum((a.allocated_amount for a in self.allocations), Decimal("0.00"))
        if total_alloc > self.amount:
            raise ValueError("Sum of initial allocations cannot exceed payment amount.")
        return self


class PaymentVerifyDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(VERIFIED|FAILED)$")
    reason: str | None = Field(default=None, max_length=500)
    auto_allocate_fifo: bool = False
    allocations: list[PaymentAllocationInput] = Field(default_factory=list)


class PaymentAllocateRequest(BaseModel):
    auto_allocate_fifo: bool = False
    allocations: list[PaymentAllocationInput] = Field(default_factory=list)


class PaymentBounceRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class PaymentAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    invoice_id: uuid.UUID
    allocated_amount: Decimal
    allocated_by_user_id: uuid.UUID | None = None
    allocated_at: datetime
    is_reversed: bool


class PaymentReceiptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    receipt_number: str
    receipt_date: date
    is_advance_receipt: bool
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    is_locked: bool


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    customer_code: str | None = None
    customer_name: str | None = None
    primary_invoice_id: uuid.UUID | None = None
    primary_invoice_number: str | None = None
    primary_invoice_total: Decimal | None = None
    primary_invoice_outstanding: Decimal | None = None
    customer_net_outstanding: Decimal | None = None
    payment_date: date
    amount: Decimal
    currency_code: str
    payment_method_code: str
    payment_reference: str | None = None
    bank_details_json: dict[str, Any] | None = None
    cheque_number: str | None = None
    cheque_date: date | None = None
    received_by_user_id: uuid.UUID | None = None
    verified_by_user_id: uuid.UUID | None = None
    verified_at: datetime | None = None
    is_advance: bool
    status: str
    remarks: str | None = None
    idempotency_key: str | None = None
    allocated_amount: Decimal = Decimal("0.00")
    unallocated_amount: Decimal = Decimal("0.00")
    allocations: list[PaymentAllocationResponse] = Field(default_factory=list)
    receipt: PaymentReceiptResponse | None = None
    created_at: datetime


class GatewayConfigUpsertRequest(BaseModel):
    provider_code: str = Field(..., min_length=2, max_length=50)
    api_key: str = Field(..., min_length=4, max_length=255)
    webhook_secret: str = Field(..., min_length=8, max_length=255)
    is_active: bool = True


class GatewayWebhookPayload(BaseModel):
    provider_event_id: str = Field(..., min_length=3, max_length=150)
    customer_id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    payment_method_code: str = Field(..., min_length=2, max_length=40)
    payment_reference: str = Field(..., min_length=3, max_length=150)
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    event_status: str = Field(default="CAPTURED", max_length=40)
