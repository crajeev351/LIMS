"""Pydantic v2 Request & Response Schemas for Material Inward & Sample Governance."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# =========================================================================
# Metadata & Master Lookups
# =========================================================================
class DeliveryModeResponse(BaseModel):
    """Dynamic Delivery Mode lookup response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    requires_courier_details: bool
    description: str | None = None
    is_active: bool


class MaterialCategoryResponse(BaseModel):
    """Dynamic Material Category lookup response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    description: str | None = None
    is_active: bool


class InwardStatusResponse(BaseModel):
    """Dynamic Inward Status lookup response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    badge_color: str
    is_terminal: bool
    sort_order: int
    description: str | None = None


class SampleOperationalStatusResponse(BaseModel):
    """Dynamic Sample Operational Status lookup response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    badge_color: str
    sort_order: int
    description: str | None = None


class RejectionReasonResponse(BaseModel):
    """Dynamic Rejection Reason lookup response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    severity: str
    description: str | None = None
    is_active: bool


# =========================================================================
# Tier 4: Requested Tests
# =========================================================================
class InwardRequestedTestCreate(BaseModel):
    """Creation payload for a test parameter requested on a physical sample."""

    lab_test_id: uuid.UUID = Field(..., description="UUID of LaboratoryEnabledTest catalogue entry")
    test_standard_id: uuid.UUID | None = Field(default=None, description="Optional bound standard")
    test_method_id: uuid.UUID | None = Field(default=None, description="Optional bound method")
    priority: str = Field(default="REGULAR", description="REGULAR, URGENT, TAT_CRITICAL")
    assigned_section_id: uuid.UUID | None = Field(
        default=None, description="Optional section assignment"
    )
    quoted_price: Decimal = Field(
        default=Decimal("0.00"), description="Contractual or catalogue price snapshot"
    )


class InwardRequestedTestResponse(BaseModel):
    """Serialized requested test details."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sample_id: uuid.UUID
    lab_test_id: uuid.UUID
    test_name: str | None = None
    test_code: str | None = None
    test_standard_id: uuid.UUID | None = None
    test_method_id: uuid.UUID | None = None
    status: str
    priority: str
    quoted_price: Decimal
    assigned_section_id: uuid.UUID | None = None
    created_at: datetime


# =========================================================================
# Tier 3: Physical Samples & Identifiers
# =========================================================================
class SampleIdentifierResponse(BaseModel):
    """Opaque barcode / QR token details."""

    model_config = ConfigDict(from_attributes=True)

    qr_token: str
    barcode_value: str
    label_type: str


class SampleCreate(BaseModel):
    """Creation payload for a physical sample broken down from a material line item."""

    sample_sub_index: int = Field(default=1, ge=1, description="1-based index within the item")
    sample_description: str | None = Field(default=None, max_length=255)
    storage_location_id: uuid.UUID | None = Field(default=None)
    retention_period_days: int = Field(default=30, ge=0)
    requested_tests: list[InwardRequestedTestCreate] = Field(default_factory=list)


class SampleResponse(BaseModel):
    """Serialized physical sample entity."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    inward_entry_id: uuid.UUID
    inward_item_id: uuid.UUID
    sample_number: str
    sample_sub_index: int
    storage_location_id: uuid.UUID | None = None
    operational_status: str
    retention_period_days: int
    retention_expiry_date: date | None = None
    is_acceptance_approved: bool
    rejection_reason_id: uuid.UUID | None = None
    rejection_remarks: str | None = None
    identifier: SampleIdentifierResponse | None = None
    requested_tests: list[InwardRequestedTestResponse] = Field(default_factory=list)
    created_at: datetime


