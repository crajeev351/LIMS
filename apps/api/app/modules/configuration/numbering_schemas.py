"""Pydantic v2 schemas for Concurrency-Safe Document Numbering Engine."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NumberingEntityType(StrEnum):
    """Canonical entities requiring concurrency-safe sequential identifiers."""

    CUSTOMER = "CUSTOMER"
    INWARD = "INWARD"
    SAMPLE = "SAMPLE"
    TEST_REQUEST = "TEST_REQUEST"
    TEST_RECORD = "TEST_RECORD"
    JOB_CARD = "JOB_CARD"
    WORKSHEET = "WORKSHEET"
    REPORT = "REPORT"
    QUOTATION = "QUOTATION"
    PROFORMA_INVOICE = "PROFORMA_INVOICE"
    INVOICE = "INVOICE"
    RECEIPT = "RECEIPT"
    PAYMENT_RECEIPT = "PAYMENT_RECEIPT"
    CREDIT_NOTE = "CREDIT_NOTE"
    DEBIT_NOTE = "DEBIT_NOTE"
    EXPENSE = "EXPENSE"
    EQUIPMENT = "EQUIPMENT"
    CALIBRATION = "CALIBRATION"


class ResetFrequency(StrEnum):
    """Periodic reset interval rule for sequence counters."""

    FINANCIAL_YEAR = "FINANCIAL_YEAR"
    CALENDAR_YEAR = "CALENDAR_YEAR"
    MONTHLY = "MONTHLY"
    NEVER = "NEVER"


class ConfigureNumberingSequenceRequest(BaseModel):
    """Payload to configure or update sequence pattern rules for an entity."""

    prefix: str = Field(
        default="",
        max_length=50,
        description="Format template with tokens e.g. 'IMP/SMP/{FY}/', 'JOB-{YYYY}-'",
    )
    suffix: str | None = Field(default=None, max_length=50)
    padding_length: int = Field(
        default=4, ge=1, le=10, description="Digit zero-padding length (e.g. 4 -> 0001)"
    )
    reset_frequency: ResetFrequency = ResetFrequency.FINANCIAL_YEAR
    section_id: uuid.UUID | None = None
    is_gapless: bool = False
    is_active: bool = True

    @field_validator("prefix", "suffix")
    @classmethod
    def sanitize_templates(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.strip()


class NumberingSequenceResponse(BaseModel):
    """Detailed configuration and current state of a numbering sequence."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    entity_type: str
    section_id: uuid.UUID | None = None
    prefix: str
    suffix: str | None = None
    current_number: int
    padding_length: int
    reset_frequency: str
    last_reset_year: int | None = None
    last_reset_month: int | None = None
    is_gapless: bool = False
    is_active: bool
    next_preview: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NumberingSequenceListResponse(BaseModel):
    """List of all configured numbering sequences for a tenant."""

    items: list[NumberingSequenceResponse]
    total: int


class AllocateNumberRequest(BaseModel):
    """Request to allocate one or more sequential document identifiers."""

    count: int = Field(
        default=1,
        ge=1,
        le=1000,
        description="Number of sequential identifiers to allocate in a single atomic transaction",
    )


class AllocatedNumberResponse(BaseModel):
    """Result of an atomic sequence allocation."""

    entity_type: str
    formatted_number: str
    sequence_number: int
    allocated_at: datetime


class AllocatedBatchResponse(BaseModel):
    """Result of an atomic batch sequence allocation."""

    entity_type: str
    count: int
    start_number: int
    end_number: int
    formatted_numbers: list[str]
    allocated_at: datetime


class NumberPreviewResponse(BaseModel):
    """Dry-run preview of the next formatted identifier without incrementing the counter."""

    entity_type: str
    next_number: int
    formatted_preview: str
    reset_frequency: str
    current_financial_year: str
