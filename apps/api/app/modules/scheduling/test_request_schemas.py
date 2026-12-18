"""Pydantic Schemas for Test Request Management (Spec Section 2).

Enforces Global Rule Block: Zero hardcoded business values.
All statuses, state machines, priorities, reason codes, and templates are validated dynamically.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class TestRequestItemResponse(BaseModel):
    """Line item under a Test Request verified against laboratory tests."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    test_request_id: uuid.UUID
    inward_item_id: uuid.UUID
    sample_id: uuid.UUID
    sample_number: str | None = None
    sample_name: str | None = None
    inward_requested_test_id: uuid.UUID | None = None
    lab_test_id: uuid.UUID
    test_name: str | None = None
    test_code: str | None = None
    test_method_id: uuid.UUID | None = None
    test_method_name: str | None = None
    test_standard_id: uuid.UUID | None = None
    test_standard_code: str | None = None
    confirmed_section_id: uuid.UUID
    confirmed_section_name: str | None = None
    is_confirmed: bool
    is_sample_suitable: bool
    quantity_confirmed: Decimal
    created_at: datetime
    updated_at: datetime


class TestRequestResponse(BaseModel):
    """Test Request Header response with nested verification items."""

    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    inward_entry_id: uuid.UUID
    inward_number: str | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    customer_code: str | None = None
    request_number: str
    status: str
    verification_notes: str | None = None
    verified_by_user_id: uuid.UUID | None = None
    verified_by_name: str | None = None
    verified_at: datetime | None = None
    rejection_reason_id: uuid.UUID | None = None
    rejection_reason_name: str | None = None
    rejection_remarks: str | None = None
    hold_reason_id: uuid.UUID | None = None
    hold_reason_name: str | None = None
    hold_remarks: str | None = None
    required_completion_date: date | None = None
    amendment_count: int
    items: list[TestRequestItemResponse] = Field(default_factory=list)
    scheduled_items_count: int = 0
    completed_items_count: int = 0
    job_card_numbers: list[str] = Field(default_factory=list)
    job_card_ids: list[uuid.UUID] = Field(default_factory=list)
    latest_job_card_status: str | None = None
    execution_stage: str = "UNSCHEDULED"
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def total_items_count(self) -> int:
        return len(self.items)

    @computed_field
    @property
    def confirmed_items_count(self) -> int:
        return sum(1 for it in self.items if it.is_confirmed)

    @computed_field
    @property
    def is_fully_scheduled(self) -> bool:
        return (
            self.confirmed_items_count > 0
            and self.scheduled_items_count >= self.confirmed_items_count
        )

    @computed_field
    @property
    def is_completed(self) -> bool:
        return (
            self.confirmed_items_count > 0
            and self.completed_items_count >= self.confirmed_items_count
        )


class TestRequestListResponse(BaseModel):
    """Paginated list of test requests."""

    __test__ = False
    items: list[TestRequestResponse]
    total: int
    page: int
    size: int
    pages: int


class TestRequestVerifyItemPayload(BaseModel):
    """Item verification payload for section allocation and sample suitability."""

    __test__ = False
    item_id: uuid.UUID
    lab_test_id: uuid.UUID | None = None
    confirmed_section_id: uuid.UUID | None = None
    is_sample_suitable: bool = True
    quantity_confirmed: Decimal = Decimal("1.00")
    test_method_id: uuid.UUID | None = None
    test_standard_id: uuid.UUID | None = None


class TestRequestVerifyRequest(BaseModel):
    """Verification submission transitioning request towards review/confirmation."""

    __test__ = False
    items: list[TestRequestVerifyItemPayload]
    verification_notes: str | None = None


class TestRequestConfirmRequest(BaseModel):
    """Confirmation submission for verified test request items."""

    __test__ = False
    item_ids_to_confirm: list[uuid.UUID] | None = None
    confirmed_item_ids: list[uuid.UUID] | None = None
    confirmation_notes: str | None = None


class TestRequestHoldRequest(BaseModel):
    """Placing test request on hold with mandatory reason catalogue reference."""

    __test__ = False
    hold_reason_id: uuid.UUID
    hold_remarks: str


class TestRequestRejectRequest(BaseModel):
    """Rejecting test request with mandatory reason catalogue reference."""

    __test__ = False
    rejection_reason_id: uuid.UUID
    rejection_remarks: str


class TestRequestAmendItemPayload(BaseModel):
    """Payload to add a new test item during controlled amendment."""

    __test__ = False
    inward_item_id: uuid.UUID
    sample_id: uuid.UUID
    lab_test_id: uuid.UUID
    confirmed_section_id: uuid.UUID
    test_method_id: uuid.UUID | None = None
    test_standard_id: uuid.UUID | None = None
    quantity_confirmed: Decimal = Decimal("1.00")


class TestRequestAmendRequest(BaseModel):
    """Controlled amendment tracking per ISO 17025 Cl 7.1."""

    __test__ = False
    amendment_reason_id: uuid.UUID
    amendment_remarks: str
    client_confirmation: bool = False
    client_contact_name: str | None = None
    revised_required_date: date | None = None
    items_to_add: list[TestRequestAmendItemPayload] | None = None
    item_ids_to_remove: list[uuid.UUID] | None = None


class TestRequestDispatchRequest(BaseModel):
    """Streamlined 1-click Admin workflow: Verify, Confirm, Schedule, Handover, and Generate Job Card."""

    __test__ = False
    technician_id: uuid.UUID = Field(..., description="Assigned analyst / technician user ID")
    scheduled_date: date | None = Field(
        None, description="Target test execution date (defaults to today if omitted)"
    )
    start_time: str | None = Field(
        default=None, description="Optional slot start HH:MM (auto-computed if omitted)"
    )
    end_time: str | None = Field(
        default=None, description="Optional slot end HH:MM (auto-computed if omitted)"
    )
    equipment_id: uuid.UUID | None = Field(None, description="Optional assigned instrument ID")
    priority: str | None = Field(
        None, description="Optional priority override (NORMAL, URGENT, EXPRESS)"
    )
    remarks: str | None = Field(None, description="Optional special instructions for technician")
    override_conflicts: bool = Field(
        True, description="Allow quick dispatch even if minor slot overlaps exist"
    )
    auto_handover: bool = Field(
        True, description="Automatically create and confirm sample custody handover to technician"
    )


class TestRequestDispatchResponse(BaseModel):
    """Summary of atomic Test Request verification, confirmation, scheduling, and job card creation."""

    __test__ = False
    test_request: TestRequestResponse
    test_records_count: int
    test_record_ids: list[uuid.UUID] = Field(default_factory=list)
    test_id_numbers: list[str] = Field(default_factory=list)
    schedules_count: int
    job_cards_count: int
    job_card_ids: list[uuid.UUID] = Field(default_factory=list)
    job_card_numbers: list[str] = Field(default_factory=list)
    handovers_created: int = 0
