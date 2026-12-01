"""Pydantic v2 Schemas for L8.11 Customer Portal Report Access, Delivery & Certificate Verification."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class PortalDeliveryOptionItem(BaseModel):
    """Metadata option entry loaded from portal delivery seed config."""

    code: str
    label: str
    description: str


class PortalDeliveryMetadataOptionsResponse(BaseModel):
    """Dynamic L8.11 delivery channels, statuses, and portal rules."""

    delivery_channels: list[PortalDeliveryOptionItem]
    delivery_statuses: list[PortalDeliveryOptionItem]
    presigned_url_ttl_seconds: int
    portal_visible_statuses: list[str]
    portal_downloadable_statuses: list[str]
    email_notification_enabled_on_release: bool


class CustomerReportListItem(BaseModel):
    """Customer-safe report summary displayed in Customer Portal Reports list."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    status: str
    current_version_id: uuid.UUID | None = None
    version_number: int | None = None
    revision_number_label: str | None = None
    sample_code: str | None = None
    test_names: list[str] = Field(default_factory=list)
    released_at: datetime | None = None
    withdrawn_at: datetime | None = None
    withdrawal_reason: str | None = None
    pdf_hash_sha256: str | None = None
    pdf_size_bytes: int | None = None
    is_acknowledged: bool = False
    acknowledged_at: datetime | None = None
    latest_delivery_status: str | None = None
    can_download: bool = False


class CustomerReportListResponse(BaseModel):
    """Paginated Customer Portal reports response."""

    items: list[CustomerReportListItem]
    total: int
    page: int
    page_size: int
    visible_statuses: list[str]


class CustomerReportSignatorySummary(BaseModel):
    """Non-sensitive signatory attribution shown on verified reports."""

    full_name: str
    designation: str | None = None
    signed_at: datetime | None = None


class CustomerReportDetailResponse(BaseModel):
    """Full customer-safe report detail for authenticated portal viewing."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    status: str
    version_id: uuid.UUID
    version_number: int
    revision_number_label: str | None = None
    laboratory_name: str
    nabl_accreditation_number: str | None = None
    sample_code: str | None = None
    test_names: list[str] = Field(default_factory=list)
    html_content: str
    released_at: datetime | None = None
    withdrawn_at: datetime | None = None
    withdrawal_reason: str | None = None
    pdf_hash_sha256: str | None = None
    pdf_size_bytes: int | None = None
    signatories: list[CustomerReportSignatorySummary] = Field(default_factory=list)
    is_acknowledged: bool = False
    acknowledged_at: datetime | None = None
    acknowledgement_remarks: str | None = None
    can_download: bool = False
    verify_url: str


class CustomerReportDownloadResponse(BaseModel):
    """Short-lived signed download metadata and fallback authorized stream path."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    version_id: uuid.UUID
    version_number: int
    filename: str
    download_url: str | None = None
    inline_pdf_path: str
    storage_mode: str
    expires_in_seconds: int
    sha256: str | None = None
    size_bytes: int | None = None


class CustomerAcknowledgeRequest(BaseModel):
    """Optional receipt confirmation notes from Customer Portal user."""

    remarks: str | None = Field(default=None, max_length=500)


class CustomerAcknowledgeResponse(BaseModel):
    """Receipt acknowledgement confirmation returned to Customer Portal."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    delivery_log_id: uuid.UUID
    delivery_status: str
    acknowledged_at: datetime
    remarks: str | None = None


class PublicCertificateVerifyResponse(BaseModel):
    """Public ULR/QR verification response strictly containing non-PII certificate facts."""

    verification_enabled: bool = True
    is_authentic: bool
    status: str
    message: str
    ulr_number: str
    report_number: str | None = None
    laboratory_name: str | None = None
    nabl_accreditation_number: str | None = None
    issued_at: datetime | None = None
    withdrawn_at: datetime | None = None
    withdrawal_reason: str | None = None
    version_number: int | None = None
    revision_number_label: str | None = None
    is_superseded: bool = False
    superseded_by_version_number: int | None = None
    pdf_hash_sha256: str | None = None
    signatories: list[CustomerReportSignatorySummary] = Field(default_factory=list)


class SendReportRequest(BaseModel):
    """Lab-triggered delivery dispatch payload for released reports."""

    channels: list[str] = Field(
        default_factory=lambda: ["EMAIL", "CUSTOMER_PORTAL"],
        min_length=1,
        description="Delivery channels to invoke (EMAIL, CUSTOMER_PORTAL, WHATSAPP).",
    )
    recipient_email: str | None = Field(default=None, max_length=255)
    recipient_phone: str | None = Field(default=None, max_length=50)
    remarks: str | None = Field(default=None, max_length=500)


class ReportDeliveryLogResponse(BaseModel):
    """Serialized delivery / portal download / acknowledgement audit log item."""

    id: uuid.UUID
    report_id: uuid.UUID
    report_version_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    delivery_channel: str
    delivery_status: str
    recipient_address: str | None = None
    email_log_id: uuid.UUID | None = None
    sent_by_user_id: uuid.UUID | None = None
    acknowledged_by_portal_account_id: uuid.UUID | None = None
    client_ip: str | None = None
    remarks: str | None = None
    error_message: str | None = None
    sent_at: datetime | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime
    metadata_json: dict[str, Any] | None = None


class ReportDeliveryHistoryResponse(BaseModel):
    """Complete chronological delivery audit history for a report."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    total: int
    items: list[ReportDeliveryLogResponse]


class SendReportResponse(BaseModel):
    """Response summarizing created delivery logs after dispatch."""

    report_id: uuid.UUID
    report_number: str
    ulr_number: str
    deliveries: list[ReportDeliveryLogResponse]
