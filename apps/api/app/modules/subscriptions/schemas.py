"""Pydantic v2 Request and Response Schemas for Subscriptions and Payments Management."""

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.common.enums import PaymentMethod, PaymentStatus, TransactionType

TWO_PLACES = Decimal("0.01")


# ------------------------------------------------------------------------------
# Subscription Query & List Schemas
# ------------------------------------------------------------------------------
class SubscriptionListItem(BaseModel):
    """Summarized subscription record for Super Admin table views."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str
    laboratory_official_email: str
    plan_id: uuid.UUID
    plan_name: str
    plan_code: str
    duration_option_id: uuid.UUID
    duration_name: str
    status: str
    start_date: datetime | None
    end_date: datetime | None
    activation_deadline: datetime
    is_trial: bool
    total_billed: Decimal
    net_paid: Decimal
    balance_due: Decimal
    derived_payment_status: str
    currency: str = "INR"
    created_at: datetime


class SubscriptionListResponse(BaseModel):
    """Paginated subscription listing response."""

    items: list[SubscriptionListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ------------------------------------------------------------------------------
# Subscription Detail & History Schemas
# ------------------------------------------------------------------------------
class SubscriptionEventItem(BaseModel):
    """Chronological subscription lifecycle event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    previous_status: str | None
    new_status: str
    effective_date: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")
    created_at: datetime


class SubscriptionTransactionItem(BaseModel):
    """Itemized transaction ledger record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transaction_type: str
    amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: str
    payment_status: str
    payment_method: str | None
    payment_reference: str | None
    payment_date: datetime | None
    recorded_by_admin_id: uuid.UUID
    notes: str | None
    created_at: datetime


class SubscriptionDetailResponse(BaseModel):
    """Comprehensive subscription view with full ledger and event history."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str
    laboratory_legal_name: str
    laboratory_official_email: str
    laboratory_contact_number: str
    tenant_id: uuid.UUID
    tenant_slug: str
    plan_id: uuid.UUID
    plan_name: str
    plan_code: str
    duration_option_id: uuid.UUID
    duration_name: str
    duration_months: int | None
    custom_duration_days: int | None
    status: str
    start_date: datetime | None
    end_date: datetime | None
    activation_deadline: datetime
    is_trial: bool
    auto_renew: bool
    internal_notes: str | None
    created_at: datetime
    updated_at: datetime | None

    # Financial Summary
    total_billed: Decimal
    total_paid: Decimal
    total_refunded: Decimal
    net_paid: Decimal
    balance_due: Decimal
    derived_payment_status: str
    currency: str = "INR"

    # Embedded Historical Records
    transactions: list[SubscriptionTransactionItem]
    events: list[SubscriptionEventItem]


# ------------------------------------------------------------------------------
# Payment Recording & Verification Schemas
# ------------------------------------------------------------------------------
class PaymentRecordRequest(BaseModel):
    """Payload to record full, partial, refund, or adjustment payment transactions."""

    model_config = ConfigDict(extra="forbid")

    transaction_type: str = Field(
        default=TransactionType.PARTIAL_PAYMENT.value,
        description="Transaction category (INITIAL_PAYMENT, RENEWAL, PARTIAL_PAYMENT, REFUND, ADJUSTMENT)",
    )
    amount: Decimal = Field(..., gt=Decimal("0.00"), description="Base transaction amount")
    tax_amount: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), description="Applicable GST/tax amount"
    )
    discount_amount: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), description="Discount amount"
    )
    total_amount: Decimal | None = Field(
        default=None, description="Settled total (defaults to amount + tax - discount)"
    )
    currency: str = Field(default="INR", max_length=3)
    payment_method: str | None = Field(
        default=None,
        description="BANK_TRANSFER, UPI, CREDIT_CARD, CHEQUE, CASH, GATEWAY",
    )
    payment_reference: str | None = Field(
        default=None,
        max_length=100,
        description="External reference code (UTR, cheque number, gateway payment ID)",
    )
    payment_date: datetime | None = Field(
        default=None,
        description="Payment realization date (defaults to UTC now)",
    )
    payment_status: str = Field(
        default=PaymentStatus.PAID.value,
        description="Settlement status (PENDING, PAID, PARTIALLY_PAID, REFUNDED)",
    )
    notes: str | None = Field(default=None, max_length=500)
    send_receipt_email: bool = Field(
        default=True,
        description="Whether to dispatch confirmation email to lab administrator",
    )
    confirmation_password: str | None = Field(
        default=None,
        description="Administrator password for confirmation (required for ADJUSTMENT and REFUND)",
    )
    confirmation_mfa_code: str | None = Field(
        default=None,
        min_length=6,
        max_length=8,
        description="6-digit TOTP MFA code for confirmation (required for ADJUSTMENT and REFUND)",
    )

    @field_validator("transaction_type")
    @classmethod
    def validate_type(cls, val: str) -> str:
        valid_types = {t.value for t in TransactionType}
        if val not in valid_types:
            raise ValueError(f"Invalid transaction_type. Must be one of: {valid_types}")
        return val

    @field_validator("payment_status")
    @classmethod
    def validate_status(cls, val: str) -> str:
        valid_statuses = {s.value for s in PaymentStatus}
        if val not in valid_statuses:
            raise ValueError(f"Invalid payment_status. Must be one of: {valid_statuses}")
        return val

    @field_validator("payment_method")
    @classmethod
    def validate_method(cls, val: str | None) -> str | None:
        if val is None:
            return None
        valid_methods = {m.value for m in PaymentMethod}
        if val not in valid_methods:
            raise ValueError(f"Invalid payment_method. Must be one of: {valid_methods}")
        return val

    @model_validator(mode="after")
    def compute_total(self) -> "PaymentRecordRequest":
        """Computes total_amount automatically if not explicitly provided."""
        if self.total_amount is None:
            computed = (self.amount + self.tax_amount - self.discount_amount).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            self.total_amount = max(Decimal("0.00"), computed)
        return self


