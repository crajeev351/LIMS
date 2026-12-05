"""Pydantic v2 Schemas for Module 9 Part L9.6 — Quotations, Proforma Invoices & Templates."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class FinancialDocumentLineInput(BaseModel):
    """Unified line specification for Quotes & Proformas (catalogue test OR custom line)."""

    lab_test_id: uuid.UUID | None = None
    master_test_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    quantity: Decimal = Field(default=Decimal("1.000"), gt=Decimal("0"))
    unit_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    discount_percent: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("100.00")
    )
    section_id: uuid.UUID | None = None
    material_category_code: str | None = None
    contract_code: str | None = None
    charge_rule_codes: list[str] = Field(default_factory=list)
    tax_configuration_id: uuid.UUID | None = None
    inward_requested_test_id: uuid.UUID | None = None
    test_request_item_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_source_or_custom(self) -> FinancialDocumentLineInput:
        if self.lab_test_id is None and self.master_test_id is None:
            if not self.description or self.unit_rate is None:
                raise ValueError(
                    "Custom line requires both description and unit_rate when lab_test_id/master_test_id is omitted."
                )
        return self


class QuotationCreateRequest(BaseModel):
    customer_id: uuid.UUID
    inward_entry_id: uuid.UUID | None = None
    test_request_id: uuid.UUID | None = None
    quotation_date: date | None = None
    validity_date: date | None = None
    validity_days: int | None = Field(default=None, ge=1, le=365)
    place_of_supply_state_code: str | None = Field(default=None, max_length=10)
    override_supply_category: str | None = Field(default=None, max_length=40)
    tax_configuration_id: uuid.UUID | None = None
    gst_applicable: bool = True
    terms_and_conditions: str | None = None
    site_address_snapshot: str | None = None
    lines: list[FinancialDocumentLineInput] = Field(..., min_length=1)


class QuotationItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_index: int
    description: str
    hsn_sac_code: str | None = None
    quantity: Decimal
    unit_rate: Decimal
    discount_amount: Decimal
    taxable_value: Decimal
    tax_amount: Decimal
    tax_breakup_json: dict[str, Any] = Field(default_factory=dict)
    line_total: Decimal
    pricing_snapshot_id: uuid.UUID | None = None

    @computed_field
    @property
    def discount_percent(self) -> Decimal:
        gross = self.unit_rate * self.quantity
        if gross <= Decimal("0.00") or self.discount_amount <= Decimal("0.00"):
            return Decimal("0.00")
        return ((self.discount_amount * Decimal("100")) / gross).quantize(Decimal("0.01"))


class QuotationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    quotation_number: str
    quotation_date: date
    validity_date: date
    customer_id: uuid.UUID
    inward_entry_id: uuid.UUID | None = None
    test_request_id: uuid.UUID | None = None
    billing_address_snapshot: str | None = None
    site_address_snapshot: str | None = None
    currency_code: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal
    tax_breakup_json: dict[str, Any] = Field(default_factory=dict)
    total_payable_amount: Decimal
    terms_and_conditions: str | None = None
    prepared_by_user_id: uuid.UUID | None = None
    authorized_by_user_id: uuid.UUID | None = None
    status: str
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    is_locked: bool
    converted_at: datetime | None = None
    requires_discount_approval: bool = False
    items: list[QuotationItemResponse] = Field(default_factory=list)
    created_at: datetime


class DocumentTransitionRequest(BaseModel):
    target_state: str = Field(..., max_length=40)
    reason: str | None = Field(default=None, max_length=500)


class DocumentSendRequest(BaseModel):
    recipient_email: str = Field(..., min_length=5, max_length=255)
    message: str | None = Field(default=None, max_length=1000)


class QuotationConvertRequest(BaseModel):
    target_type: str = Field(
        default="PROFORMA_INVOICE",
        pattern="^(PROFORMA_INVOICE|TAX_INVOICE)$",
    )
    validity_days: int | None = Field(default=None, ge=1, le=365)
    due_days: int | None = Field(default=None, ge=0, le=365)


class QuotationDiscountDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    remarks: str | None = Field(default=None, max_length=500)


class ProformaCreateRequest(BaseModel):
    customer_id: uuid.UUID
    quotation_id: uuid.UUID | None = None
    inward_entry_id: uuid.UUID | None = None
    proforma_date: date | None = None
    validity_date: date | None = None
    validity_days: int | None = Field(default=None, ge=1, le=365)
    place_of_supply_state_code: str | None = Field(default=None, max_length=10)
    override_supply_category: str | None = Field(default=None, max_length=40)
    tax_configuration_id: uuid.UUID | None = None
    gst_applicable: bool = True
    payment_instructions: str | None = None
    terms_and_conditions: str | None = None
    lines: list[FinancialDocumentLineInput] = Field(..., min_length=1)


class ProformaItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_index: int
    description: str
    hsn_sac_code: str | None = None
    quantity: Decimal
    unit_rate: Decimal
    discount_amount: Decimal
    taxable_value: Decimal
    tax_estimate_amount: Decimal
    line_total: Decimal
    pricing_snapshot_id: uuid.UUID | None = None

    @computed_field
    @property
    def discount_percent(self) -> Decimal:
        gross = self.unit_rate * self.quantity
        if gross <= Decimal("0.00") or self.discount_amount <= Decimal("0.00"):
            return Decimal("0.00")
        return ((self.discount_amount * Decimal("100")) / gross).quantize(Decimal("0.01"))


class ProformaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    proforma_number: str
    proforma_date: date
    validity_date: date
    customer_id: uuid.UUID
    quotation_id: uuid.UUID | None = None
    inward_entry_id: uuid.UUID | None = None
    currency_code: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_estimate_amount: Decimal
    tax_breakup_json: dict[str, Any] = Field(default_factory=dict)
    total_amount: Decimal
    payment_instructions: str | None = None
    terms_and_conditions: str | None = None
    mandatory_marking_text: str
    status: str
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    is_locked: bool
    items: list[ProformaItemResponse] = Field(default_factory=list)
    created_at: datetime


class ProformaConvertToInvoiceRequest(BaseModel):
    invoice_date: date | None = None
    due_days: int | None = Field(default=None, ge=0, le=365)
    customer_reference: str | None = Field(default=None, max_length=120)
    purchase_order_number: str | None = Field(default=None, max_length=120)


class ConversionResultResponse(BaseModel):
    source_id: uuid.UUID
    source_status: str
    target_type: str
    target_id: uuid.UUID
    target_number_or_ref: str


class BankAccountCreateRequest(BaseModel):
    account_label: str = Field(..., min_length=2, max_length=120)
    bank_name: str = Field(..., min_length=2, max_length=150)
    account_holder_name: str = Field(..., min_length=2, max_length=180)
    account_number: str = Field(..., min_length=4, max_length=40)
    ifsc_code: str | None = Field(default=None, max_length=20)
    branch_name: str | None = Field(default=None, max_length=150)
    upi_id: str | None = Field(default=None, max_length=120)
    is_default: bool = True


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_label: str
    bank_name: str
    account_holder_name: str
    account_number_masked: str
    ifsc_code: str | None = None
    branch_name: str | None = None
    upi_id: str | None = None
    is_default: bool
    is_active: bool


class DocumentLabelUpdateRequest(BaseModel):
    label_text: str = Field(..., min_length=1, max_length=500)
    is_active: bool = True
