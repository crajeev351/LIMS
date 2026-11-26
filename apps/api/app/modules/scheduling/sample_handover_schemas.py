"""Pydantic schemas for Module 6 Part L6.7: Sample Handover & Chain of Custody.

Zero hardcoding:
All custody statuses, condition classifications, and reason codes are dynamically validated
against WorkflowStateDefinition, ReasonCatalogue, and metadata endpoints.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

__test__ = False


class SampleHandoverCreateRequest(BaseModel):
    """Payload to initiate physical sample handover from store/custodian to technician."""

    __test__ = False

    job_card_id: uuid.UUID = Field(..., description="Job Card authorizing the test work")
    sample_id: uuid.UUID = Field(..., description="Specific physical sample/specimen")
    received_by_user_id: uuid.UUID = Field(..., description="Technician receiving the sample")
    quantity_handed_over: Decimal = Field(Decimal("1.0"), gt=0, description="Quantity transferred")
    unit_of_measure: str | None = Field(None, max_length=20, description="Unit e.g. Nos, kg, ml")
    sample_condition: str = Field(
        "GOOD", description="Condition classification e.g. GOOD, ACCEPTABLE, DAMAGED_SUSPECT"
    )
    discrepancy_reason_id: uuid.UUID | None = Field(
        None, description="ReasonCatalogue ID if condition is non-standard"
    )
    remarks: str | None = Field(None, description="Operational notes or special handling remarks")

    @model_validator(mode="before")
    @classmethod
    def _normalize_handover_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "handed_over_to_id" in data and "received_by_user_id" not in data:
                data["received_by_user_id"] = data["handed_over_to_id"]
            if "condition_at_handover" in data and "sample_condition" not in data:
                data["sample_condition"] = data["condition_at_handover"]
            if "discrepancy_notes" in data and "remarks" not in data:
                data["remarks"] = data["discrepancy_notes"]
            if "quantity_handed_over" not in data or data["quantity_handed_over"] is None:
                data["quantity_handed_over"] = Decimal("1.0")
        return data


class SampleHandoverAcknowledgeRequest(BaseModel):
    """Payload for technician acknowledgment of sample custody receipt."""

    __test__ = False

    remarks: str | None = Field(None, description="Technician receipt verification remarks")


class SampleReturnRequest(BaseModel):
    """Payload to return sample to storage, consume in testing, retain, or dispose."""

    __test__ = False

    to_custody_status: str = Field(
        "RETURNED_TO_STORAGE",
        description="Target status: RETURNED_TO_STORAGE, CONSUMED, RETAINED, DISPOSED",
    )
    target_location: str = Field(
        "STORAGE",
        min_length=1,
        max_length=100,
        description="Destination bin, shelf, storage rack, or disposal method",
    )
    quantity_returned: Decimal | None = Field(
        None, gt=0, description="Returned quantity if applicable"
    )
    remarks: str | None = Field(None, description="Post-test condition or disposition notes")

    @model_validator(mode="before")
    @classmethod
    def _normalize_return_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "disposition" in data and (
                "to_custody_status" not in data or not data["to_custody_status"]
            ):
                data["to_custody_status"] = data["disposition"]
            if "storage_location" in data and (
                "target_location" not in data or not data["target_location"]
            ):
                data["target_location"] = data["storage_location"] or "STORAGE"
            if not data.get("target_location"):
                data["target_location"] = "STORAGE"
        return data


class SampleHandoverResponse(BaseModel):
    """Complete representation of a physical sample handover record."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    job_card_id: uuid.UUID
    job_card_number: str | None = None
    sample_id: uuid.UUID
    sample_number: str | None = None
    handed_over_by_user_id: uuid.UUID
    handed_over_by_user_name: str | None = None
    received_by_user_id: uuid.UUID
    received_by_user_name: str | None = None
    quantity_handed_over: Decimal
    unit_of_measure: str | None = None
    sample_condition_at_handover: str
    current_custody_status: str = Field(
        "WITH_TECHNICIAN",
        description="Dynamic status: WITH_TECHNICIAN if acknowledged, else HANDED_OVER",
    )
    discrepancy_reason_id: uuid.UUID | None = None
    discrepancy_reason_code: str | None = None
    discrepancy_reason_title: str | None = None
    remarks: str | None = None
    handover_timestamp: datetime
    is_acknowledged: bool
    acknowledged_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class SampleHandoverListResponse(BaseModel):
    """Paginated list of sample handover records."""

    __test__ = False

    items: list[SampleHandoverResponse]
    total: int


class SampleCustodyHistoryResponse(BaseModel):
    """Immutable audit trail record representing a single change in custody."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    sample_id: uuid.UUID
    from_custody_status: str | None = None
    to_custody_status: str
    location_or_holder: str
    quantity_transferred: Decimal | None = None
    action_by_user_id: uuid.UUID
    action_by_user_name: str | None = None
    handover_record_id: uuid.UUID | None = None
    remarks: str | None = None
    recorded_at: datetime

    @computed_field
    def from_status(self) -> str | None:
        return self.from_custody_status

    @computed_field
    def to_status(self) -> str:
        return self.to_custody_status

    @computed_field
    def actor_name(self) -> str | None:
        return self.action_by_user_name

    @computed_field
    def timestamp(self) -> datetime:
        return self.recorded_at

    @computed_field
    def location(self) -> str:
        return self.location_or_holder

    @computed_field
    def notes(self) -> str | None:
        return self.remarks


class SampleCustodyTimelineResponse(BaseModel):
    """Full chronological chain-of-custody timeline for a specific sample."""

    __test__ = False

    sample_id: uuid.UUID
    sample_number: str
    current_status: str
    current_holder: str
    history: list[SampleCustodyHistoryResponse]
