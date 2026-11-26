"""Pydantic v2 schemas for Module 7 Dynamic Metadata & Workflow Definitions."""

import uuid

from pydantic import BaseModel, ConfigDict, Field


class WorkflowStateMetadata(BaseModel):
    """Metadata schema for a workflow state definition."""

    model_config = ConfigDict(from_attributes=True)

    workflow_code: str = Field(..., description="TEST_EXECUTION, DATASHEET")
    state_code: str = Field(..., description="Stable uppercase identifier")
    display_name: str = Field(..., description="Human-readable title")
    display_order: int
    color_code: str = Field(..., description="Color badge tone")
    is_terminal: bool
    locks_editing: bool
    counts_as_overdue: bool
    counts_as_completed: bool
    allows_handover: bool
    allows_scheduling: bool


class WorkflowTransitionMetadata(BaseModel):
    """Metadata schema for an allowed workflow transition."""

    model_config = ConfigDict(from_attributes=True)

    workflow_code: str
    from_state_code: str
    to_state_code: str
    transition_name: str
    required_permission: str | None = None
    requires_reason: bool = False


class ReasonItemMetadata(BaseModel):
    """Metadata schema for a reason catalogue item."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    code: str
    title: str
    description: str | None = None
    requires_explanation: bool = False


class ExecutionSettingsMetadata(BaseModel):
    """Metadata schema for laboratory execution settings."""

    model_config = ConfigDict(from_attributes=True)

    required_sample_verification_checks: list[str]
    allow_technician_pause: bool
    max_pause_duration_hours: int
    equipment_calibration_enforcement: str
    max_attachment_size_mb: int
    allowed_attachment_mimes: list[str]
    offline_sync_max_batch_size: int
    offline_cache_ttl_hours: int
    idempotency_ttl_seconds: int


class ValidationPolicyMetadata(BaseModel):
    """Metadata schema for quality validation rules."""

    model_config = ConfigDict(from_attributes=True)

    section_id: uuid.UUID | None = None
    lab_test_id: uuid.UUID | None = None
    out_of_range_action: str
    allow_auto_save_on_warning: bool
    block_submission_on_unapproved_deviation: bool


class TestingMetadataOverviewResponse(BaseModel):
    """Full consolidated metadata bundle for Module 7 testing workflows."""

    model_config = ConfigDict(from_attributes=True)

    execution_states: list[WorkflowStateMetadata]
    datasheet_states: list[WorkflowStateMetadata]
    states: list[WorkflowStateMetadata] = Field(default_factory=list)
    execution_transitions: list[WorkflowTransitionMetadata]
    datasheet_transitions: list[WorkflowTransitionMetadata]
    transitions: list[WorkflowTransitionMetadata] = Field(default_factory=list)
    reasons: dict[str, list[ReasonItemMetadata]]
    execution_settings: ExecutionSettingsMetadata | None = None
    validation_policies: list[ValidationPolicyMetadata] = Field(default_factory=list)