# =========================================================================
# Tier 2: Inward Material Items
# =========================================================================
class InwardItemCreate(BaseModel):
    """Creation payload for a material line item within an inward consignment."""

    item_index: int = Field(default=1, ge=1, description="1-based index within inward entry")
    material_category_id: uuid.UUID | None = Field(default=None)
    sample_name: str = Field(..., min_length=2, max_length=255, description="Material/Sample name")
    grade_or_specification: str | None = Field(default=None, max_length=150)
    batch_number: str | None = Field(default=None, max_length=100)
    lot_number: str | None = Field(default=None, max_length=100)
    heat_number: str | None = Field(default=None, max_length=100)
    sampling_date: datetime | None = Field(default=None)
    sampling_location: str | None = Field(default=None, max_length=255)
    sampled_by: str | None = Field(default=None, max_length=150)
    quantity: Decimal = Field(default=Decimal("1.000"), ge=Decimal("0.001"))
    unit_id: uuid.UUID | None = Field(default=None)
    samples: list[SampleCreate] = Field(
        default_factory=list,
        description="Physical specimens breakdown. If empty, 1 sample is created by default.",
    )


class InwardItemResponse(BaseModel):
    """Serialized material item line."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    inward_entry_id: uuid.UUID
    item_index: int
    material_category_id: uuid.UUID | None = None
    material_category_name: str | None = None
    sample_name: str
    grade_or_specification: str | None = None
    batch_number: str | None = None
    lot_number: str | None = None
    heat_number: str | None = None
    sampling_date: datetime | None = None
    sampling_location: str | None = None
    sampled_by: str | None = None
    quantity: Decimal
    unit_id: uuid.UUID | None = None
    samples: list[SampleResponse] = Field(default_factory=list)
    created_at: datetime


# =========================================================================
# Tier 1: Inward Consignment Entry
# =========================================================================
class InwardEntryCreateRequest(BaseModel):
    """Master request payload to record a multi-line material inward consignment."""

    customer_id: uuid.UUID = Field(..., description="Associated customer entity")
    customer_contact_id: uuid.UUID | None = Field(default=None)
    received_date: datetime | None = Field(
        default=None, description="Defaults to current UTC timestamp"
    )
    delivery_mode: str = Field(default="HAND_DELIVERY", max_length=50)
    courier_name: str | None = Field(default=None, max_length=150)
    tracking_number: str | None = Field(default=None, max_length=100)
    carrier_vehicle_no: str | None = Field(default=None, max_length=50)
    customer_ref_number: str | None = Field(default=None, max_length=100)
    customer_ref_date: date | None = Field(default=None)
    sample_condition_on_receipt: str | None = Field(default=None, max_length=100)
    temperature_celsius: Decimal | None = Field(default=None)
    seal_intact: bool = Field(default=True)
    special_instructions: str | None = Field(default=None)
    status: str = Field(default="RECEIVED", description="Initial status: DRAFT or RECEIVED")
    override_credit_limit: bool = False
    credit_override_reason: str | None = Field(default=None, max_length=500)
    items: list[InwardItemCreate] = Field(
        ..., min_length=1, description="At least one material item is required"
    )


class InwardStatusHistoryResponse(BaseModel):
    """Audit record for inward state transition."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    previous_status: str
    new_status: str
    changed_by_id: uuid.UUID | None = None
    reason: str | None = None
    created_at: datetime


class InwardEntryResponse(BaseModel):
    """Comprehensive serialized inward consignment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    inward_number: str
    customer_id: uuid.UUID
    customer_name: str | None = None
    customer_code: str | None = None
    customer_contact_id: uuid.UUID | None = None
    received_date: datetime
    received_by_id: uuid.UUID
    delivery_mode: str
    courier_name: str | None = None
    tracking_number: str | None = None
    carrier_vehicle_no: str | None = None
    customer_ref_number: str | None = None
    customer_ref_date: date | None = None
    sample_condition_on_receipt: str | None = None
    temperature_celsius: Decimal | None = None
    seal_intact: bool
    special_instructions: str | None = None
    status: str
    total_items_count: int
    total_samples_count: int
    is_downstream_locked: bool
    credit_warning: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    items: list[InwardItemResponse] = Field(default_factory=list)
    status_history: list[InwardStatusHistoryResponse] = Field(default_factory=list)


class InwardEntryListItem(BaseModel):
    """Compact summary item for inward register and list views."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    inward_number: str
    customer_id: uuid.UUID
    customer_name: str | None = None
    customer_code: str | None = None
    received_date: datetime
    delivery_mode: str
    status: str
    total_items_count: int
    total_samples_count: int
    is_downstream_locked: bool
    customer_ref_number: str | None = None
    created_at: datetime


