"""Pydantic v2 Schemas for Module 9 Part L9.3 — Extended Pricing, Extra Charges, Snapshots & Billable Triggers."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExtendedPricingRuleCreateRequest(BaseModel):
    laboratory_enabled_test_id: uuid.UUID
    pricing_dimension: str = Field(
        default="CUSTOMER_RATE",
        pattern="^(CUSTOMER_RATE|CONTRACT_RATE|SECTION_RATE|MATERIAL_RATE|BULK_DISCOUNT|CATEGORY_DISCOUNT)$",
    )
    customer_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    material_category_code: str | None = Field(default=None, max_length=60)
    contract_code: str | None = Field(default=None, max_length=80)
    min_quantity: int = Field(default=1, ge=1)
    rate: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    discount_percent: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    priority_order: int = Field(default=100, ge=1)
    effective_from: date
    effective_to: date | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_dates(self) -> ExtendedPricingRuleCreateRequest:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        return self


class ExtendedPricingRuleUpdateRequest(BaseModel):
    rate: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    discount_percent: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    min_quantity: int | None = Field(default=None, ge=1)
    priority_order: int | None = Field(default=None, ge=1)
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool | None = None
    change_reason: str | None = None


class ExtendedPricingRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_enabled_test_id: uuid.UUID
    pricing_dimension: str
    customer_id: uuid.UUID | None
    section_id: uuid.UUID | None
    material_category_code: str | None
    contract_code: str | None
    min_quantity: int
    rate: Decimal
    discount_percent: Decimal | None
    priority_order: int
    effective_from: date
    effective_to: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class PricingChargeRuleCreateRequest(BaseModel):
    charge_type: str = Field(
        ...,
        pattern="^(SAMPLE_COLLECTION|TRANSPORTATION|URGENT_TESTING|RETESTING|ADDITIONAL_SERVICE|CUSTOM)$",
    )
    code: str = Field(..., min_length=2, max_length=50)
    display_name: str = Field(..., min_length=2, max_length=150)
    calculation_mode: str = Field(default="FLAT_AMOUNT", pattern="^(FLAT_AMOUNT|PERCENT_OF_BASE)$")
    amount_or_percent: Decimal = Field(..., ge=Decimal("0.00"))
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    tax_configuration_id: uuid.UUID | None = None
    is_active: bool = True


class PricingChargeRuleUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=150)
    calculation_mode: str | None = Field(default=None, pattern="^(FLAT_AMOUNT|PERCENT_OF_BASE)$")
    amount_or_percent: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    tax_configuration_id: uuid.UUID | None = None
    is_active: bool | None = None
    change_reason: str | None = None


class PricingChargeRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    charge_type: str
    code: str
    display_name: str
    calculation_mode: str
    amount_or_percent: Decimal
    hsn_sac_code: str | None
    tax_configuration_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BillingTriggerPolicyUpdateRequest(BaseModel):
    trigger_mode: str = Field(
        ...,
        pattern="^(ON_INWARD_ACCEPTED|ON_TEST_CONFIRMED|ON_TEST_COMPLETED|ON_REPORT_RELEASED|MANUAL_SELECTION)$",
    )
    exclude_internal_retests: bool = True
    change_reason: str | None = None


class BillingTriggerPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    trigger_mode: str
    exclude_internal_retests: bool
    is_active: bool
    updated_at: datetime


class PricingQuoteLineInput(BaseModel):
    master_test_id: uuid.UUID | None = None
    lab_test_id: uuid.UUID | None = None
    quantity: Decimal = Field(default=Decimal("1.000"), gt=Decimal("0"))
    section_id: uuid.UUID | None = None
    material_category_code: str | None = None
    contract_code: str | None = None
    charge_rule_codes: list[str] = Field(default_factory=list)
    override_tax_configuration_id: uuid.UUID | None = None
    override_supply_category: str | None = None


class PricingPreviewRequest(BaseModel):
    customer_id: uuid.UUID | None = None
    as_of_date: date | None = None
    contract_code: str | None = None
    place_of_supply_state_code: str | None = None
    override_supply_category: str | None = None
    gst_applicable: bool = True
    is_reverse_charge: bool = False
    rounding_rule_code: str | None = None
    allow_legacy_rate_fallback: bool = False
    lines: list[PricingQuoteLineInput] = Field(..., min_length=1)


class SurchargeAppliedItem(BaseModel):
    code: str
    charge_type: str
    display_name: str
    calculation_mode: str
    amount: Decimal


class PricingLineResult(BaseModel):
    line_index: int
    master_test_id: uuid.UUID
    lab_test_id: uuid.UUID
    pricing_rule_id: uuid.UUID | None
    pricing_source: str
    currency_code: str
    base_unit_rate: Decimal
    applied_unit_rate: Decimal
    quantity: Decimal
    discount_percent: Decimal
    discount_amount: Decimal
    minimum_charge_applied: bool
    surcharges: list[SurchargeAppliedItem]
    additional_charges_amount: Decimal
    taxable_value: Decimal
    tax_configuration_id: uuid.UUID | None
    hsn_sac_code: str | None
    supply_category: str | None
    tax_breakdown_json: dict[str, Any]
    tax_amount: Decimal
    line_total: Decimal
    effective_date_used: date
    pricing_snapshot_id: uuid.UUID | None = None


class PricingPreviewResponse(BaseModel):
    as_of_date: date
    currency_code: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    additional_charges_amount: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal
    round_off_amount: Decimal
    grand_total: Decimal
    lines: list[PricingLineResult]


class ServicePricingSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    master_test_id: uuid.UUID | None
    lab_test_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    pricing_rule_id: uuid.UUID | None
    pricing_source: str
    currency_code: str
    base_unit_rate: Decimal
    applied_unit_rate: Decimal
    quantity: Decimal
    discount_percent: Decimal
    discount_amount: Decimal
    additional_charges_amount: Decimal
    surcharges_breakdown_json: list[dict[str, Any]]
    minimum_charge_applied: bool
    taxable_value: Decimal
    tax_configuration_id: uuid.UUID | None
    hsn_sac_code: str | None
    supply_category: str | None
    tax_breakdown_json: dict[str, Any]
    tax_amount: Decimal
    line_total: Decimal
    effective_date_used: date
    snapshot_hash_sha256: str | None
    created_at: datetime


class BillableItemResponse(BaseModel):
    source_type: str
    source_id: uuid.UUID
    inward_entry_id: uuid.UUID
    inward_number: str
    customer_id: uuid.UUID
    lab_test_id: uuid.UUID
    test_code: str
    test_name: str
    section_id: uuid.UUID | None
    material_category_code: str | None
    quantity: Decimal
    status: str
    is_retest: bool
    estimated_taxable_amount: Decimal | None = None
    currency_code: str | None = None


class BillableItemListResponse(BaseModel):
    trigger_mode: str
    exclude_internal_retests: bool
    items: list[BillableItemResponse]
    total: int