class PaymentRecordResponse(BaseModel):
    """Response returned upon successfully recording a transaction."""

    model_config = ConfigDict(from_attributes=True)

    transaction_id: uuid.UUID
    subscription_id: uuid.UUID
    laboratory_id: uuid.UUID
    transaction_type: str
    amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: str
    payment_status: str
    payment_method: str | None
    payment_reference: str | None
    payment_date: datetime | None
    receipt_object_key: str | None = None
    derived_payment_status: str
    balance_due: Decimal
    created_at: datetime


class PaymentVerifyRequest(BaseModel):
    """Payload to transition a PENDING payment transaction to PAID (verification step)."""

    model_config = ConfigDict(extra="forbid")

    payment_reference: str | None = Field(default=None, max_length=100)
    payment_date: datetime | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=500)
    send_receipt_email: bool = Field(default=True)


class PaymentVerifyResponse(BaseModel):
    """Response returned upon payment verification."""

    transaction_id: uuid.UUID
    subscription_id: uuid.UUID
    payment_status: str
    payment_reference: str | None
    payment_date: datetime
    derived_payment_status: str
    balance_due: Decimal


# ------------------------------------------------------------------------------
# Payments Ledger Query Schemas
# ------------------------------------------------------------------------------
class PaymentListItem(BaseModel):
    """Summarized payment transaction for administrative ledger views."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subscription_id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str
    transaction_type: str
    amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: str
    payment_status: str
    payment_method: str | None
    payment_reference: str | None
    payment_date: datetime | None
    recorded_by_admin_id: uuid.UUID
    has_receipt: bool = False
    notes: str | None
    created_at: datetime


class PaymentListResponse(BaseModel):
    """Paginated transaction ledger response."""

    items: list[PaymentListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ------------------------------------------------------------------------------
# Subscription Renewal Schemas
# ------------------------------------------------------------------------------
class CreditTermsOverride(BaseModel):
    """Audited override allowing subscription renewal on approved credit terms."""

    model_config = ConfigDict(extra="forbid")

    allow_credit_override: bool = Field(
        default=False,
        description="Explicit flag authorizing renewal prior to payment realization",
    )
    credit_validity_days: int = Field(
        default=15,
        ge=1,
        le=90,
        description="Approved credit terms validity period in days",
    )
    justification: str = Field(
        ...,
        min_length=10,
        max_length=500,
        description="Mandatory justification recorded in audit logs",
    )
    approved_by: str = Field(
        ...,
        min_length=3,
        max_length=100,
        description="Executive officer or administrative entity authorizing credit",
    )


class SubscriptionRenewRequest(BaseModel):
    """Request payload to renew a laboratory subscription."""

    model_config = ConfigDict(extra="forbid")

    duration_option_id: uuid.UUID | None = Field(
        default=None,
        description="Duration option for renewal (defaults to existing option if omitted)",
    )
    custom_duration_days: int | None = Field(
        default=None,
        ge=1,
        description="Custom duration in days if custom duration is selected",
    )
    plan_id: uuid.UUID | None = Field(
        default=None,
        description="New plan tier ID (allows tier upgrades upon renewal; defaults to current plan)",
    )
    effective_date: datetime | None = Field(
        default=None,
        description="Effective date of renewal (defaults to UTC now)",
    )
    payment: PaymentRecordRequest | None = Field(
        default=None,
        description="Payment record associated with renewal",
    )
    credit_override: CreditTermsOverride | None = Field(
        default=None,
        description="Audited credit override if payment has not yet cleared",
    )
    internal_notes: str | None = Field(default=None, max_length=1000)
    send_renewal_email: bool = Field(default=True)


class SubscriptionRenewResponse(BaseModel):
    """Response returned upon successful subscription renewal."""

    model_config = ConfigDict(from_attributes=True)

    subscription_id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str
    status: str
    start_date: datetime
    end_date: datetime
    was_reactivated: bool
    plan_name: str
    duration_name: str
    transaction: PaymentRecordResponse | None = None
    derived_payment_status: str
    balance_due: Decimal
