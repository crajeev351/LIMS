"""Pydantic schemas for L8.8 Report Preview & Digital Signature Capture."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.modules.reports.signatory_schemas import AuthorizedSignatoryDetailResponse


class SignatureConfigOptionItem(BaseModel):
    """Generic configurable code/label/description option."""

    code: str
    label: str
    description: str


class WatermarkConfigOption(BaseModel):
    """Preview watermark preset option."""

    code: str
    label: str
    text: str
    description: str


class SegregationPolicyConfig(BaseModel):
    """Segregation of duties and identity verification policy for signing."""

    require_signatory_identity_match: bool
    allow_admin_proxy_sign: bool
    enforce_author_signatory_segregation: bool
    require_fresh_auth_on_amendment: bool


class SignatureConfigOptionsResponse(BaseModel):
    """Dynamic L8.8 preview & digital signature options loaded from configuration."""

    preview_watermarks: list[WatermarkConfigOption]
    capture_modes: list[SignatureConfigOptionItem]
    verification_statuses: list[SignatureConfigOptionItem]
    segregation_policy: SegregationPolicyConfig
    max_captured_signature_kb: int
    allowed_image_mimes: list[str]
    eligible_signatories: list[AuthorizedSignatoryDetailResponse]


class LiveReportPreviewRequest(BaseModel):
    """Request to render a non-persistent live HTML preview from actual job-card datasheets."""

    job_card_id: uuid.UUID
    template_id: uuid.UUID
    signatory_id: uuid.UUID | None = None
    watermark_code: str | None = Field(default="DRAFT_PREVIEW", max_length=50)
    custom_watermark_text: str | None = Field(None, max_length=120)
    include_draft_watermark: bool = True


class ReportSignatureRecordResponse(BaseModel):
    """Captured signature audit entry linked to a report version."""

    id: uuid.UUID
    report_version_id: uuid.UUID
    signatory_id: uuid.UUID
    signatory_name: str | None = None
    signatory_designation: str | None = None
    signature_method: str
    signature_image_url: str
    signature_image_hash: str
    has_captured_signature: bool = False
    document_hash_sha256: str | None = None
    signature_digest: str | None = None
    signing_remarks: str | None = None
    verification_status: str
    verified_at: datetime | None = None
    signed_by_user_id: uuid.UUID
    signed_at: datetime
    ip_address: str | None = None
    user_agent: str | None = None
    is_valid: bool

    model_config = ConfigDict(from_attributes=True)


class ReportPreviewResponse(BaseModel):
    """Structured report HTML preview response with invariants and signature status."""

    mode: str
    report_id: uuid.UUID | None = None
    version_id: uuid.UUID | None = None
    version_number: int | None = None
    job_card_id: uuid.UUID
    template_id: uuid.UUID
    ulr_number: str
    report_number: str
    status: str
    is_locked: bool = False
    can_sign: bool = True
    watermark_text: str | None = None
    html_content: str
    quality_invariants: dict[str, Any]
    validation_errors: list[str]
    signatory: dict[str, Any] | None = None
    signatures: list[ReportSignatureRecordResponse] = Field(default_factory=list)
    verification_status: str = "UNSIGNED"


class SignReportVersionRequest(BaseModel):
    """Digital signature capture payload for signing a report version."""

    signatory_id: uuid.UUID | None = Field(default=None)
    capture_mode: str = Field(default="STORED_PROFILE", max_length=30)
    captured_signature_base64: str | None = Field(default=None)
    signing_remarks: str | None = Field(default=None, max_length=1000)


class SignReportVersionResponse(BaseModel):
    """Response returned after digitally signing a report version."""

    report_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    status: str
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    signature: ReportSignatureRecordResponse


class SignatureVerificationCheckItem(BaseModel):
    """Individual cryptographic or policy verification check result."""

    name: str
    passed: bool
    detail: str


class VerifyReportSignatureResponse(BaseModel):
    """Cryptographic integrity and signatory status verification response."""

    version_id: uuid.UUID
    report_id: uuid.UUID
    version_number: int
    is_valid: bool
    verification_status: str
    computed_document_hash: str
    stored_document_hash: str | None = None
    computed_signature_digest: str | None = None
    stored_signature_digest: str | None = None
    verified_at: datetime
    checks: list[SignatureVerificationCheckItem]
    signatures: list[ReportSignatureRecordResponse]