class InwardEntryListResponse(BaseModel):
    """Paginated inward consignment register response."""

    items: list[InwardEntryListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class InwardStatusTransitionRequest(BaseModel):
    """Payload to trigger an inward consignment lifecycle state transition."""

    new_status: str = Field(..., max_length=50, description="Target InwardStatusMaster code")
    reason: str | None = Field(
        default=None, max_length=500, description="Audit justification for transition"
    )


class SampleOperationalStatusTransitionRequest(BaseModel):
    """Payload to transition the physical custody/operational state of an individual sample."""

    new_status: str = Field(
        ..., max_length=50, description="Target SampleOperationalStatusMaster code"
    )
    reason: str | None = Field(default=None, max_length=500, description="Audit justification")


# =========================================================================
# Part 5.6: Quality Acceptance & Rejection Protocols
# =========================================================================
class SampleRejectionDetail(BaseModel):
    """Specification of rejection for an individual specimen container."""

    sample_id: uuid.UUID
    rejection_reason_id: uuid.UUID
    rejection_remarks: str | None = Field(default=None, max_length=500)


class InwardAcceptanceDecisionRequest(BaseModel):
    """Formal quality review decision protocol on an inward consignment."""

    decision: str = Field(..., description="ACCEPTED, PARTIALLY_ACCEPTED, or REJECTED")
    remarks: str | None = Field(default=None, max_length=1000)
    override_credit_limit: bool = False
    credit_override_reason: str | None = Field(default=None, max_length=500)
    rejections: list[SampleRejectionDetail] = Field(
        default_factory=list,
        description="Mandatory for REJECTED or PARTIALLY_ACCEPTED decisions",
    )


class InwardAcceptanceRecordResponse(BaseModel):
    """Serialized quality acceptance review record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    inward_entry_id: uuid.UUID
    reviewed_by_id: uuid.UUID
    decision: str
    decision_date: datetime
    remarks: str | None = None
    discrepancy_details: dict | None = None
    acceptance_protocol_version: str
    credit_warning: str | None = None
    created_at: datetime


class SampleAttachmentResponse(BaseModel):
    """Serialized photographic evidence or delivery documentation attachment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    inward_entry_id: uuid.UUID
    sample_id: uuid.UUID | None = None
    file_name: str
    file_key: str
    file_size_bytes: int
    mime_type: str
    attachment_category: str
    uploaded_by_id: uuid.UUID | None = None
    created_at: datetime


# =========================================================================
# Part 5.7: Barcode & Label Generation Schemas
# =========================================================================
class LabelFormatResponse(BaseModel):
    """Serialized specification of a printable label format."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    width_mm: Decimal
    height_mm: Decimal
    unit: str
    orientation: str
    template_type: str
    labels_per_sheet: int
    description: str | None = None
    is_active: bool


class SampleLabelPrintRequest(BaseModel):
    """Payload to request generation/printing of a specimen label."""

    label_format: str = Field(default="THERMAL_50X25", description="Target label format code")
    print_quantity: int = Field(
        default=1, ge=1, le=100, description="Quantity of physical copies requested"
    )


class SampleLabelReprintRequest(BaseModel):
    """Payload to request re-printing of a damaged or lost specimen label."""

    label_format: str = Field(default="THERMAL_50X25", description="Target label format code")
    print_quantity: int = Field(
        default=1, ge=1, le=100, description="Quantity of physical copies requested"
    )
    reprint_reason: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Mandatory reason for re-printing (e.g. Label torn, soiled, barcode unreadable)",
    )


class SampleLabelResponse(BaseModel):
    """Serialized representation of a generated specimen label with print-ready content."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sample_id: uuid.UUID
    sample_number: str
    inward_number: str
    sample_name: str
    customer_name: str
    received_date: datetime
    label_format: str
    width_mm: Decimal
    height_mm: Decimal
    qr_token: str
    barcode_value: str
    print_count: int
    is_reprint: bool
    reprint_reason: str | None = None
    printable_content_html: str
    created_at: datetime


class SampleTokenResolutionResponse(BaseModel):
    """Authorized server-side resolution of an opaque QR token (SMP-TOKEN:uuid)."""

    sample_id: uuid.UUID
    sample_number: str
    qr_token: str
    barcode_value: str
    sample_name: str
    operational_status: str
    is_acceptance_approved: bool
    inward_id: uuid.UUID
    inward_number: str
    inward_status: str
    received_date: datetime
    customer_id: uuid.UUID
    customer_name: str
    customer_code: str
    requested_tests: list[dict] = Field(default_factory=list)


class InwardBatchLabelPrintRequest(BaseModel):
    """Payload to trigger batch label generation for all or selected samples in a consignment."""

    label_format: str = Field(default="THERMAL_50X25", description="Target label format code")
    sample_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Optional subset of sample IDs; None implies all samples in consignment",
    )


