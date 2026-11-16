"""Pydantic v2 validation schemas for Measurement Units and Controlled Unit Conversion."""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PhysicalDimension(StrEnum):
    """SI and derived physical dimensions."""

    LENGTH = "LENGTH"
    MASS = "MASS"
    FORCE = "FORCE"
    PRESSURE = "PRESSURE"
    TEMPERATURE = "TEMPERATURE"
    PERCENTAGE = "PERCENTAGE"
    TIME = "TIME"
    AREA = "AREA"
    VOLUME = "VOLUME"
    MASS_DENSITY = "MASS_DENSITY"
    DIMENSIONLESS = "DIMENSIONLESS"


class CreateMeasurementUnitRequest(BaseModel):
    """Payload to register a new laboratory or platform measurement unit."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(..., min_length=1, max_length=100, description="Unit name (e.g. Millimeter)")
    symbol: str = Field(..., min_length=1, max_length=20, description="Canonical symbol (e.g. mm)")
    dimension: PhysicalDimension = Field(..., description="Physical dimension category")
    base_unit_symbol: str = Field(
        ..., min_length=1, max_length=20, description="SI reference base unit (e.g. m)"
    )
    conversion_factor_to_base: Decimal = Field(
        ...,
        gt=Decimal("0.0"),
        description="Linear multiplier to base unit (e.g. 0.001 for mm -> m)",
    )
    conversion_offset: Decimal = Field(
        default=Decimal("0.0"),
        description="Additive offset for affine conversion (e.g. 273.15 for °C -> K)",
    )

    @field_validator("symbol", "base_unit_symbol")
    @classmethod
    def validate_symbol_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Unit symbol cannot be blank.")
        return v.strip()


class UpdateMeasurementUnitRequest(BaseModel):
    """Payload to update an existing custom measurement unit."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    conversion_factor_to_base: Decimal | None = Field(default=None, gt=Decimal("0.0"))
    conversion_offset: Decimal | None = Field(default=None)
    is_active: bool | None = Field(default=None)


class MeasurementUnitResponse(BaseModel):
    """Detailed summary of a measurement unit."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    name: str
    symbol: str
    dimension: str
    base_unit_symbol: str
    conversion_factor_to_base: Decimal
    conversion_offset: Decimal
    is_system: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ConvertUnitRequest(BaseModel):
    """Request to convert a numerical value between two units (Decision 13)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    from_unit_symbol: str = Field(
        ..., min_length=1, max_length=20, description="Source unit symbol (e.g. kN)"
    )
    to_unit_symbol: str = Field(
        ..., min_length=1, max_length=20, description="Target unit symbol (e.g. N)"
    )
    value: Decimal = Field(..., description="Numerical value to convert")
    confirmed_by_user: bool = Field(
        default=False,
        description="Explicit user confirmation for non-identical unit conversions (Anti-Silent-Mutation)",
    )


class ConvertUnitResponse(BaseModel):
    """Result of controlled unit conversion with calculation trace."""

    model_config = ConfigDict(from_attributes=True)

    from_unit_symbol: str
    to_unit_symbol: str
    input_value: Decimal
    converted_value: Decimal
    dimension: str
    formula_used: str
    is_dimensionally_compatible: bool = True
    requires_user_confirmation: bool = False
    conversion_factor: Decimal
