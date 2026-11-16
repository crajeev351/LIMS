"""Pydantic v2 validation schemas for Central Master Test Catalogue Management."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TestDiscipline(StrEnum):
    """High-level engineering and laboratory testing disciplines."""

    CIVIL = "CIVIL"
    MECHANICAL = "MECHANICAL"
    CHEMICAL = "CHEMICAL"
    NDT = "NDT"
    BIOLOGICAL = "BIOLOGICAL"
    ELECTRICAL = "ELECTRICAL"


class CreateMasterTestRequest(BaseModel):
    """Payload to register a new test catalogue item."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Machine-readable unique test code (e.g. 'TEST_CONC_COMP_01')",
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Display name of test (e.g. 'Compressive Strength of Concrete Cubes')",
    )
    discipline: TestDiscipline = Field(
        ...,
        description="Engineering discipline (CIVIL, MECHANICAL, CHEMICAL, NDT, etc.)",
    )
    sub_discipline: str | None = Field(
        default=None,
        max_length=100,
        description="Sub-discipline category (e.g. 'Concrete & Aggregates')",
    )
    default_section_id: uuid.UUID | None = Field(
        default=None,
        description="Default laboratory testing section reference",
    )
    standard_id: uuid.UUID | None = Field(
        default=None,
        description="Associated testing standard ID",
    )
    method_id: uuid.UUID | None = Field(
        default=None,
        description="Associated testing method procedure ID",
    )
    formula_id: uuid.UUID | None = Field(
        default=None,
        description="Associated calculation formula ID",
    )
    default_unit_id: uuid.UUID | None = Field(
        default=None,
        description="Default measurement unit ID for test result",
    )
    turnaround_time_hours: int = Field(
        default=24,
        ge=1,
        le=8760,
        description="Standard committed turnaround duration in hours",
    )
    sample_retention_days: int = Field(
        default=30,
        ge=0,
        le=3650,
        description="Post-test remnant sample retention period in days",
    )
    minimum_sample_quantity: str | None = Field(
        default=None,
        max_length=100,
        description="Minimum specimen quantity required (e.g. '3 Cubes of 150mm')",
    )
    description: str | None = Field(
        default=None,
        max_length=3000,
        description="Detailed test scope, principle, and apparatus notes",
    )


class UpdateMasterTestRequest(BaseModel):
    """Payload to update an existing master test catalogue entry."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=255)
    discipline: TestDiscipline | None = Field(default=None)
    sub_discipline: str | None = Field(default=None, max_length=100)
    default_section_id: uuid.UUID | None = Field(default=None)
    standard_id: uuid.UUID | None = Field(default=None)
    method_id: uuid.UUID | None = Field(default=None)
    formula_id: uuid.UUID | None = Field(default=None)
    default_unit_id: uuid.UUID | None = Field(default=None)
    turnaround_time_hours: int | None = Field(default=None, ge=1, le=8760)
    sample_retention_days: int | None = Field(default=None, ge=0, le=3650)
    minimum_sample_quantity: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=3000)
    is_active: bool | None = Field(default=None)


class MasterTestResponse(BaseModel):
    """Detailed summary of a master test catalogue entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    code: str
    name: str
    discipline: str
    sub_discipline: str | None = None
    default_section_id: uuid.UUID | None = None
    standard_id: uuid.UUID | None = None
    standard_code: str | None = None
    standard_name: str | None = None
    method_id: uuid.UUID | None = None
    method_code: str | None = None
    formula_id: uuid.UUID | None = None
    default_unit_id: uuid.UUID | None = None
    default_unit_symbol: str | None = None
    turnaround_time_hours: int
    sample_retention_days: int
    minimum_sample_quantity: str | None = None
    description: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MasterTestListResponse(BaseModel):
    """Paginated collection of master test catalogue entries."""

    model_config = ConfigDict(from_attributes=True)

    tests: list[MasterTestResponse]
    total: int
    page: int
    page_size: int
