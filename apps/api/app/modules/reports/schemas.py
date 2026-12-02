"""Pydantic Schemas for Test Report Generation API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ReportGenerationRequest(BaseModel):
    """Request to generate a test report."""

    job_card_id: uuid.UUID = Field(..., description="Job card to generate report for")
    template_id: uuid.UUID = Field(..., description="Report template to use")

    model_config = ConfigDict(from_attributes=True)


class ReportReleaseRequest(BaseModel):
    """Request to release a signed report version."""

    version_id: uuid.UUID | None = Field(
        None, description="Specific version to release (defaults to current)"
    )

    model_config = ConfigDict(from_attributes=True)


class ReportAmendRequest(BaseModel):
    """Request to amend a released report."""

    amendment_reason: str = Field(
        ..., min_length=10, max_length=1000, description="Reason for amendment"
    )

    model_config = ConfigDict(from_attributes=True)


class ReportGenerationResponse(BaseModel):
    """Response after report generation."""

    version_id: uuid.UUID
    report_id: uuid.UUID
    version_number: int
    ulr_number: str
    report_number: str
    status: str
    pdf_file_key: str | None
    pdf_hash_sha256: str | None
    pdf_size_bytes: int | None
    quality_invariants_validated: bool
    validation_errors: list[str] | None
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TestReportResponse(BaseModel):
    """Test report summary response."""

    id: uuid.UUID
    job_card_id: uuid.UUID
    template_id: uuid.UUID
    ulr_number: str
    report_number: str
    status: str
    current_version_id: uuid.UUID | None
    current_version_number: int | None
    generated_at: datetime | None
    released_at: datetime | None
    billing_status_summary: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class ReportListResponse(BaseModel):
    """Paginated list of test reports."""

    items: list[TestReportResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

    model_config = ConfigDict(from_attributes=True)


class ReadyJobCardReportItem(BaseModel):
    """Job card with quality-verified datasheets ready for test report generation."""

    job_card_id: uuid.UUID
    job_card_number: str
    scheduled_date: str | None = None
    customer_name: str | None = None
    sample_numbers: list[str] = Field(default_factory=list)
    test_names: list[str] = Field(default_factory=list)
    verified_datasheet_count: int = 0
    approved_pending_verify_count: int = 0
    has_existing_report: bool = False
    existing_report_id: uuid.UUID | None = None
    existing_report_number: str | None = None
    existing_report_status: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ReadyJobCardReportListResponse(BaseModel):
    """List of job cards ready for report generation."""

    items: list[ReadyJobCardReportItem] = Field(default_factory=list)
    total: int = 0

    model_config = ConfigDict(from_attributes=True)


class TestReportVersionResponse(BaseModel):
    """Test report version response."""

    id: uuid.UUID
    report_id: uuid.UUID
    version_number: int
    status: str
    template_id: uuid.UUID
    pdf_file_key: str | None
    pdf_hash_sha256: str | None
    pdf_size_bytes: int | None
    quality_invariants_validated: bool
    validation_errors: list[str] | None
    generated_at: datetime
    signed_at: datetime | None
    released_at: datetime | None
    is_locked: bool

    model_config = ConfigDict(from_attributes=True)


class ReportSignatureResponse(BaseModel):
    """Report signature response."""

    id: uuid.UUID
    report_version_id: uuid.UUID
    signatory_id: uuid.UUID
    signature_image_url: str
    signature_image_hash: str
    signed_by_user_id: uuid.UUID
    signed_at: datetime
    is_valid: bool

    model_config = ConfigDict(from_attributes=True)


class AuthorizedSignatoryCreate(BaseModel):
    """Create authorized signatory request."""

    employee_id: uuid.UUID
    designation: str = Field(..., min_length=2, max_length=100)
    qualification: str | None = Field(None, max_length=500)
    scope_category: str | None = Field(None, max_length=100)
    scope_test_ids: list[uuid.UUID] | None = None
    digital_signature_url: str | None = Field(None, max_length=500)
    digital_signature_hash: str | None = Field(None, max_length=64)
    valid_from: datetime
    valid_until: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AuthorizedSignatoryResponse(BaseModel):
    """Authorized signatory response."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    designation: str
    qualification: str | None
    scope_category: str | None
    scope_test_ids: list[uuid.UUID] | None
    digital_signature_url: str | None
    valid_from: datetime
    valid_until: datetime | None
    is_active: bool
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class ReportTemplateCreate(BaseModel):
    """Create report template request."""

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Template code identifier (e.g. 'RPT_CIVIL_STD_01')",
    )
    name: str = Field(..., min_length=2, max_length=255)
    version: int = Field(default=1, ge=1)
    layout_type: str = Field(
        default="STANDARD_PORTRAIT",
        pattern="^(STANDARD_PORTRAIT|COMPACT_LANDSCAPE|DETAILED_TABULAR)$",
    )
    header_config: dict[str, Any] = Field(default_factory=dict)
    footer_config: dict[str, Any] = Field(default_factory=dict)
    mandatory_quality_fields: list[str] = Field(
        default_factory=lambda: [
            "ulr_number",
            "job_card_number",
            "sample_ids",
            "test_dates",
            "authorized_signatory",
        ]
    )
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


class ReportTemplateResponse(BaseModel):
    """Report template response."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    code: str
    name: str
    version: int
    layout_type: str
    header_config: dict[str, Any]
    footer_config: dict[str, Any]
    mandatory_quality_fields: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportSectionCreate(BaseModel):
    """Create report section request."""

    template_id: uuid.UUID
    section_key: str = Field(..., min_length=2, max_length=100)
    display_name: str = Field(..., min_length=2, max_length=255)
    section_type: str = Field(
        ..., pattern="^(STATIC_HTML|DYNAMIC_TABLE|SIGNATORY_BLOCK|QUALITY_INVARIANTS)$"
    )
    sort_order: int = 0
    is_required: bool = True
    config_json: dict[str, Any] | None = None
    html_template: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ReportSectionResponse(BaseModel):
    """Report section response."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    template_id: uuid.UUID
    section_key: str
    display_name: str
    section_type: str
    sort_order: int
    is_required: bool
    config_json: dict[str, Any] | None
    html_template: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
