"""Pydantic schemas for L8.7 Authorized Signatory Management."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class SignatoryOptionItem(BaseModel):
    """Generic configurable code/label/description option."""

    code: str
    label: str
    description: str


class SignatureMethodOption(BaseModel):
    """Supported signature capture/storage method option."""

    code: str
    label: str
    description: str
    supports_file_upload: bool
    supports_base64: bool


class SignatoryEmployeeOption(BaseModel):
    """Active tenant employee eligible for signatory authorization."""

    user_id: uuid.UUID
    full_name: str
    email: str
    designation: str | None = None
    employee_code: str | None = None


class SignatoryTemplateSummary(BaseModel):
    """Minimal report template summary for signatory binding selection."""

    template_id: uuid.UUID
    code: str
    name: str
    category: str
    is_active: bool


class SignatoryMetadataOptionsResponse(BaseModel):
    """Dynamic L8.7 signatory metadata options served from configuration seed & tenant records."""

    scope_categories: list[SignatoryOptionItem]
    signature_methods: list[SignatureMethodOption]
    signatory_statuses: list[SignatoryOptionItem]
    allowed_image_mimes: list[str]
    max_signature_file_size_mb: int
    default_signatories_per_report: int
    presigned_url_expiry_seconds: int
    employees: list[SignatoryEmployeeOption]
    templates: list[SignatoryTemplateSummary]


class AuthorizedSignatoryCreateRequest(BaseModel):
    """Create authorized signatory profile."""

    employee_id: uuid.UUID
    designation: str = Field(..., min_length=2, max_length=100)
    qualification: str | None = Field(None, max_length=500)
    scope_category: str | None = Field(None, max_length=100)
    scope_test_ids: list[uuid.UUID] | None = None
    signature_method: str = Field(default="IMAGE_UPLOAD", min_length=2, max_length=30)
    digital_signature_url: str | None = Field(None, max_length=500)
    digital_signature_hash: str | None = Field(None, max_length=64)
    digital_signature_base64: str | None = None
    stamp_image_url: str | None = Field(None, max_length=500)
    stamp_image_hash: str | None = Field(None, max_length=64)
    valid_from: date
    valid_until: date | None = None
    is_active: bool = True
    approval_remarks: str | None = Field(None, max_length=1000)

    model_config = ConfigDict(from_attributes=True)


class AuthorizedSignatoryUpdateRequest(BaseModel):
    """Partial update of authorized signatory profile."""

    designation: str | None = Field(None, min_length=2, max_length=100)
    qualification: str | None = Field(None, max_length=500)
    scope_category: str | None = Field(None, max_length=100)
    scope_test_ids: list[uuid.UUID] | None = None
    signature_method: str | None = Field(None, min_length=2, max_length=30)
    valid_from: date | None = None
    valid_until: date | None = None
    is_active: bool | None = None
    status: str | None = Field(None, max_length=30)
    approval_remarks: str | None = Field(None, max_length=1000)
    change_reason: str | None = Field(None, max_length=500)

    model_config = ConfigDict(from_attributes=True)


class AuthorizedSignatoryRevokeRequest(BaseModel):
    """Revocation payload with mandatory audit reason."""

    reason: str = Field(..., min_length=3, max_length=1000)


class AuthorizedSignatoryDetailResponse(BaseModel):
    """Detailed authorized signatory representation."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_email: str | None = None
    designation: str
    qualification: str | None = None
    scope_category: str | None = None
    scope_test_ids: list[uuid.UUID] | None = None
    signature_method: str
    digital_signature_url: str | None = None
    digital_signature_hash: str | None = None
    has_signature_image: bool = False
    stamp_image_url: str | None = None
    stamp_image_hash: str | None = None
    has_stamp_image: bool = False
    valid_from: date
    valid_until: date | None = None
    is_active: bool
    status: str
    is_currently_valid: bool
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    approval_remarks: str | None = None
    revoked_by_user_id: uuid.UUID | None = None
    revoked_at: datetime | None = None
    revoked_reason: str | None = None
    assigned_template_ids: list[uuid.UUID] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AuthorizedSignatoryListResponse(BaseModel):
    """List response for tenant authorized signatories."""

    items: list[AuthorizedSignatoryDetailResponse]
    total: int


class SignatureBase64UploadRequest(BaseModel):
    """JSON base64 signature/stamp upload payload."""

    asset_type: str = Field(default="signature", pattern="^(signature|stamp)$")
    image_base64: str = Field(..., min_length=16)
    filename: str | None = Field(default="signature.png", max_length=128)


class SignatureAssetUploadResponse(BaseModel):
    """Result after validating and persisting signature or stamp image."""

    signatory_id: uuid.UUID
    asset_type: str
    signature_method: str
    storage_key: str | None = None
    sha256_hash: str
    content_type: str
    has_signature_image: bool
    has_stamp_image: bool


class SignatureAssetAccessResponse(BaseModel):
    """Protected short-lived asset URL or authorized inline data URI."""

    signatory_id: uuid.UUID
    asset_type: str
    content_type: str
    sha256_hash: str | None = None
    presigned_url: str | None = None
    data_uri: str | None = None
    expires_in_seconds: int | None = None


class TemplateSignatoryAssignmentItem(BaseModel):
    """Single template-to-signatory assignment descriptor."""

    signatory_id: uuid.UUID
    sort_order: int = Field(default=1, ge=1, le=50)
    is_default: bool = True
    is_required: bool = True


class AssignTemplateSignatoriesRequest(BaseModel):
    """Assign one or more authorized signatories to a report template."""

    signatories: list[TemplateSignatoryAssignmentItem]
    replace_existing: bool = True


class TemplateSignatoryBindingResponse(BaseModel):
    """Bound signatory entry returned for a report template."""

    id: uuid.UUID
    template_id: uuid.UUID
    signatory_id: uuid.UUID
    sort_order: int
    is_default: bool
    is_required: bool
    signatory: AuthorizedSignatoryDetailResponse


class ValidateSignatoryRequest(BaseModel):
    """Validation query for signatory eligibility on a report/test."""

    template_id: uuid.UUID | None = None
    test_category: str | None = None
    test_ids: list[uuid.UUID] | None = None
    as_of_date: date | None = None


class ValidateSignatoryResponse(BaseModel):
    """Signatory validation result with human-readable reasons."""

    signatory_id: uuid.UUID
    is_valid: bool
    effective_status: str
    reasons: list[str]
