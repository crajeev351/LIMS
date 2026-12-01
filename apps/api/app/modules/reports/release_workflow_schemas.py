"""Pydantic schemas for L8.9 Report Final Approval & Release Workflow API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WorkflowStateOption(BaseModel):
    """Dynamic workflow state definition for TEST_REPORT."""

    state_code: str
    display_name: str
    display_order: int
    color_code: str
    is_terminal: bool
    locks_editing: bool


class RejectionReasonOption(BaseModel):
    """Reason catalogue item for report rejections."""

    id: uuid.UUID | None = None
    code: str
    title: str
    description: str | None = None
    requires_explanation: bool


class ReleaseChecklistItem(BaseModel):
    """Configurable verification checklist item required prior to final release."""

    code: str
    label: str
    is_required: bool


class ReportReleaseSegregationPolicy(BaseModel):
    """Tenant-configurable segregation of duties and release gate rules."""

    require_releaser_distinct_from_generator: bool = True
    require_releaser_distinct_from_signatory: bool = True
    require_cryptographic_verification_before_release: bool = True
    require_quality_invariants_before_release: bool = True
    allow_direct_release_from_signed: bool = True


class UpdateReleasePolicyRequest(BaseModel):
    """Update tenant-level report release segregation & verification policy."""

    require_releaser_distinct_from_generator: bool | None = None
    require_releaser_distinct_from_signatory: bool | None = None
    require_cryptographic_verification_before_release: bool | None = None
    require_quality_invariants_before_release: bool | None = None
    allow_direct_release_from_signed: bool | None = None
    change_reason: str | None = Field(default=None, max_length=500)


class ReleaseWorkflowMetadataResponse(BaseModel):
    """Dynamic L8.9 workflow metadata served from DB definitions & seeds."""

    workflow_states: list[WorkflowStateOption]
    rejection_reasons: list[RejectionReasonOption]
    release_checklist_items: list[ReleaseChecklistItem]
    segregation_policy: ReportReleaseSegregationPolicy


class ReleaseQueueItemResponse(BaseModel):
    """Approval queue item for a test report and its active version."""

    report_id: uuid.UUID
    current_version_id: uuid.UUID | None = None
    current_version_number: int | None = None
    ulr_number: str
    report_number: str
    job_card_id: uuid.UUID
    job_card_number: str | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    status: str
    quality_invariants_validated: bool = False
    verification_status: str = "UNSIGNED"
    signatory_name: str | None = None
    generated_at: datetime | None = None
    submitted_for_signatory_at: datetime | None = None
    signed_at: datetime | None = None
    submitted_for_release_at: datetime | None = None
    released_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    withdrawn_at: datetime | None = None
    withdrawal_reason: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ReleaseQueueListResponse(BaseModel):
    """Paginated/filtered report approval & release queue."""

    items: list[ReleaseQueueItemResponse]
    total: int
    status_counts: dict[str, int]


class SubmitForSignatoryRequest(BaseModel):
    """Submit a DRAFT report to the Authorized Signatory queue."""

    signatory_id: uuid.UUID | None = Field(default=None)
    remarks: str | None = Field(default=None, max_length=1000)


class SubmitForReleaseRequest(BaseModel):
    """Submit a SIGNED report to the Final Release Approval queue."""

    remarks: str | None = Field(default=None, max_length=1000)


class ApproveAndReleaseReportRequest(BaseModel):
    """Final release approval payload with checklist confirmation and remarks."""

    release_remarks: str | None = Field(default=None, max_length=1000)
    checklist_confirmations: dict[str, bool] = Field(default_factory=dict)


class RejectReportRequest(BaseModel):
    """Reject a report prior to release with catalogue reason or explicit justification."""

    reason_id: uuid.UUID | None = Field(default=None)
    reason_code: str | None = Field(default=None, max_length=100)
    reason_text: str | None = Field(default=None, max_length=1000)


class WithdrawReportRequest(BaseModel):
    """Recall / withdraw a released report while preserving immutable audit trail."""

    withdrawal_reason: str = Field(..., min_length=5, max_length=1000)


class ReportWorkflowTransitionResponse(BaseModel):
    """Outcome of a report workflow stage transition."""

    report_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    ulr_number: str
    report_number: str
    status: str
    is_locked: bool
    verification_status: str | None = None
    action_by_user_id: uuid.UUID
    action_at: datetime
    remarks: str | None = None


class WorkflowAuditEventItem(BaseModel):
    """Single chronological audit trail event in report workflow history."""

    id: uuid.UUID
    entity_type: str
    action: str
    changed_by_user_id: uuid.UUID | None = None
    actor_email: str | None = None
    change_reason: str | None = None
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    created_at: datetime


class ReportWorkflowHistoryResponse(BaseModel):
    """Complete approval, signing, release, rejection, and withdrawal history."""

    report_id: uuid.UUID
    ulr_number: str
    report_number: str
    status: str
    versions_count: int
    audit_events: list[WorkflowAuditEventItem]
