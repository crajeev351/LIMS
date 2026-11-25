"""Pydantic v2 schemas for Datasheet Observation Parameter Definitions and Template Builder."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DatasheetFieldType(StrEnum):
    """Allowed data input and observation types on a laboratory datasheet."""

    NUMBER = "NUMBER"
    NUMERIC = "NUMERIC"
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    TEXT = "TEXT"
    SELECT = "SELECT"
    BOOLEAN = "BOOLEAN"
    CHECKBOX = "CHECKBOX"
    DATE = "DATE"
    TIME = "TIME"
    DATETIME = "DATETIME"
    TABLE = "TABLE"
    FILE = "FILE"
    IMAGE = "IMAGE"
    ATTACHMENT = "ATTACHMENT"
    CALCULATED = "CALCULATED"


class DatasheetParameterSchema(BaseModel):
    """Configuration for an individual observation parameter on a datasheet."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    id: str = Field(
        ...,
        min_length=1,
        max_length=50,
        pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$",
        description="Machine variable identifier for this parameter",
    )
    label: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Display label of the parameter (e.g. 'Specimen Width')",
    )
    field_type: DatasheetFieldType = Field(
        default=DatasheetFieldType.NUMBER,
        description="Data type (NUMBER, TEXT, SELECT, BOOLEAN, DATE, CALCULATED)",
    )
    symbol: str | None = Field(
        default=None,
        max_length=30,
        description="Algebraic symbol (e.g. 'b', 'P', 'f_ck')",
    )
    unit_symbol: str | None = Field(
        default=None,
        max_length=20,
        description="Measurement unit display symbol (e.g. 'mm', 'kN', 'MPa')",
    )
    unit_id: uuid.UUID | None = Field(
        default=None,
        description="Linked measurement unit master ID",
    )
    min_value: float | None = Field(default=None, description="Minimum validation boundary")
    max_value: float | None = Field(default=None, description="Maximum validation boundary")
    step: float | None = Field(default=None, description="Allowed numeric step increment")
    is_required: bool = Field(default=True, description="Whether input is mandatory")
    default_value: Any | None = Field(default=None, description="Default initial value")
    options: list[str] | None = Field(
        default=None,
        description="Dropdown options for SELECT field types",
    )
    repeat_count: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Number of observation replicates/specimens (e.g. 3 for concrete cubes)",
    )
    is_table_column: bool = Field(
        default=False,
        description="Whether this parameter renders as a column in a repeating observation grid",
    )
    table_id: str | None = Field(
        default=None,
        max_length=50,
        description="Parent table parameter ID if this parameter belongs to an observation table",
    )
    table_columns: list[dict[str, Any]] | None = Field(
        default=None,
        description="Nested column schema definitions if field_type is TABLE",
    )
    order_index: int = Field(
        default=0,
        ge=0,
        description="Visual ordering position on the datasheet",
    )
    help_text: str | None = Field(
        default=None,
        max_length=500,
        description="Guidance notes for the technician executing the test",
    )


class CalculationBindingSchema(BaseModel):
    """Bindings linking datasheet parameters to formula variables for automated computation."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    formula_id: uuid.UUID = Field(
        ...,
        description="Calculation formula ID to invoke",
    )
    formula_version_id: uuid.UUID | None = Field(
        default=None,
        description="Optional pinned formula version ID; if omitted, active version is used",
    )
    parameter_mappings: dict[str, str] = Field(
        default_factory=dict,
        description="Map of formula_variable_name -> datasheet_parameter_id (e.g. {'load_kn': 'param_load'})",
    )
    output_parameter_id: str | None = Field(
        default=None,
        description="Datasheet parameter ID where calculated result is populated",
    )
    aggregate_method: str | None = Field(
        default="AVERAGE",
        description="Aggregation method across multiple replicates (AVERAGE, SUM, MIN, MAX)",
    )


class CreateDatasheetTemplateRequest(BaseModel):
    """Payload to create a new datasheet observation template."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Unique datasheet template code identifier (e.g. 'DS_CONC_CUBE_01')",
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Display title of the datasheet template",
    )
    master_test_id: uuid.UUID | None = Field(
        default=None,
        description="Associated test catalogue master ID",
    )
    parameters: list[DatasheetParameterSchema] = Field(
        ...,
        min_length=1,
        description="List of observation parameter fields and table columns",
    )
    calculation_bindings: CalculationBindingSchema | None = Field(
        default=None,
        description="Optional calculation formula integration binding",
    )


class UpdateDatasheetTemplateRequest(BaseModel):
    """Payload to update an existing unlocked datasheet template."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=255)
    master_test_id: uuid.UUID | None = None
    parameters: list[DatasheetParameterSchema] | None = None
    calculation_bindings: CalculationBindingSchema | None = None
    is_active: bool | None = None


class DatasheetTemplateResponse(BaseModel):
    """Detailed summary of a datasheet template."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    master_test_id: uuid.UUID | None = None
    master_test_code: str | None = None
    master_test_name: str | None = None
    code: str
    name: str
    version: int
    is_active: bool
    is_published: bool
    parameters: list[dict[str, Any]]
    calculation_bindings: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class DatasheetTemplateListResponse(BaseModel):
    """Paginated collection of datasheet templates."""

    model_config = ConfigDict(from_attributes=True)

    templates: list[DatasheetTemplateResponse]
    total: int
    page: int
    page_size: int
