"""Pydantic schemas for L8.10 Report Archival, Retention & Controlled Revision Management."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RetentionPolicyOption(BaseModel):
    """Configurable retention policy option from archival configuration seed."""

    code: str
    label: str
    retention_days: int
    auto_archive_after_days: int
    respect_sample_retention: bool
    description: str


class ArchiveStatusOption(BaseModel):
    """Archival status metadata option."""

    code: str
    label: str
    description: str


class ArchivalMetadataOptionsResponse(BaseModel):
    """Dynamic L8.10 archival, retention, and revision metadata options."""

    revision_suffix_pattern: str
    retention_policies: list[RetentionPolicyOption]
    archive_statuses: list[ArchiveStatusOption]
    default_retention_policy_code: str
    retain_superseded_versions_for_auditors: bool


class ReportRegisterEntryResponse(BaseModel):
    """Searchable register row representing a test report and its active revision/archival state."""

    report_id: uuid.UUID
    ulr_number: str
    report_number: str
    status: str
    archive_status: str
    retention_policy_code: str
    retention_until_date: date | None = None
    sample_retention_expiry_date: date | None = None
    current_version_id: uuid.UUID | None = None
    current_version_number: int | None = None
    current_revision_label: str | None = None
    versions_count: int = 1
    job_card_id: uuid.UUID
    job_card_number: str | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    signatory_name: str | None = None
    pdf_hash_sha256: str | None = None
    generated_at: datetime | None = None
    released_at: datetime | None = None
    archived_at: datetime | None = None
    withdrawn_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ReportRegisterListResponse(BaseModel):
    """Paginated searchable report register response."""

    items: list[ReportRegisterEntryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReportVersionHistoryEntry(BaseModel):
    """Single immutable version entry in a report's complete revision lineage."""

    version_id: uuid.UUID
    report_id: uuid.UUID
    version_number: int
    revision_number_label: str | None = None
    status: str
    template_id: uuid.UUID
    template_version: int
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    pdf_size_bytes: int | None = None
    quality_invariants_validated: bool
    generated_by_user_id: uuid.UUID | None = None
    generated_at: datetime
    signed_by_user_id: uuid.UUID | None = None
    signed_at: datetime | None = None
    released_by_user_id: uuid.UUID | None = None
    released_at: datetime | None = None
    is_locked: bool
    is_superseded: bool
    superseded_by_version_id: uuid.UUID | None = None
    superseded_at: datetime | None = None
    is_archived: bool
    archived_at: datetime | None = None
    previous_version_id: uuid.UUID | None = None
    amendment_reason: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ReportVersionHistoryResponse(BaseModel):
    """Full revision lineage for a test report."""

    report_id: uuid.UUID
    ulr_number: str
    report_number: str
    status: str
    archive_status: str
    retention_policy_code: str
    retention_until_date: date | None = None
    sample_retention_expiry_date: date | None = None
    versions: list[ReportVersionHistoryEntry]


class ReportRevisionCreateRequest(BaseModel):
    """Controlled revision request for a released or rejected report."""

    revision_reason: str = Field(..., min_length=5, max_length=1000)


class ArchiveReportRequest(BaseModel):
    """Archive or legal-hold a report using configured retention policy."""

    retention_policy_code: str | None = Field(default=None, max_length=50)
    archive_status: str = Field(default="ARCHIVED", max_length=30)
    archive_reason: str | None = Field(default=None, max_length=1000)


class UpdateReportRetentionRequest(BaseModel):
    """Update report retention policy or legal hold status."""

    retention_policy_code: str | None = Field(default=None, max_length=50)
    archive_status: str | None = Field(default=None, max_length=30)
    change_reason: str | None = Field(default=None, max_length=1000)


class ReportArchivalStatusResponse(BaseModel):
    """Updated report archival & retention schedule state."""

    report_id: uuid.UUID
    ulr_number: str
    archive_status: str
    retention_policy_code: str
    retention_until_date: date | None = None
    sample_retention_expiry_date: date | None = None
    archived_at: datetime | None = None
    archived_by_user_id: uuid.UUID | None = None
    archive_reason: str | None = None


class VersionComparisonFieldDiff(BaseModel):
    """Single field comparison row between two report versions."""

    field: str
    version_a_value: Any = None
    version_b_value: Any = None
    changed: bool


class ReportVersionCompareResponse(BaseModel):
    """Structured side-by-side comparison between two revisions of a test report."""

    report_id: uuid.UUID
    ulr_number: str
    version_a: ReportVersionHistoryEntry
    version_b: ReportVersionHistoryEntry
    metadata_diffs: list[VersionComparisonFieldDiff]
    test_result_diffs: list[VersionComparisonFieldDiff]
    html_changed: bool
    snapshot_changed: bool
