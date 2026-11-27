"""Pydantic schemas for Module 7 Part L7.2: Test Execution Lifecycle & Technician Workbench.

Strict compliance:
- Dynamic configuration values (no hardcoded state lists or reason codes)
- Input validation via Pydantic v2
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class SampleVerificationCheckItem(BaseModel):
    """Specific checklist item outcome recorded during physical sample verification."""

    check_code: str = Field(..., description="Configured check identifier e.g. IDENTITY, CONDITION")
    passed: bool = Field(..., description="True if specimen passes physical inspection")
    remarks: str | None = Field(None, description="Optional technician notes or deficiency notes")


class SampleVerificationPayload(BaseModel):
    """Aggregate physical sample verification payload before starting testing."""

    checks: list[SampleVerificationCheckItem] = Field(
        default_factory=list,
        description="List of individual verification checks executed",
    )
    overall_passed: bool = Field(..., description="True if all mandatory checks passed")
    remarks: str | None = Field(None, description="General physical intake/verification remarks")


class ExecutionStartPayload(BaseModel):
    """Request payload to initiate execution of a scheduled test record."""

    job_card_id: uuid.UUID = Field(..., description="Parent Job Card UUID")
    test_record_id: uuid.UUID = Field(..., description="Target Test Record UUID")
    verification: SampleVerificationPayload = Field(
        ..., description="Pre-test sample verification results"
    )
    equipment_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="Optional list of equipment planned for use in this run",
    )
    remarks: str | None = Field(None, description="Initial execution comments")


class ExecutionPausePayload(BaseModel):
    """Request payload to pause an in-progress test run."""

    reason_id: uuid.UUID = Field(..., description="UUID from reason_catalogue under HOLD category")
    remarks: str | None = Field(None, description="Additional context for pausing the test")


class ExecutionResumePayload(BaseModel):
    """Request payload to resume a paused test execution."""

    remarks: str | None = Field(None, description="Resumption comments")


class ExecutionCompletePayload(BaseModel):
    """Request payload to mark testing execution complete and ready for datasheet finalization."""

    remarks: str | None = Field(None, description="Final testing execution observations")


class ExecutionIssuePayload(BaseModel):
    """Request payload to raise an operational issue or halt a test run."""

    reason_id: uuid.UUID = Field(..., description="UUID from reason_catalogue")
    remarks: str = Field(
        ..., min_length=3, description="Mandatory details of the impediment or issue"
    )


class TestExecutionEventResponse(BaseModel):
    """Immutable progression event record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    from_status: str | None
    to_status: str
    triggered_by_user_id: uuid.UUID
    event_timestamp: datetime
    reason_id: uuid.UUID | None = None
    remarks: str | None = None


class TestExecutionResponse(BaseModel):
    """Complete representation of a test execution instance."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    test_record_id: uuid.UUID
    job_card_id: uuid.UUID
    technician_id: uuid.UUID
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    paused_at: datetime | None = None
    resumed_at: datetime | None = None
    total_pause_duration_minutes: int = 0
    sample_verified: bool = False
    sample_verification_details: dict[str, Any] | None = None
    sample_verification_mismatch: bool = False
    hold_reason_id: uuid.UUID | None = None
    remarks: str | None = None
    created_at: datetime
    updated_at: datetime
    events: list[TestExecutionEventResponse] = Field(default_factory=list)
    test_id_number: str | None = None
    test_name: str | None = None
    sample_reference: str | None = None
    job_card_number: str | None = None
    datasheet_id: uuid.UUID | None = None
    datasheet_status: str | None = None
    return_remarks: str | None = None
    formula_name: str | None = None
    formula_expression: str | None = None


class JobCardExecutionContextResponse(BaseModel):
    """Scoped execution context for a job card ensuring strict technician authorization."""

    job_card_id: uuid.UUID
    job_card_number: str
    scheduled_date: date
    status: str
    section_id: uuid.UUID
    section_name: str
    technician_id: uuid.UUID | None = None
    technician_name: str | None = None
    required_sample_checks: list[str] = Field(default_factory=list)
    required_verification_checks: list[str] = Field(default_factory=list)
    allow_technician_pause: bool = True
    max_pause_duration_hours: int = 12
    test_items: list[dict[str, Any]] = Field(default_factory=list)
    items: list[dict[str, Any]] = Field(default_factory=list)


class TechnicianDashboardSummary(BaseModel):
    """Personalized technician workbench metrics and active queues."""

    assigned_count: int = 0
    in_progress_count: int = 0
    draft_datasheets_count: int = 0
    submitted_count: int = 0
    overdue_count: int = 0
    active_executions: list[TestExecutionResponse] = Field(default_factory=list)
    assigned_job_cards: list[dict[str, Any]] = Field(default_factory=list)