class InwardBatchLabelPrintResponse(BaseModel):
    """Batch label generation results."""

    inward_id: uuid.UUID
    inward_number: str
    label_format: str
    total_labels: int
    labels: list[SampleLabelResponse]


# =========================================================================
# Part 5.8: Inward Register, Multi-Criteria Search & Comprehensive Detail
# =========================================================================
class InwardRegisterRowResponse(BaseModel):
    """Row item in the centralized laboratory inward register."""

    model_config = ConfigDict(from_attributes=True)

    inward_id: uuid.UUID
    inward_number: str
    received_date: datetime
    status: str
    customer_id: uuid.UUID
    customer_name: str
    customer_code: str
    materials_summary: str
    total_items_count: int
    total_samples_count: int
    requested_tests_count: int
    requested_tests_summary: str
    received_by_name: str
    received_by_id: uuid.UUID
    delivery_mode: str
    customer_ref_number: str | None = None
    customer_ref_date: date | None = None
    is_downstream_locked: bool
    created_at: datetime
    updated_at: datetime


class InwardRegisterResponse(BaseModel):
    """Paginated response for the centralized inward register."""

    items: list[InwardRegisterRowResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class InwardSearchResultItem(BaseModel):
    """Autocomplete and rapid search result for inward consignments."""

    inward_id: uuid.UUID
    inward_number: str
    received_date: datetime
    status: str
    customer_id: uuid.UUID
    customer_name: str
    customer_code: str
    matched_field: str
    total_samples_count: int
    materials_summary: str
    customer_ref_number: str | None = None
    tracking_number: str | None = None


class SampleSearchResultItem(BaseModel):
    """Specimen search result for physical sample barcode or attribute lookups."""

    sample_id: uuid.UUID
    inward_id: uuid.UUID
    inward_number: str
    sample_number: str
    qr_token: str | None = None
    barcode_value: str | None = None
    sample_name: str
    customer_id: uuid.UUID
    customer_name: str
    customer_code: str
    operational_status: str
    condition_on_receipt: str | None = None
    storage_location_name: str | None = None
    storage_location_code: str | None = None
    retention_expiry_date: date | None = None
    requested_tests: list[str] = Field(default_factory=list)
    created_at: datetime


class InwardDetailCustomerResponse(BaseModel):
    """Customer profile dimension in inward detail view."""

    id: uuid.UUID
    name: str
    customer_code: str
    customer_type: str
    category: str
    masked_gstin: str | None = None
    masked_pan: str | None = None
    masked_email: str | None = None
    masked_mobile: str | None = None
    billing_address: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str = "India"
    is_active: bool


class InwardDetailReceivingResponse(BaseModel):
    """Receiving information dimension in inward detail view."""

    received_date: datetime
    received_by_id: uuid.UUID
    received_by_name: str
    delivery_mode: str
    courier_name: str | None = None
    tracking_number: str | None = None
    carrier_vehicle_no: str | None = None
    customer_ref_number: str | None = None
    customer_ref_date: date | None = None
    sample_condition_on_receipt: str | None = None
    temperature_celsius: Decimal | None = None
    seal_intact: bool
    special_instructions: str | None = None


class InwardDetailResponse(BaseModel):
    """Comprehensive 10-dimension inward detail aggregation (PDF Section 10)."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    inward_number: str
    status: str
    total_items_count: int
    total_samples_count: int
    is_downstream_locked: bool
    credit_warning: str | None = None
    created_at: datetime
    updated_at: datetime

    customer: InwardDetailCustomerResponse
    receiving_info: InwardDetailReceivingResponse
    items: list[InwardItemResponse]
    acceptance_records: list[InwardAcceptanceRecordResponse] = Field(default_factory=list)
    attachments: list[SampleAttachmentResponse] = Field(default_factory=list)
    printed_labels: list[SampleLabelResponse] = Field(default_factory=list)
    status_history: list[InwardStatusHistoryResponse] = Field(default_factory=list)
    amendments: list["InwardAmendmentResponse"] = Field(default_factory=list)


# =========================================================================
# Part 5.10: Controlled Inward Amendments & Downstream Protection
# =========================================================================


class InwardItemDirectUpdate(BaseModel):
    """Direct update payload for an unlocked inward material item and its requested tests."""

    item_id: uuid.UUID
    material_category_id: uuid.UUID | None = None
    sample_name: str | None = Field(default=None, min_length=2, max_length=255)
    grade_or_specification: str | None = Field(default=None, max_length=150)
    batch_number: str | None = Field(default=None, max_length=100)
    quantity: Decimal | None = Field(default=None, ge=Decimal("0.001"))
    requested_test_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Optional replacement list of enabled lab_test_ids when not yet scheduled.",
    )


class InwardDirectUpdateRequest(BaseModel):
    """Direct update request for unlocked inward consignment."""

    delivery_mode: str | None = None
    courier_name: str | None = None
    tracking_number: str | None = None
    customer_ref_number: str | None = None
    customer_ref_date: date | None = None
    carrier_vehicle_no: str | None = None
    sample_condition_on_receipt: str | None = None
    temperature_celsius: Decimal | None = None
    special_instructions: str | None = None
    items: list[InwardItemDirectUpdate] | None = None


class InwardAmendmentCreateRequest(BaseModel):
    """Formal controlled amendment change request."""

    reason: str = Field(
        ..., min_length=5, max_length=1000, description="Justification for amendment"
    )
    changes: dict[str, Any] = Field(..., description="Key-value mapping of proposed field updates")


class InwardAmendmentReviewRequest(BaseModel):
    """Quality review decision for controlled amendment."""

    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    remarks: str | None = Field(default=None, max_length=1000)


class InwardAmendmentResponse(BaseModel):
    """Controlled amendment record response."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    inward_entry_id: uuid.UUID
    amendment_number: int
    reason: str
    changes_summary: dict[str, Any]
    requested_by_id: uuid.UUID
    requested_at: datetime
    approved_by_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class InwardAmendmentListResponse(BaseModel):
    """List response for consignment amendments."""

    items: list[InwardAmendmentResponse]
    total: int
