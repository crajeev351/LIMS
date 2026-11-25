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


class DatasheetReturnRequest(BaseModel):
    """Payload for reviewer to return datasheet for correction."""

    reason_id: uuid.UUID = Field(
        ..., description="Reason catalogue identifier justifying the return"
    )
    remarks: str = Field(
        ..., min_length=3, description="Specific feedback or instructions for corrections"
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
    """Individual submitted datasheet awaiting Module 8 Technical Review."""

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


class ReviewQueueResponse(BaseModel):
    """Paginated review queue contract for Module 8 integration."""

    items: list[ReviewQueueItemResponse] = Field(default_factory=list)
    total_count: int
    page: int
    page_size: int


class RetestInitiationResponse(BaseModel):
    """Retest assignment outcome linking parent and child test records."""

    retest_record_id: uuid.UUID
    original_test_record_id: uuid.UUID
    new_test_record_id: uuid.UUID
    new_test_id_number: str
    retest_type: str
    status: str
    initiated_at: datetime
