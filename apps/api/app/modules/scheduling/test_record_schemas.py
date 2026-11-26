"""Pydantic Schemas for Test Record Generation, Version Pinning, and Status Transitions."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# Prevent pytest from collecting this file as tests
__test__ = False


class TestRecordSampleResponse(BaseModel):
    """Specimen mapping association response."""

    __test__ = False
    id: uuid.UUID
    test_record_id: uuid.UUID
    sample_id: uuid.UUID
    sample_number: str | None = None
    specimen_sub_index: int = 1
    contribution_role: str = "PRIMARY"

    model_config = ConfigDict(from_attributes=True)


class TestRecordResponse(BaseModel):
    """Detailed response for a single Test Record with pinned versions."""

    __test__ = False
    id: uuid.UUID
    tenant_id: uuid.UUID
    test_id_number: str
    test_request_item_id: uuid.UUID
    inward_entry_id: uuid.UUID
    inward_number: str | None = None
    request_number: str | None = None
    lab_test_id: uuid.UUID
    test_name: str | None = None
    test_code: str | None = None
    section_id: uuid.UUID
    section_name: str | None = None
    status: str
    priority: str
    is_retest: bool = False
    parent_test_record_id: uuid.UUID | None = None
    retest_reason_id: uuid.UUID | None = None
    specimen_mapping_rule_id: uuid.UUID | None = None

    # Immutable Configuration Pins
    pinned_catalogue_version: int = 1
    pinned_method_id: uuid.UUID | None = None
    pinned_method_revision: str | None = None
    pinned_standard_id: uuid.UUID | None = None
    pinned_standard_revision: str | None = None
    pinned_formula_id: uuid.UUID | None = None
    pinned_formula_version: int | None = None
    pinned_datasheet_template_id: uuid.UUID | None = None
    pinned_datasheet_template_version: int | None = None
    pinned_report_template_id: uuid.UUID | None = None
    pinned_report_template_version: int | None = None

    samples: list[TestRecordSampleResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TestRecordListResponse(BaseModel):
    """Paginated list of Test Records."""

    __test__ = False
    items: list[TestRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class TestRecordGenerateRequest(BaseModel):
    """Request payload to generate Test Records from a confirmed Test Request."""

    __test__ = False
    test_request_id: uuid.UUID
    priority: str | None = None


class TestRecordStatusUpdateRequest(BaseModel):
    """Request payload to advance a Test Record workflow state."""

    __test__ = False
    target_status: str
    reason_id: uuid.UUID | None = None
    remarks: str | None = None


class TestRecordRetestRequest(BaseModel):
    """Request payload to trigger a retest for a failed or rejected test record."""

    __test__ = False
    retest_reason_id: uuid.UUID
    priority: str | None = None
    remarks: str | None = None


class TestStatusHistoryResponse(BaseModel):
    """Audit entry for test record lifecycle status transition."""

    __test__ = False
    id: uuid.UUID
    test_record_id: uuid.UUID
    from_status: str
    to_status: str
    changed_by_user_id: uuid.UUID
    changed_by_name: str | None = None
    reason: str | None = None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)
