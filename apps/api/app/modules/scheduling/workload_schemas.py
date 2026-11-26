"""Pydantic v2 schemas for Module 6 Part L6.5: Workload Calculation & Section Allocation.

Zero hardcoding: all bands, thresholds, priorities, and roles are dynamically determined
from SchedulingSettings, ReasonCatalogue, and dynamic database master tables.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class TechnicianWorkloadItem(BaseModel):
    """Workload representation for a single technician on a given target date."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    technician_id: uuid.UUID
    technician_name: str
    technician_email: str
    section_id: uuid.UUID | None = None
    section_name: str | None = None
    assigned_tests_count: int
    total_estimated_minutes: int
    workload_band: str = Field(
        ...,
        description="Dynamic workload band derived from SchedulingSettings: LOW, NORMAL, HIGH",
    )
    is_available: bool = Field(
        True,
        description="False if on leave, holiday, or marked unavailable for dispatch",
    )
    unavailability_reasons: list[str] = Field(
        default_factory=list,
        description="Active leaves or unavailabilities for the target date",
    )
    active_test_ids: list[str] = Field(
        default_factory=list,
        description="Assigned test ID numbers for the target date",
    )


class TechnicianWorkloadListResponse(BaseModel):
    """Response wrapping a list of technician workload items."""

    __test__ = False
    target_date: date
    section_id: uuid.UUID | None = None
    items: list[TechnicianWorkloadItem]
    total_technicians: int
    overloaded_count: int


class SectionDashboardMetricsResponse(BaseModel):
    """Section manager dashboard KPIs according to Spec Section 5."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    section_id: uuid.UUID
    section_name: str
    target_date: date
    scheduled_today_count: int = Field(
        ..., description="Count of tests scheduled on the target date"
    )
    pending_tests_count: int = Field(
        ..., description="Count of tests created or awaiting start in the section"
    )
    in_progress_tests_count: int = Field(..., description="Count of tests currently executing")
    completed_tests_count: int = Field(..., description="Count of completed tests in the section")
    delayed_tests_count: int = Field(
        ...,
        description="Tests where planned completion date is before target date and not completed/cancelled",
    )
    on_hold_tests_count: int = Field(..., description="Tests currently in ON_HOLD status")
    available_technicians_count: int = Field(
        ..., description="Number of section technicians available on target date"
    )
    total_technicians_count: int = Field(
        ..., description="Total technicians assigned to this section"
    )
    equipment_total_count: int = Field(
        ..., description="Total active equipment assigned to this section"
    )
    equipment_available_count: int = Field(
        ..., description="Equipment not currently out of calibration or in maintenance"
    )
    upcoming_schedules_count: int = Field(..., description="Scheduled tests in next 7 days")
    as_of: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RebalanceSuggestionItem(BaseModel):
    """Suggested reassignment to rebalance workload between section technicians."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    source_technician_id: uuid.UUID
    source_technician_name: str
    source_workload_band: str
    target_technician_id: uuid.UUID
    target_technician_name: str
    target_workload_band: str
    test_schedule_id: uuid.UUID
    test_record_id: uuid.UUID
    test_id_number: str
    test_name: str
    estimated_duration_minutes: int
    scheduled_date: date
    start_time: str
    end_time: str
    recommendation_reason: str


class WorkloadRebalanceResponse(BaseModel):
    """List of intelligent workload rebalancing recommendations."""

    __test__ = False
    section_id: uuid.UUID
    section_name: str
    target_date: date
    total_suggestions: int
    suggestions: list[RebalanceSuggestionItem]


class ReassignTechnicianRequest(BaseModel):
    """Request payload to reassign a scheduled test to another technician."""

    __test__ = False
    test_schedule_id: uuid.UUID
    new_technician_id: uuid.UUID
    reason_id: uuid.UUID = Field(
        ...,
        description="Mandatory reference to ReasonCatalogue entry (category=REASSIGNMENT or RESCHEDULE)",
    )
    remarks: str | None = Field(
        None,
        description="Additional context or handover instructions",
    )


class ReassignTechnicianResponse(BaseModel):
    """Response after executing a technician reassignment."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    test_schedule_id: uuid.UUID
    test_record_id: uuid.UUID
    test_id_number: str
    previous_technician_id: uuid.UUID | None
    previous_technician_name: str | None
    new_technician_id: uuid.UUID
    new_technician_name: str
    reassigned_at: datetime
    remarks: str | None


class RebalanceAssignmentItem(BaseModel):
    """Individual item for batch rebalancing."""

    __test__ = False
    test_schedule_id: uuid.UUID
    new_technician_id: uuid.UUID
    reason_id: uuid.UUID | None = None
    remarks: str | None = None


class ApplyRebalanceRequest(BaseModel):
    """Batch rebalance application request."""

    __test__ = False
    assignments: list[RebalanceAssignmentItem]


class ApplyRebalanceResponse(BaseModel):
    """Batch rebalance application response."""

    __test__ = False
    reassigned_count: int
    message: str
