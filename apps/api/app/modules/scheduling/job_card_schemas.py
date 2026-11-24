"""Pydantic schemas for Module 6 Part L6.6: Job Card Generation & Lifecycle Management.

Zero hardcoding: all statuses, grouping modes, layout choices, and reason validations
are dynamically determined from SchedulingSettings, ReasonCatalogue, and master tables.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class JobCardItemResponse(BaseModel):
    """Line item in a Job Card representing an individual test execution instruction."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_card_id: uuid.UUID
    line_number: int
    test_record_id: uuid.UUID
    test_id_number: str
    test_name: str | None = None
    test_schedule_id: uuid.UUID
    sample_id: uuid.UUID
    sample_number: str | None = None
    item_instructions: str | None = None
    status: str
    scheduled_date: date | None = None
    start_time: str | None = None
    end_time: str | None = None
    equipment_name: str | None = None
    test_method_code: str | None = None
    test_standard_code: str | None = None


class JobCardHistoryResponse(BaseModel):
    """Immutable audit trail of a Job Card lifecycle event."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_card_id: uuid.UUID
    action: str
    from_status: str | None = None
    to_status: str | None = None
    performed_by_user_id: uuid.UUID
    performed_by_user_name: str | None = None
    reason: str | None = None
    recorded_at: datetime


class JobCardResponse(BaseModel):
    """Public representation of an official Job Card."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    job_card_number: str
    idempotency_key: str | None = None
    grouping_mode: str
    scheduled_date: date
    section_id: uuid.UUID
    section_name: str | None = None
    technician_id: uuid.UUID | None = None
    technician_name: str | None = None
    status: str
    template_id: uuid.UUID | None = None
    special_instructions: str | None = None
    acknowledged_at: datetime | None = None
    generated_pdf_url: str | None = None
    reprint_count: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    items: list[JobCardItemResponse] = Field(default_factory=list)
    history_entries: list[JobCardHistoryResponse] = Field(default_factory=list)


class JobCardListResponse(BaseModel):
    """List response for Job Cards."""

    __test__ = False
    items: list[JobCardResponse]
    total: int


class JobCardGenerateRequest(BaseModel):
    """Request payload to generate Job Cards on-demand or by schedule."""

    __test__ = False
    scheduled_date: date = Field(..., description="Target execution date")
    section_id: uuid.UUID | None = Field(None, description="Optional section filter")
    technician_id: uuid.UUID | None = Field(None, description="Optional technician filter")
    grouping_mode: str | None = Field(
        None,
        description="Override grouping mode: INDIVIDUAL, TECHNICIAN_WISE, SECTION_WISE, DAILY_CONSOLIDATED",
    )
    test_schedule_ids: list[uuid.UUID] | None = Field(
        None,
        description="Explicit schedule IDs to generate job cards for",
    )
    template_id: uuid.UUID | None = Field(None, description="Optional template layout override")
    special_instructions: str | None = Field(None, description="Job card level instructions")
    force_regenerate: bool = Field(
        False,
        description="If True, regenerates existing DRAFT cards for this date/group",
    )


class JobCardGenerateResponse(BaseModel):
    """Summary of Job Cards generated."""

    __test__ = False
    scheduled_date: date
    grouping_mode: str
    total_generated: int
    job_cards: list[JobCardResponse]


class JobCardCancelRequest(BaseModel):
    """Request payload to cancel an active Job Card."""

    __test__ = False
    reason_id: uuid.UUID = Field(
        ...,
        description="Mandatory reference to ReasonCatalogue entry (category=JOB_CARD_CANCELLATION or TEST_CANCELLATION)",
    )
    remarks: str | None = Field(None, description="Cancellation notes")


class JobCardPrintLineItem(BaseModel):
    """Formatted printable line item with complete sample and method traceability."""

    __test__ = False
    line_number: int
    test_id_number: str
    test_name: str
    inward_number: str
    sample_number: str
    customer_name: str
    material_name: str
    test_method: str
    test_standard: str
    equipment: str
    instructions: str | None = None
    priority: str
    due_date: str | None = None


class JobCardPrintPayload(BaseModel):
    """Comprehensive printable data structure matching Spec Section 7 & 8."""

    __test__ = False
    job_card_number: str
    date: str
    section_name: str
    technician_name: str
    status: str
    reprint_count: int
    is_reprint: bool
    printed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    special_instructions: str | None = None
    lines: list[JobCardPrintLineItem] = Field(default_factory=list)
