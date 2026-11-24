"""Pydantic schemas for Module 6 Scheduling Metadata Endpoints."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict


class WorkflowStateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_code: str
    state_code: str
    display_name: str
    display_order: int
    color_code: str
    is_terminal: bool
    locks_editing: bool
    counts_as_overdue: bool
    counts_as_completed: bool
    allows_handover: bool
    allows_scheduling: bool
    custom_metadata: dict[str, Any] | None = None


class WorkflowTransitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_code: str
    from_state_code: str
    to_state_code: str
    transition_name: str
    required_permission: str | None = None
    requires_reason: bool = False


class PriorityDefinitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    weight: int
    color_code: str
    is_default: bool
    is_active: bool


class ReasonCatalogueItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    code: str
    title: str
    description: str | None = None
    requires_explanation: bool = False
    is_active: bool = True


class SpecimenMappingRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_code: str
    name: str
    description: str


class SchedulingSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    working_days: list[int]
    working_hours_start: str
    working_hours_end: str
    calendar_slot_granularity_minutes: int
    default_schedule_buffer_minutes: int
    daily_job_card_run_time: str
    daily_job_card_grouping_mode: str
    workload_band_low_threshold: int
    workload_band_high_threshold: int
    overdue_grace_hours: int
    reminder_offset_hours: int
    enforce_technician_competencies: bool
    allow_conflict_overrides: bool
    default_job_card_paper_size: str
    suggestion_weights: dict[str, Any]


class SchedulingMetadataOverviewResponse(BaseModel):
    states: list[WorkflowStateResponse]
    transitions: list[WorkflowTransitionResponse]
    priorities: list[PriorityDefinitionResponse]
    reasons: list[ReasonCatalogueItemResponse]
    specimen_mapping_rules: list[SpecimenMappingRuleResponse]
    settings: SchedulingSettingsResponse | None = None
