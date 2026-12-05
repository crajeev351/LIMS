"""Pydantic v2 Schemas for Module 9 Part L9.7 — GST Tax Invoices & Derived Payment Status."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class InvoiceLineInput(BaseModel):
    lab_test_id: uuid.UUID | None = None
    master_test_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    test_reference_code: str | None = Field(default=None, max_length=80)
    section_id: uuid.UUID | None = None
    quantity: Decimal = Field(default=Decimal("1.000"), gt=Decimal("0"))
    unit_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    discount_percent: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("100.00")
    )
    material_category_code: str | None = None
    contract_code: str | None = None
    charge_rule_codes: list[str] = Field(default_factory=list)
    tax_configuration_id: uuid.UUID | None = None
    source_type: str | None = Field(
        default=None,
        pattern="^(INWARD_REQUESTED_TEST|TEST_REQUEST_ITEM|TEST_RECORD|CUSTOM_SERVICE)$",
    )
    source_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_source_or_custom(self) -> InvoiceLineInput:
        if self.lab_test_id is None and self.master_test_id is None:
            if not self.description or self.unit_rate is None:
                raise ValueError(
                    "Custom invoice line requires description and unit_rate when lab_test_id/master_test_id is omitted."
                )
        return self


class InvoiceCreateDraftRequest(BaseModel):
    customer_id: uuid.UUID
    inward_entry_id: uuid.UUID | None = None
    test_request_id: uuid.UUID | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    due_days: int | None = Field(default=None, ge=0, le=365)
    customer_reference: str | None = Field(default=None, max_length=120)
    purchase_order_number: str | None = Field(default=None, max_length=120)
    place_of_supply_state_code: str | None = Field(default=None, max_length=10)
    override_supply_category: str | None = Field(default=None, max_length=40)
    tax_configuration_id: uuid.UUID | None = None
    gst_applicable: bool = True
    is_reverse_charge: bool = False
    rounding_rule_code: str | None = Field(default=None, max_length=50)
    idempotency_key: str | None = Field(default=None, max_length=120)
    source_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="Optional billable InwardRequestedTest IDs assembled via BillingTriggerPolicy",
    )
    lines: list[InvoiceLineInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_lines_or_sources(self) -> InvoiceCreateDraftRequest:
        if (
            not self.lines
            and not self.source_ids
            and not self.inward_entry_id
            and not self.test_request_id
        ):
            raise ValueError(
                "Provide at least one invoice line, source_ids, inward_entry_id, or test_request_id."
            )
        return self


class InvoiceDraftUpdateRequest(BaseModel):
    due_date: date | None = None
    customer_reference: str | None = Field(default=None, max_length=120)
    purchase_order_number: str | None = Field(default=None, max_length=120)
    place_of_supply_state_code: str | None = Field(default=None, max_length=10)


class InvoiceIssueRequest(BaseModel):
    invoice_date: date | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    section_id: uuid.UUID | None = None
    generate_e_invoice: bool = False


class InvoiceCancelRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class InvoiceSendRequest(BaseModel):
    recipient_email: str = Field(..., min_length=5, max_length=255)
    message: str | None = Field(default=None, max_length=1000)


class InvoiceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_index: int
    description: str
    hsn_sac_code: str | None = None
    test_reference_code: str | None = None
    section_id: uuid.UUID | None = None
    quantity: Decimal
    unit_rate: Decimal
    discount_amount: Decimal
    taxable_value: Decimal
    gst_rate_percent: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    line_total: Decimal
    tax_snapshot_json: dict[str, Any] = Field(default_factory=dict)
    pricing_snapshot_id: uuid.UUID | None = None

    @computed_field
    @property
    def discount_percent(self) -> Decimal:
        gross = self.unit_rate * self.quantity
        if gross <= Decimal("0.00") or self.discount_amount <= Decimal("0.00"):
            return Decimal("0.00")
        return ((self.discount_amount * Decimal("100")) / gross).quantize(Decimal("0.01"))


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    invoice_number: str | None = None
    draft_reference: str
    financial_year_label: str | None = None
    invoice_date: date
    due_date: date
    customer_id: uuid.UUID
    quotation_id: uuid.UUID | None = None
    proforma_invoice_id: uuid.UUID | None = None
    inward_entry_id: uuid.UUID | None = None
    customer_reference: str | None = None
    purchase_order_number: str | None = None
    lab_snapshot_json: dict[str, Any] = Field(default_factory=dict)
    customer_snapshot_json: dict[str, Any] = Field(default_factory=dict)
    place_of_supply_state_code: str | None = None
    supply_category: str | None = None
    is_reverse_charge: bool
    currency_code: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    round_off_amount: Decimal
    total_amount: Decimal
    tax_breakup_json: dict[str, Any] = Field(default_factory=dict)
    status: str
    is_locked: bool
    issued_by_user_id: uuid.UUID | None = None
    issued_at: datetime | None = None
    idempotency_key: str | None = None
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    e_invoice_irn: str | None = None
    e_invoice_ack_no: str | None = None
    cancellation_reason: str | None = None
    cancelled_at: datetime | None = None
    # Derived status fields (never stored mutably on invoice row)
    paid_amount: Decimal = Decimal("0.00")
    credited_amount: Decimal = Decimal("0.00")
    debited_amount: Decimal = Decimal("0.00")
    outstanding_amount: Decimal = Decimal("0.00")
    derived_payment_status: str = "DRAFT"
    items: list[InvoiceItemResponse] = Field(default_factory=list)
    created_at: datetime
