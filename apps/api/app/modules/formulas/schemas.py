"""Pydantic v2 schemas for Calculation Formulas and Version Lifecycle."""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FormulaVersionStatus(StrEnum):
    """Lifecycle progression states for formula revisions."""

    DRAFT = "DRAFT"
    SANDBOX_TESTED = "SANDBOX_TESTED"
    PUBLISHED = "PUBLISHED"
    DEPRECATED = "DEPRECATED"


class InputParameterSchema(BaseModel):
    """Schema for a single input variable parameter expected by the formula."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(
        ...,
        min_length=1,
        max_length=50,
        pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$",
        description="Variable machine identifier matching AST name",
    )
    label: str | None = Field(
        default=None,
        max_length=100,
        description="Human-readable parameter title (e.g. 'Maximum Applied Load')",
    )
    symbol: str | None = Field(
        default=None,
        max_length=30,
        description="Algebraic symbol (e.g. 'P', 'f_ck', 'γ_d')",
    )
    unit_symbol: str | None = Field(
        default=None,
        max_length=20,
        description="Measurement unit symbol (e.g. 'kN', 'mm', 'MPa')",
    )
    data_type: str = Field(
        default="NUMBER",
        max_length=20,
        description="Parameter data type (NUMBER, INTEGER, BOOLEAN)",
    )
    required: bool = Field(default=True, description="Whether parameter is mandatory")
    default: float | None = Field(default=None, description="Default fallback value")
    description: str | None = Field(
        default=None,
        max_length=500,
        description="Guidance on measuring or obtaining this parameter",
    )


class CreateFormulaRequest(BaseModel):
    """Payload to register a new calculation formula with initial Version 1 (DRAFT)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Unique machine code identifier (e.g. 'FORM_CONC_COMP_01')",
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Descriptive formula name",
    )
    description: str | None = Field(
        default=None,
        max_length=3000,
        description="Technical scope, standard references, or derivation notes",
    )
    expression: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Algebraic expression (e.g. '(load_kn * 1000) / (width_mm * length_mm)')",
    )
    input_parameters: list[InputParameterSchema] = Field(
        default_factory=list,
        description="List of declared input variables",
    )
    output_unit_id: uuid.UUID | None = Field(
        default=None,
        description="Target measurement unit ID for the computed result",
    )
    rounding_places: int = Field(
        default=2,
        ge=0,
        le=20,
        description="Decimal places for rounding evaluated results",
    )


class UpdateFormulaDraftRequest(BaseModel):
    """Payload to update an unlocked DRAFT formula version."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=3000)
    expression: str | None = Field(default=None, min_length=1, max_length=2000)
    input_parameters: list[InputParameterSchema] | None = None
    output_unit_id: uuid.UUID | None = None
    rounding_places: int | None = Field(default=None, ge=0, le=20)
    change_summary: str | None = Field(default=None, max_length=1000)


class CreateDraftVersionRequest(BaseModel):
    """Payload to create a new revision (version bump) for an existing formula."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    expression: str = Field(..., min_length=1, max_length=2000)
    input_parameters: list[InputParameterSchema] = Field(default_factory=list)
    output_unit_id: uuid.UUID | None = None
    rounding_places: int = Field(default=2, ge=0, le=20)
    change_summary: str | None = Field(
        default=None,
        max_length=1000,
        description="Explanation of revisions made compared to previous version",
    )


class PublishFormulaVersionRequest(BaseModel):
    """Payload to approve, lock, and publish a formula version."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    change_summary: str | None = Field(
        default=None,
        max_length=1000,
        description="Final approval note or release notes",
    )


class SandboxExecutionRequest(BaseModel):
    """Payload to test an expression in an isolated sandbox."""

    model_config = ConfigDict(extra="forbid")

    expression: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional ad-hoc expression; if omitted, uses designated formula version expression",
    )
    inputs: dict[str, Any] = Field(
        ...,
        description="Dictionary mapping variable names to numeric/string/decimal values",
    )
    rounding_places: int | None = Field(
        default=None,
        ge=0,
        le=20,
        description="Optional override for result rounding precision",
    )


class SandboxExecutionResponse(BaseModel):
    """Evaluation result from sandbox execution."""

    success: bool
    result: Decimal | None = None
    error: str | None = None
    variables_required: list[str] = Field(default_factory=list)
    execution_time_ms: float = 0.0


class FormulaVersionResponse(BaseModel):
    """Detailed summary of a specific formula revision."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    formula_id: uuid.UUID
    version_number: int
    expression: str
    ast_representation: dict[str, Any]
    input_parameters: list[dict[str, Any]]
    output_unit_id: uuid.UUID | None = None
    output_unit_symbol: str | None = None
    rounding_places: int
    status: str
    is_locked: bool
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    change_summary: str | None = None
    created_at: datetime
    updated_at: datetime


class FormulaResponse(BaseModel):
    """Summary of a calculation formula with current version details."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    code: str
    name: str
    description: str | None = None
    is_active: bool
    current_version_id: uuid.UUID | None = None
    current_version: FormulaVersionResponse | None = None
    current_expression: str | None = None
    return_unit: str | None = None
    current_version_number: int | None = None
    versions: list[FormulaVersionResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class FormulaListResponse(BaseModel):
    """Paginated collection of calculation formulas."""

    model_config = ConfigDict(from_attributes=True)

    formulas: list[FormulaResponse]
    items: list[FormulaResponse] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int = 1
