"""Pydantic v2 validation schemas for Test Standards and Approved Testing Methods."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class StandardStatus(StrEnum):
    """Accreditation and lifecycle status of a testing standard."""

    CURRENT = "CURRENT"
    SUPERSEDED = "SUPERSEDED"
    WITHDRAWN = "WITHDRAWN"


class CreateStandardRequest(BaseModel):
    """Payload to register a new testing standard."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Standard code (e.g. 'IS 516 (Part 1/Sec 1): 2021', 'ASTM C39/C39M-21')",
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Full title of testing standard",
    )
    organization: str = Field(
        ...,
        min_length=2,
        max_length=50,
        description="Publishing standards organization (BIS, ASTM, ISO, DIN, BS, AASHTO, IRC)",
    )
    year: str | None = Field(
        default=None,
        max_length=20,
        description="Revision/publication year (e.g. '2021')",
    )
    status: StandardStatus = Field(
        default=StandardStatus.CURRENT,
        description="Status flag (CURRENT, SUPERSEDED, WITHDRAWN)",
    )
    effective_date: date | None = Field(
        default=None,
        description="Effective enforcement date of this revision",
    )
    superseded_by_id: uuid.UUID | None = Field(
        default=None,
        description="Reference ID of newer standard if this revision is superseded",
    )
    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Scope and applicability summary notes",
    )


class UpdateStandardRequest(BaseModel):
    """Payload to update an existing standard."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    code: str | None = Field(default=None, min_length=2, max_length=100)
    name: str | None = Field(default=None, min_length=2, max_length=255)
    organization: str | None = Field(default=None, min_length=2, max_length=50)
    year: str | None = Field(default=None, max_length=20)
    status: StandardStatus | None = Field(default=None)
    effective_date: date | None = Field(default=None)
    superseded_by_id: uuid.UUID | None = Field(default=None)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = Field(default=None)


class MethodResponse(BaseModel):
    """Detailed summary of an approved testing procedure/method."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    standard_id: uuid.UUID
    standard_code: str | None = None
    code: str
    name: str
    description: str | None = None
    apparatus_required: str | None = None
    sample_preparation: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CreateMethodRequest(BaseModel):
    """Payload to register an approved testing method under a standard."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    standard_id: uuid.UUID = Field(..., description="Parent standard identifier")
    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Method clause/code (e.g. 'IS 516:CL-5', 'ASTM C39:PROC-A')",
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Descriptive name of testing method",
    )
    description: str | None = Field(default=None, max_length=2000)
    apparatus_required: str | None = Field(default=None, max_length=2000)
    sample_preparation: str | None = Field(default=None, max_length=2000)


class UpdateMethodRequest(BaseModel):
    """Payload to update an existing testing method."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    code: str | None = Field(default=None, min_length=2, max_length=100)
    name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    apparatus_required: str | None = Field(default=None, max_length=2000)
    sample_preparation: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = Field(default=None)


class StandardResponse(BaseModel):
    """Detailed summary of a testing standard."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None = None
    code: str
    name: str
    organization: str
    year: str | None = None
    status: str
    effective_date: date | None = None
    superseded_by_id: uuid.UUID | None = None
    description: str | None = None
    is_active: bool
    methods_count: int = 0
    created_at: datetime
    updated_at: datetime


class StandardWithMethodsResponse(StandardResponse):
    """Standard details including all associated testing methods."""

    methods: list[MethodResponse] = Field(default_factory=list)
