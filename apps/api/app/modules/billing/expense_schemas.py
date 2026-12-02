"""Pydantic Schemas for Module 9 Part L9.11 — Operational Expenses & Vendors (Basic Tracking Only)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ExpenseCategoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    requires_attachment: bool
    sort_order: int
    is_active: bool


class ExpenseCategoryUpsertRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    requires_attachment: bool = True
    sort_order: int = Field(default=1, ge=0)
    is_active: bool = True


class ExpenseApprovalPolicyItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    expense_category_id: uuid.UUID | None = None
    auto_approve_up_to_amount: Decimal
    approval_required_above_amount: Decimal
    approver_role_code: str
    is_active: bool


class ExpenseApprovalPolicyUpsertRequest(BaseModel):
    expense_category_id: uuid.UUID | None = None
    auto_approve_up_to_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    approval_required_above_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    approver_role_code: str = Field(..., min_length=2, max_length=50)
    is_active: bool = True


class VendorCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    gstin: str | None = Field(default=None, max_length=20)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)


class VendorUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    gstin: str | None = Field(default=None, max_length=20)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class VendorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    gstin: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    address: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ExpenseCreateRequest(BaseModel):
    expense_date: date | None = None
    vendor_id: uuid.UUID | None = None
    expense_category_id: uuid.UUID
    instrument_id: uuid.UUID | None = None
    description: str = Field(..., min_length=3, max_length=2000)
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    tax_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_details_json: dict[str, Any] | None = None
    vendor_gstin: str | None = Field(default=None, max_length=20)
    payment_method_code: str = Field(..., min_length=2, max_length=40)
    bill_attachment_key: str | None = Field(default=None, max_length=500)
    remarks: str | None = Field(default=None, max_length=1000)
    submit: bool = True


class ExpenseDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    expense_number: str
    expense_date: date
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    expense_category_id: uuid.UUID
    category_code: str | None = None
    category_name: str | None = None
    instrument_id: uuid.UUID | None = None
    instrument_code: str | None = None
    description: str
    amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    tax_details_json: dict[str, Any] | None = None
    vendor_gstin: str | None = None
    payment_method_code: str
    bill_attachment_key: str | None = None
    entered_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None = None
    approval_request_id: uuid.UUID | None = None
    status: str
    remarks: str | None = None
    created_at: datetime
    updated_at: datetime


class ExpenseCategoryAggregate(BaseModel):
    category_code: str
    category_name: str
    count: int
    total_amount: Decimal
    total_tax_amount: Decimal


class ExpenseSummaryResponse(BaseModel):
    currency_code: str
    date_from: date | None = None
    date_to: date | None = None
    approved_count: int
    pending_count: int
    total_approved_base_amount: Decimal
    total_approved_tax_amount: Decimal
    total_approved_amount: Decimal
    by_category: list[ExpenseCategoryAggregate]
    scope_boundary_note: str
