"""Pydantic schemas for Module 7 Part L7.5: Datasheet Submission, Versioning, Review Queue & Retests.

Compliance:
- Immutable snapshot archiving across versions (ISO 17025)
- Module 8 Review Queue service interface
- Return-for-correction and reopen lifecycle transitions
- Traceable non-conformance retest initiation
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class ReviewStage(StrEnum):
    """Review stage for Module 8 queue filtering."""

    TECHNICAL_REVIEW = "TECHNICAL_REVIEW"
    QUALITY_VERIFICATION = "QUALITY_VERIFICATION"


class TechnicalReviewDecision(StrEnum):
    """Decision options for Technical Review (Module 8 L8.2)."""

    APPROVE = "APPROVE"
    RETURN_FOR_CORRECTION = "RETURN_FOR_CORRECTION"
    REQUEST_CLARIFICATION = "REQUEST_CLARIFICATION"


class TechnicalReviewDecisionRequest(BaseModel):
    """Payload for technical review decision endpoint."""

    decision: TechnicalReviewDecision = Field(
        ..., description="Review decision: APPROVE, RETURN_FOR_CORRECTION, or REQUEST_CLARIFICATION"
    )
    reason_id: uuid.UUID | None = Field(
        None,
        description="Reason catalogue identifier (required for RETURN_FOR_CORRECTION if standard reason not used)",
    )
    remarks: str | None = Field(
        None,
        max_length=1000,
        description="Comments or feedback for the technician or audit trail",
    )


class TechnicalReviewDecisionResponse(BaseModel):
    """Outcome payload for technical review decision."""

    datasheet_id: uuid.UUID
    decision: TechnicalReviewDecision
    status: str
    version: int
    is_locked: bool
    action_by_user_id: uuid.UUID
    action_timestamp: datetime
    remarks: str | None = None


class DatasheetSubmitRequest(BaseModel):
    """Payload to submit completed datasheet for technical review."""

    remarks: str | None = Field(None, description="Optional technician submission comments")
    auto_validate: bool = Field(
        False,
        description="If true, automatically calculate linked formula and run validation checks before locking/submitting",
    )


class DatasheetReturnRequest(BaseModel):
    """Payload for reviewer to return datasheet for correction."""

    reason_id: uuid.UUID | None = Field(
        None,
        description="Optional Reason catalogue identifier justifying the return (defaults to active RETURN reason)",
    )
    remarks: str = Field(
        ..., min_length=3, description="Specific feedback or instructions for corrections"
    )


class DatasheetApproveRequest(BaseModel):
    """Payload for Technical Manager / Supervisor to approve and forward datasheet to Lab Admin."""

    remarks: str | None = Field(
        None,
        max_length=1000,
        description="Optional manager verification / sign-off remarks",
    )


class DatasheetReopenRequest(BaseModel):
    """Payload for authorized supervisor to reopen approved/submitted datasheet."""

    reason_id: uuid.UUID = Field(
        ..., description="Reason catalogue identifier justifying reopening"
    )
    remarks: str = Field(..., min_length=3, description="Detailed justification for reopening")


class RetestInitiationRequest(BaseModel):
    """Payload to initiate an observation repeat or full test retest."""

    retest_type: str = Field(
        "FULL_TEST_REPEAT", description="OBSERVATION_REPEAT or FULL_TEST_REPEAT"
    )
    reason_id: uuid.UUID = Field(..., description="Reason catalogue identifier for the retest")
    justification: str = Field(
        ..., min_length=5, description="Technical rationale for non-conformance retest"
    )


class DatasheetRecordVersionResponse(BaseModel):
    """Immutable revision snapshot representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    datasheet_record_id: uuid.UUID
    version_number: int
    field_values_snapshot: list[dict[str, Any]]
    observations_snapshot: list[dict[str, Any]]
    calculations_snapshot: dict[str, Any] | None = None
    validation_snapshot: dict[str, Any] | None = None
    submitted_by_user_id: uuid.UUID
    submitted_at: datetime
    submission_remarks: str | None = None


