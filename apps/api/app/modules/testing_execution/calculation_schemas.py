"""Pydantic schemas for Module 7 Part L7.4: Safe Formula Calculation & Pre-Submission Validation.

Compliance:
- Arbitrary-precision calculation tracking
- Immutable CalculationRecord input/output audit snapshots
- Dynamic out-of-range action policies (WARN, CONFIRM, REQUIRE_REASON, MANDATORY_APPROVAL)
- Structured validation diagnostic error/warning items
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

__test__ = False


class CalculationTriggerRequest(BaseModel):
    """Payload to trigger safe calculation evaluation on active draft observations."""

    rounding_places: int | None = Field(
        None, ge=0, le=10, description="Override precision rounding"
    )


class CalculatedParameterResult(BaseModel):
    """Individual calculated parameter outcome."""

    parameter_id: str
    calculated_value: Decimal
    formatted_value: str
    unit_symbol: str | None = None
    is_out_of_range: bool = False


class DatasheetCalculationResponse(BaseModel):
    """Complete calculation execution outcome with audit references."""

    datasheet_id: uuid.UUID
    calculation_record_id: uuid.UUID
    formula_id: uuid.UUID | None = None
    formula_version_id: uuid.UUID | None = None
    formula_version_number: int
    status: str
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    results: list[CalculatedParameterResult] = Field(default_factory=list)
    rounding_places: int
    calculated_at: datetime
    error_message: str | None = None


class ValidationDiagnosticItem(BaseModel):
    """Structured diagnostic message for validation checks."""

    code: str
    message: str
    parameter_id: str | None = None
    row_index: int | None = None
    severity: str = "ERROR"  # ERROR, WARNING
    action_required: str | None = None


class DatasheetValidationResponse(BaseModel):
    """Pre-submission verification outcome documenting readiness for Module 8 review."""

    datasheet_id: uuid.UUID
    is_valid: bool
    status: str
    blocking_errors: list[ValidationDiagnosticItem] = Field(default_factory=list)
    warnings: list[ValidationDiagnosticItem] = Field(default_factory=list)
    out_of_range_action: str
    requires_supervisor_approval: bool = False
    validated_at: datetime
