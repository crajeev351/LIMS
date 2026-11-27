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
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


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
