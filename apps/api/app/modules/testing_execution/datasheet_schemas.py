"""Pydantic schemas for Module 7 Part L7.3: Dynamic Datasheet Engine & Autosave Drafts.

Compliance:
- Optimistic locking (integer version counter + ETag)
- Full type support: INTEGER, DECIMAL, TEXT, DATETIME, SELECT, BOOLEAN, CHECKBOX, ATTACHMENT, TABLE, CALCULATED
- Immutable version-pinned template rendering
- Repeating specimen observation tracking (row_index, observation_data)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class FieldValueInput(BaseModel):
    """Input representation of an individual observation parameter value."""

    parameter_id: str = Field(..., description="Variable identifier from template parameters")
    text_value: str | None = Field(None, description="String representation of observation")
    numeric_value: Decimal | None = Field(
        None, description="Exact decimal value for math evaluation"
    )
    boolean_value: bool | None = Field(None, description="Boolean flag for checks and switches")
    datetime_value: datetime | None = Field(None, description="Timestamp for timed observations")
    json_value: Any = Field(None, description="Structured table rows or complex object values")
    unit_symbol: str | None = Field(None, description="Measurement unit symbol if applicable")
    is_calculated: bool = Field(
        False, description="True if value was evaluated by safe formula engine"
    )


class ObservationInput(BaseModel):
    """Raw physical reading or multi-specimen tabular entry."""

    row_index: int = Field(
        ..., ge=1, description="1-indexed physical specimen / repeat reading number"
    )
    specimen_identifier: str | None = Field(None, description="Physical specimen code or tag")
    observation_data: dict[str, Any] = Field(
        default_factory=dict, description="Raw sensory or instrumental observation packet"
    )
    is_retest: bool = Field(False, description="Whether this observation row is a retest")


class DatasheetDraftSaveRequest(BaseModel):
    """Autosave draft payload with optimistic locking enforcement."""

    version: int = Field(
        ...,
        ge=1,
        description="Expected current version counter on server (for concurrency control)",
    )
    field_values: list[FieldValueInput] = Field(
        default_factory=list, description="Array of parameter field values to upsert"
    )
    observations: list[ObservationInput] = Field(
        default_factory=list, description="Tabular sub-sample observations"
    )
    change_reason: str | None = Field(
        None, description="Optional justification for modification in audit trail"
    )
    client_mutation_id: str | None = Field(
        None, description="Idempotent client mutation token for offline sync deduplication"
    )


class DatasheetFieldValueResponse(BaseModel):
    """Persisted observation field value."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parameter_id: str
    field_type: str
    text_value: str | None = None
    numeric_value: Decimal | None = None
    boolean_value: bool | None = None
    datetime_value: datetime | None = None
    json_value: Any = None
    unit_symbol: str | None = None
    is_calculated: bool = False
    is_out_of_range: bool = False
    updated_at: datetime


class DatasheetObservationResponse(BaseModel):
    """Persisted sub-sample raw observation reading."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    row_index: int
    specimen_identifier: str | None = None
    observation_data: dict[str, Any]
    is_retest: bool = False
    updated_at: datetime


class DatasheetRenderSchemaResponse(BaseModel):
    """Complete dynamic datasheet rendering contract with pinned template & active draft data."""

    datasheet_id: uuid.UUID
    test_record_id: uuid.UUID
    execution_id: uuid.UUID
    template_id: uuid.UUID
    template_code: str
    template_name: str
    template_version: int
    version: int
    status: str
    is_locked: bool
    parameters: list[dict[str, Any]]
    field_values: list[DatasheetFieldValueResponse] = Field(default_factory=list)
    observations: list[DatasheetObservationResponse] = Field(default_factory=list)
    updated_at: datetime | None = None
    test_id_number: str | None = None
    test_name: str | None = None
    test_code: str | None = None
    sample_reference: str | None = None
    customer_name: str | None = None
    formula_id: uuid.UUID | None = None
    formula_code: str | None = None
    formula_name: str | None = None
    formula_expression: str | None = None
    formula_version: int | None = None
    output_unit_symbol: str | None = None
    return_remarks: str | None = None
    submitted_at: datetime | None = None
    approved_at: datetime | None = None


class DatasheetFieldHistoryResponse(BaseModel):
    """Field-level audit trail record documenting every alteration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parameter_id: str
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any]
    changed_by_user_id: uuid.UUID
    changed_by_email: str | None = None
    reason_text: str | None = None
    changed_at: datetime
