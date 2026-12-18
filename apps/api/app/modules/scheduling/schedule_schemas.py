"""Pydantic v2 Schemas for Test Scheduling, Conflict Detection, and Calendar."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Prevent pytest collection
__test__ = False


class ScheduleConflictItem(BaseModel):
    """Specific conflict diagnosed during scheduling evaluation."""

    __test__ = False
    conflict_type: str = Field(
        ...,
        description="Type of conflict (e.g. TECHNICIAN_OVERLAP, EQUIPMENT_OVERLAP, CALIBRATION_RESTRICTION, LAB_HOLIDAY, etc.)",
    )
    severity: str = Field(..., description="BLOCKING or WARNING")
    message: str = Field(..., description="Human-readable explanation of conflict")
    conflicting_entity_id: uuid.UUID | None = None
    conflicting_entity_name: str | None = None


class ScheduleConflictCheckRequest(BaseModel):
    """Payload to simulate and diagnose scheduling conflicts before committing."""

    __test__ = False
    test_record_id: uuid.UUID | None = None
    scheduled_date: date
    start_time: str = Field(..., description="HH:MM format e.g. '09:30'")
    end_time: str = Field(..., description="HH:MM format e.g. '11:00'")
    technician_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    exclude_schedule_id: uuid.UUID | None = Field(
        default=None,
        description="Optional existing schedule ID to ignore (e.g., when rescheduling itself)",
    )


class ScheduleConflictCheckResponse(BaseModel):
    """Diagnostic conflict analysis result."""

    __test__ = False
    has_conflicts: bool
    has_blocking_conflicts: bool
    conflicts: list[ScheduleConflictItem] = []


class TestScheduleCreateRequest(BaseModel):
    """Creation payload to book a test execution slot."""

    __test__ = False
    test_record_id: uuid.UUID
    scheduled_date: date
    start_time: str = Field(..., description="HH:MM format e.g. '09:30'")
    end_time: str = Field(..., description="HH:MM format e.g. '11:00'")
    expected_duration_minutes: int | None = None
    section_id: uuid.UUID | None = None
    technician_id: uuid.UUID | None = None
    reviewer_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    priority: str | None = None
    requested_completion_date: date | None = None
    planned_completion_date: date | None = None
    schedule_remarks: str | None = None
    override_conflicts: bool = False


class TestScheduleRescheduleRequest(BaseModel):
    """Rescheduling request with mandatory ReasonCatalogue reference."""

    __test__ = False
    new_scheduled_date: date
    new_start_time: str = Field(..., description="HH:MM format e.g. '14:00'")
    new_end_time: str = Field(..., description="HH:MM format e.g. '15:30'")
    reason_id: uuid.UUID = Field(
        ..., description="Mandatory reference to reason_catalogue for audit compliance"
    )
    remarks: str = Field(
        default="Rescheduled via scheduling console",
        description="Detailed rescheduling explanation",
    )
    technician_id: uuid.UUID | None = None
    reviewer_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    planned_completion_date: date | None = None
    override_conflicts: bool = False

    @model_validator(mode="after")
    def validate_remarks(self) -> Self:
        if not self.remarks or len(self.remarks.strip()) < 3:
            self.remarks = "Rescheduled via scheduling console"
        return self


class TestScheduleCancelRequest(BaseModel):
    """Cancellation submission with mandatory ReasonCatalogue reference."""

    __test__ = False
    reason_id: uuid.UUID | None = None
    cancellation_reason_id: uuid.UUID | None = None
    remarks: str = Field(
        default="Cancelled via scheduling console",
        description="Cancellation audit remarks",
    )

    @model_validator(mode="after")
    def validate_cancel(self) -> Self:
        if not self.reason_id and self.cancellation_reason_id:
            self.reason_id = self.cancellation_reason_id
        if not self.reason_id:
            raise ValueError("reason_id or cancellation_reason_id is required")
        if not self.remarks or len(self.remarks.strip()) < 3:
            self.remarks = "Cancelled via scheduling console"
        return self


class TestScheduleResponse(BaseModel):
    """Public representation of a scheduled test slot."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    test_record_id: uuid.UUID
    test_id_number: str
    test_name: str | None = None
    sample_number: str | None = None
    section_id: uuid.UUID
    section_name: str | None = None
    scheduled_date: date
    start_time: str
    end_time: str
    expected_duration_minutes: int
    priority: str
    status: str
    requested_completion_date: date | None = None
    planned_completion_date: date
    actual_completion_date: date | None = None
    assigned_technician_id: uuid.UUID | None = None
    assigned_technician_name: str | None = None
    assigned_reviewer_id: uuid.UUID | None = None
    assigned_reviewer_name: str | None = None
    assigned_equipment_id: uuid.UUID | None = None
    assigned_equipment_name: str | None = None
    schedule_remarks: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TestScheduleListResponse(BaseModel):
    """Paginated or listed schedule response."""

    __test__ = False
    items: list[TestScheduleResponse]
    total: int


class TestScheduleHistoryResponse(BaseModel):
    """Immutable audit trail of a scheduling slot."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    test_schedule_id: uuid.UUID
    test_record_id: uuid.UUID
    change_type: str
    previous_scheduled_date: date | None = None
    previous_start_time: str | None = None
    new_scheduled_date: date | None = None
    new_start_time: str | None = None
    previous_completion_date: date | None = None
    new_completion_date: date | None = None
    reschedule_reason_id: uuid.UUID | None = None
    delay_reason_id: uuid.UUID | None = None
    remarks: str | None = None
    customer_notification_required: bool = False
    changed_by_user_id: uuid.UUID
    changed_by_user_name: str | None = None
    recorded_at: datetime


class CalendarEventItem(BaseModel):
    """Calendar event formatted for full-calendar, daily, weekly, or resource views."""

    __test__ = False
    id: str
    schedule_id: uuid.UUID
    test_record_id: uuid.UUID
    title: str
    test_id_number: str
    section_id: uuid.UUID
    section_name: str
    start: str
    end: str
    date: str
    status: str
    priority: str
    priority_color: str | None = None
    technician_id: uuid.UUID | None = None
    technician_name: str | None = None
    equipment_id: uuid.UUID | None = None
    equipment_name: str | None = None


class CalendarFeedResponse(BaseModel):
    """Calendar schedule feed response with date bounds and filters."""

    __test__ = False
    events: list[CalendarEventItem]
    date_from: date
    date_to: date
    total_events: int