class DatasheetSubmissionHistoryResponse(BaseModel):
    """Append-only audit trail row documenting lifecycle transition."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action: str
    from_status: str
    to_status: str
    action_by_user_id: uuid.UUID
    action_by_email: str | None = None
    action_timestamp: datetime
    reason_id: uuid.UUID | None = None
    reason_title: str | None = None
    remarks: str | None = None


class ReviewQueueItemResponse(BaseModel):
    """Submitted, returned, or approved datasheet in Technical Review & Lab Admin Ready-for-Report Queue."""

    datasheet_id: uuid.UUID
    test_record_id: uuid.UUID
    test_id_number: str
    template_name: str
    version_number: int
    status: str
    submitted_by_user_id: uuid.UUID
    submitted_by_email: str | None = None
    submitted_at: datetime
    requires_supervisor_approval: bool = False
    test_name: str | None = None
    test_code: str | None = None
    sample_reference: str | None = None
    customer_name: str | None = None
    technician_name: str | None = None
    formula_name: str | None = None
    formula_expression: str | None = None
    calculated_result: str | None = None
    calculated_unit: str | None = None
    field_values_summary: list[dict[str, Any]] = Field(default_factory=list)
    observations_count: int = 0
    return_remarks: str | None = None
    approval_remarks: str | None = None
    approved_at: datetime | None = None
    stage: ReviewStage | None = None
    job_card_id: uuid.UUID | None = None
    job_card_number: str | None = None
    existing_report_id: uuid.UUID | None = None
    existing_report_number: str | None = None


class ReviewQueueResponse(BaseModel):
    """Paginated review queue contract for Module 8 integration."""

    items: list[ReviewQueueItemResponse] = Field(default_factory=list)
    total_count: int
    page: int
    page_size: int


class ReviewDatasheetDetailResponse(BaseModel):
    """Full manager/admin datasheet inspection payload with parameter definitions, entered values, formula outputs, and audit timeline."""

    datasheet_id: uuid.UUID
    test_record_id: uuid.UUID
    execution_id: uuid.UUID
    test_id_number: str
    test_name: str | None = None
    test_code: str | None = None
    sample_reference: str | None = None
    customer_name: str | None = None
    status: str
    version: int
    is_locked: bool
    template_name: str
    formula_code: str | None = None
    formula_name: str | None = None
    formula_expression: str | None = None
    output_unit_symbol: str | None = None
    calculated_result: str | None = None
    parameters: list[dict[str, Any]] = Field(default_factory=list)
    field_values: list[dict[str, Any]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    submission_history: list[DatasheetSubmissionHistoryResponse] = Field(default_factory=list)
    submitted_at: datetime | None = None
    approved_at: datetime | None = None


class RetestInitiationResponse(BaseModel):
    """Retest assignment outcome linking parent and child test records."""

    retest_record_id: uuid.UUID
    original_test_record_id: uuid.UUID
    new_test_record_id: uuid.UUID
    new_test_id_number: str
    retest_type: str
    status: str
    initiated_at: datetime


class QualityVerificationRequest(BaseModel):
    """Payload for Quality Manager verification of a datasheet.

    Quality Manager verifies the technical review outcome and approves
    the datasheet for test report generation.
    """

    remarks: str | None = Field(
        None,
        max_length=1000,
        description="Quality Manager verification comments and sign-off remarks",
    )


class QualityVerificationResponse(BaseModel):
    """Outcome payload for Quality Manager verification."""

    datasheet_id: uuid.UUID
    status: str  # QUALITY_VERIFIED
    version: int
    is_locked: bool
    action_by_user_id: uuid.UUID
    action_timestamp: datetime
    entity_type: str = Field(
        default="TEST_REPORT", description="Entity type for FormulaApproval record"
    )
    remarks: str | None = None


class TestReportApprovalResponse(BaseModel):
    """Response payload for test report approval status."""

    model_config = ConfigDict(from_attributes=True)

    datasheet_id: uuid.UUID
    test_record_id: uuid.UUID
    status: str  # QUALITY_VERIFIED
    approved_at: datetime | None = None
    approved_by_user_id: uuid.UUID | None = None
    test_report_ready: bool = True


# ============================================================================
# L8.4 Datasheet Version Comparison Schemas
# ============================================================================


class FieldDiff(BaseModel):
    """Represents a difference in a single field between two versions."""

    field_path: str = Field(
        ..., description="Dot-notation path to the field (e.g., 'field_values.0.numeric_value')"
    )
    field_name: str = Field(..., description="Human-readable field name")
    version_a_value: Any = Field(None, description="Value in version A")
    version_b_value: Any = Field(None, description="Value in version B")
    diff_type: str = Field(..., description="Type of difference: ADDED, REMOVED, MODIFIED")
    severity: str = Field(default="INFO", description="Severity: INFO, WARNING, CRITICAL")


class VersionFieldValuesDiff(BaseModel):
    """Diff for field values snapshot between two versions."""

    added: list[FieldDiff] = Field(default_factory=list)
    removed: list[FieldDiff] = Field(default_factory=list)
    modified: list[FieldDiff] = Field(default_factory=list)


class VersionObservationsDiff(BaseModel):
    """Diff for observations snapshot between two versions."""

    added: list[FieldDiff] = Field(default_factory=list)
    removed: list[FieldDiff] = Field(default_factory=list)
    modified: list[FieldDiff] = Field(default_factory=list)


class VersionCalculationsDiff(BaseModel):
    """Diff for calculations snapshot between two versions."""

    added: list[FieldDiff] = Field(default_factory=list)
    removed: list[FieldDiff] = Field(default_factory=list)
    modified: list[FieldDiff] = Field(default_factory=list)


class VersionValidationDiff(BaseModel):
    """Diff for validation snapshot between two versions."""

    added: list[FieldDiff] = Field(default_factory=list)
    removed: list[FieldDiff] = Field(default_factory=list)
    modified: list[FieldDiff] = Field(default_factory=list)


class VersionDiffResponse(BaseModel):
    """Complete structured diff between two datasheet versions.

    Compares field_values_snapshot, observations_snapshot,
    calculations_snapshot, and validation_snapshot.
    """

    datasheet_id: uuid.UUID
    version_a: int = Field(..., description="First version number (older)")
    version_b: int = Field(..., description="Second version number (newer)")
    version_a_timestamp: datetime
    version_b_timestamp: datetime
    version_a_submitted_by: uuid.UUID
    version_b_submitted_by: uuid.UUID

    field_values_diff: VersionFieldValuesDiff = Field(default_factory=VersionFieldValuesDiff)
    observations_diff: VersionObservationsDiff = Field(default_factory=VersionObservationsDiff)
    calculations_diff: VersionCalculationsDiff = Field(default_factory=VersionCalculationsDiff)
    validation_diff: VersionValidationDiff = Field(default_factory=VersionValidationDiff)

    summary: dict[str, int] = Field(
        default_factory=dict,
        description="Summary counts: total_changes, field_values_changes, observations_changes, calculations_changes, validation_changes",
    )
