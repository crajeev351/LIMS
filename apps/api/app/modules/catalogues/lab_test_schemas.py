"""Pydantic v2 schemas for Laboratory Test Catalogue Activation, Pricing Engine, and Customer Contract Overrides."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EnableMasterTestRequest(BaseModel):
    """Payload to enable a master test for a laboratory facility."""

    master_test_id: uuid.UUID
    section_id: uuid.UUID | None = None
    standard_price: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    minimum_price: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    sac_code: str = Field(default="998346", max_length=20)
    gst_rate_percent: Decimal = Field(
        default=Decimal("18.00"), ge=Decimal("0.00"), le=Decimal("100.00")
    )
    tax_configuration_id: uuid.UUID | None = None
    hsn_sac_id: uuid.UUID | None = None
    is_accredited: bool = True
    turnaround_days: int = Field(default=3, ge=1, le=365)
    is_enabled: bool = True

    @model_validator(mode="after")
    def validate_prices(self) -> "EnableMasterTestRequest":
        if self.standard_price < self.minimum_price:
            raise ValueError(
                f"Standard base price ({self.standard_price}) cannot be lower than "
                f"the minimum floor price ({self.minimum_price})."
            )
        return self


class UpdateEnabledTestRequest(BaseModel):
    """Payload to modify parameters of an enabled test."""

    section_id: uuid.UUID | None = None
    standard_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    minimum_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    sac_code: str | None = Field(default=None, max_length=20)
    gst_rate_percent: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    tax_configuration_id: uuid.UUID | None = None
    hsn_sac_id: uuid.UUID | None = None
    is_accredited: bool | None = None
    turnaround_days: int | None = Field(default=None, ge=1, le=365)
    is_enabled: bool | None = None

    @model_validator(mode="after")
    def validate_prices(self) -> "UpdateEnabledTestRequest":
        if (
            self.standard_price is not None
            and self.minimum_price is not None
            and self.standard_price < self.minimum_price
        ):
            raise ValueError(
                f"Standard base price ({self.standard_price}) cannot be lower than "
                f"the minimum floor price ({self.minimum_price})."
            )
        return self


class LaboratoryEnabledTestResponse(BaseModel):
    """Representation of a laboratory-activated master test."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    master_test_id: uuid.UUID
    master_test_code: str | None = None
    master_test_name: str | None = None
    discipline: str | None = None
    section_id: uuid.UUID | None = None
    standard_price: Decimal
    minimum_price: Decimal
    sac_code: str
    gst_rate_percent: Decimal
    tax_configuration_id: uuid.UUID | None = None
    hsn_sac_id: uuid.UUID | None = None
    is_accredited: bool
    turnaround_days: int
    is_enabled: bool
    formula_id: uuid.UUID | None = None
    formula_code: str | None = None
    formula_name: str | None = None
    formula_expression: str | None = None
    formula_parameters: list[dict] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AssignTestFormulaRequest(BaseModel):
    """Links or overrides the calculation formula associated with an enabled laboratory test."""

    formula_id: uuid.UUID | None = Field(
        None, description="Calculation formula ID to link (null clears override)"
    )
    sync_active_drafts: bool = Field(
        True,
        description="Synchronize unlocked/unsubmitted test records and draft datasheets to this formula",
    )

    model_config = ConfigDict(from_attributes=True)


class LaboratoryEnabledTestListResponse(BaseModel):
    """Paginated list of activated laboratory tests."""

    items: list[LaboratoryEnabledTestResponse]
    total: int


class CreatePricingRuleRequest(BaseModel):
    """Payload to configure a customer-specific or contractual pricing override."""

    customer_id: uuid.UUID | None = None
    rate: Decimal = Field(..., ge=Decimal("0.00"))
    effective_from: date
    effective_to: date | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_dates(self) -> "CreatePricingRuleRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError(
                f"Contractual effective_to date ({self.effective_to}) cannot precede "
                f"effective_from date ({self.effective_from})."
            )
        return self


class UpdatePricingRuleRequest(BaseModel):
    """Payload to modify an existing pricing rule."""

    rate: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "UpdatePricingRuleRequest":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError(
                f"Contractual effective_to date ({self.effective_to}) cannot precede "
                f"effective_from date ({self.effective_from})."
            )
        return self


class TestPricingRuleResponse(BaseModel):
    """Representation of an active contractual test pricing rule."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_enabled_test_id: uuid.UUID
    customer_id: uuid.UUID | None
    rate: Decimal
    effective_from: date
    effective_to: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PriceQuoteCalculationRequest(BaseModel):
    """Request payload to dynamically resolve pricing, customer contracts, and tax."""

    master_test_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    execution_date: date | None = None
    quantity: int = Field(default=1, ge=1)


class PriceQuoteCalculationResponse(BaseModel):
    """Calculated financial quote including customer contracts, SAC, and GST breakdown."""

    master_test_id: uuid.UUID
    master_test_code: str
    master_test_name: str
    customer_id: uuid.UUID | None
    pricing_source: str
    unit_rate: Decimal
    quantity: int
    subtotal: Decimal
    sac_code: str
    gst_rate_percent: Decimal
    gst_amount: Decimal
    total_price: Decimal
    is_accredited: bool
    turnaround_days: int
