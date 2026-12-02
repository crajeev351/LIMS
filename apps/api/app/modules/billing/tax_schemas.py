"""Pydantic v2 Schemas for Module 9 Part L9.2 — Tax/GST Engine, HSN/SAC, GSTIN & Rounding."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaxComponentInput(BaseModel):
    component_code: str = Field(..., min_length=1, max_length=30)
    component_name: str = Field(..., min_length=1, max_length=100)
    display_order: int = Field(default=0, ge=0)
    is_active: bool = True


class TaxComponentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    tax_configuration_id: uuid.UUID
    component_code: str
    component_name: str
    display_order: int
    is_active: bool


class ComponentRateAllocation(BaseModel):
    component_code: str = Field(..., min_length=1, max_length=30)
    rate_percent: Decimal = Field(..., ge=Decimal("0.00"), le=Decimal("100.00"))


class TaxRuleInput(BaseModel):
    supply_category: str = Field(..., min_length=2, max_length=40)
    place_of_supply_mode: str = Field(default="ANY", min_length=1, max_length=50)
    component_rates: list[ComponentRateAllocation] = Field(default_factory=list)
    is_reverse_charge: bool = False
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool = False

    @model_validator(mode="after")
    def validate_dates(self) -> TaxRuleInput:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        return self


class TaxRuleUpdateRequest(BaseModel):
    supply_category: str | None = Field(default=None, min_length=2, max_length=40)
    place_of_supply_mode: str | None = Field(default=None, min_length=1, max_length=50)
    component_rates: list[ComponentRateAllocation] | None = None
    is_reverse_charge: bool | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool | None = None
    change_reason: str | None = None


class TaxRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    tax_configuration_id: uuid.UUID
    supply_category: str
    place_of_supply_mode: str
    component_rates_json: list[dict[str, Any]]
    is_reverse_charge: bool
    effective_from: date
    effective_to: date | None
    is_active: bool
    version: int
    created_at: datetime
    updated_at: datetime


class TaxConfigurationCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=60)
    name: str = Field(..., min_length=2, max_length=150)
    tax_regime: str = Field(default="GST", min_length=2, max_length=30)
    effective_from: date | None = None
    effective_to: date | None = None
    components: list[TaxComponentInput] = Field(default_factory=list)
    rules: list[TaxRuleInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_dates(self) -> TaxConfigurationCreateRequest:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        return self


class TaxConfigurationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    effective_from: date | None = None
    effective_to: date | None = None
    change_reason: str | None = None


class TaxConfigurationValidateActivateRequest(BaseModel):
    validated_by_professional_name: str = Field(..., min_length=2, max_length=150)
    activate_rules: bool = True
    change_reason: str | None = None


class TaxConfigurationCloneVersionRequest(BaseModel):
    effective_from: date
    close_previous_effective_to: bool = True
    name: str | None = Field(default=None, min_length=2, max_length=150)
    rules: list[TaxRuleInput] | None = None
    change_reason: str | None = None


class TaxConfigurationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name: str
    tax_regime: str
    is_active: bool
    effective_from: date
    effective_to: date | None
    version: int
    validated_by_professional_name: str | None
    validated_at: datetime | None
    components: list[TaxComponentResponse] = Field(default_factory=list)
    rules: list[TaxRuleResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class HsnSacCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    code_type: str = Field(..., pattern="^(SAC|HSN)$")
    description: str = Field(..., min_length=2, max_length=300)
    default_tax_configuration_id: uuid.UUID | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool = False


class HsnSacUpdateRequest(BaseModel):
    description: str | None = Field(default=None, min_length=2, max_length=300)
    default_tax_configuration_id: uuid.UUID | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool | None = None
    change_reason: str | None = None


class HsnSacResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    code: str
    code_type: str
    description: str
    default_tax_configuration_id: uuid.UUID | None
    effective_from: date
    effective_to: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class GstinValidationRuleUpsertRequest(BaseModel):
    country_code: str = Field(..., min_length=2, max_length=10)
    regex_pattern: str = Field(..., min_length=2, max_length=255)
    checksum_algorithm: str = Field(..., min_length=2, max_length=50)
    state_code_map_json: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True


class GstinValidationRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    country_code: str
    regex_pattern: str
    checksum_algorithm: str
    state_code_map_json: dict[str, str]
    is_active: bool


class GstinValidateRequest(BaseModel):
    gstin: str = Field(..., min_length=5, max_length=30)
    country_code: str | None = None


class GstinValidateResponse(BaseModel):
    is_valid: bool
    normalized_gstin: str
    state_code: str | None = None
    state_name: str | None = None
    pan_extracted: str | None = None
    checksum_algorithm: str
    errors: list[str] = Field(default_factory=list)


class RoundingRuleUpsertRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    rounding_scope: str = Field(default="INVOICE_LEVEL", pattern="^(LINE_LEVEL|INVOICE_LEVEL)$")
    rounding_mode: str = Field(
        default="HALF_UP",
        pattern="^(HALF_UP|HALF_EVEN|UP|DOWN)$",
    )
    decimal_places: int = Field(default=2, ge=0, le=4)
    emit_round_off_line: bool = True
    is_default: bool = False
    is_active: bool = True


class RoundingRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    code: str
    rounding_scope: str
    rounding_mode: str
    decimal_places: int
    emit_round_off_line: bool
    is_default: bool
    is_active: bool


class TaxCalculationLineInput(BaseModel):
    line_reference: str | None = None
    taxable_value: Decimal = Field(..., ge=Decimal("0.00"))
    tax_configuration_id: uuid.UUID | None = None
    hsn_sac_id: uuid.UUID | None = None
    override_supply_category: str | None = None


class TaxCalculationRequest(BaseModel):
    customer_id: uuid.UUID | None = None
    as_of_date: date | None = None
    lab_state_code: str | None = None
    place_of_supply_state_code: str | None = None
    override_supply_category: str | None = None
    is_reverse_charge: bool = False
    rounding_rule_code: str | None = None
    lines: list[TaxCalculationLineInput] = Field(..., min_length=1)


class TaxCalculationComponentBreakup(BaseModel):
    component_code: str
    rate_percent: Decimal
    tax_amount: Decimal


class TaxCalculationLineResult(BaseModel):
    line_index: int
    line_reference: str | None
    taxable_value: Decimal
    tax_configuration_id: uuid.UUID
    tax_rule_id: uuid.UUID
    hsn_sac_code: str | None
    supply_category: str
    is_reverse_charge: bool
    total_tax_rate_percent: Decimal
    components: list[TaxCalculationComponentBreakup]
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    tax_amount: Decimal
    line_total: Decimal


class TaxCalculationResponse(BaseModel):
    as_of_date: date
    lab_state_code: str | None
    place_of_supply_state_code: str | None
    supply_category: str
    is_reverse_charge: bool
    rounding_rule_code: str
    rounding_scope: str
    rounding_mode: str
    taxable_subtotal: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    other_tax_amount: Decimal
    total_tax_amount: Decimal
    round_off_amount: Decimal
    grand_total: Decimal
    component_totals: dict[str, Decimal]
    lines: list[TaxCalculationLineResult]


class TaxAuditLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    action: str
    changed_by_user_id: uuid.UUID | None
    before_state: dict[str, Any] | None
    after_state: dict[str, Any] | None
    change_reason: str | None
    created_at: datetime


class EInvoiceIrnRequest(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    invoice_date: date
    supplier_state_code: str | None = None
    recipient_gstin: str | None = None
    total_taxable_value: Decimal
    total_invoice_value: Decimal


class EInvoiceIrnResponse(BaseModel):
    status: str
    irn: str
    ack_number: str
    ack_timestamp: datetime
    signed_qr_payload: str
