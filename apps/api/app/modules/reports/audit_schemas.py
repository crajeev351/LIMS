"""Pydantic v2 Schemas for L8.13 Audit Trail & ISO/IEC 17025 Compliance Export."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AuditOptionItem(BaseModel):
    """Dynamic option item loaded from L8.13 seed config."""

    code: str
    label: str
    description: str
    content_type: str | None = None


class AuditExportMetadataOptionsResponse(BaseModel):
    """Dynamic L8.13 compliance export formats, source categories & hash algorithm."""

    export_formats: list[AuditOptionItem]
    audit_source_categories: list[AuditOptionItem]
    hash_chain_algorithm: str
    include_data_snapshots_in_json: bool
    include_equipment_and_deviations: bool


class AuditTimelineEvent(BaseModel):
    """Single chronological event inside the tamper-evident hash chain."""

    sequence: int
    timestamp: datetime
    category: str
    source_table: str
    action: str
    entity_type: str
    entity_id: str | None = None
    actor_user_id: str | None = None
    actor_name: str | None = None
    actor_email: str | None = None
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
    prev_event_hash: str
    event_hash: str


class AuditVersionRecord(BaseModel):
    """Immutable report version traceability summary."""

    version_id: uuid.UUID
    version_number: int
    revision_number_label: str | None = None
    status: str
    template_id: uuid.UUID
    template_version: int
    pdf_file_key: str | None = None
    pdf_hash_sha256: str | None = None
    pdf_size_bytes: int | None = None
    is_locked: bool
    is_superseded: bool
    superseded_by_version_id: uuid.UUID | None = None
    amendment_reason: str | None = None
    generated_at: datetime
    signed_at: datetime | None = None
    released_at: datetime | None = None
    data_snapshot_json: dict[str, Any] | None = None


class AuditSignatureRecord(BaseModel):
    """Digital signature attribution & digest verification record."""

    signature_id: uuid.UUID
    report_version_id: uuid.UUID
    signatory_id: uuid.UUID
    signatory_name: str
    designation: str
    signed_at: datetime
    signature_method: str
    signature_image_hash: str
    signature_digest: str | None = None
    verification_status: str
    is_valid: bool


class AuditDatasheetTraceRecord(BaseModel):
    """Linked datasheet execution, formula & approval lineage."""

    datasheet_id: uuid.UUID
    test_record_id: uuid.UUID
    execution_id: uuid.UUID
    template_id: uuid.UUID
    template_version: int
    status: str
    current_version_number: int
    submitted_at: datetime | None = None
    approved_at: datetime | None = None
    versions: list[dict[str, Any]] = Field(default_factory=list)


class AuditEquipmentTraceRecord(BaseModel):
    """Equipment calibration state captured during execution."""

    usage_id: uuid.UUID
    execution_id: uuid.UUID
    instrument_id: uuid.UUID
    instrument_name: str
    serial_number: str | None = None
    calibration_status_at_test: str
    calibration_valid_until: datetime | None = None
    is_calibration_valid: bool
    override_applied: bool
    override_reason: str | None = None


class AuditDeviationTraceRecord(BaseModel):
    """Non-conformance or test deviation logged during execution."""

    deviation_id: uuid.UUID
    execution_id: uuid.UUID
    deviation_type: str
    severity: str
    description: str
    affected_parameter_id: str | None = None
    observed_value: str | None = None
    expected_range: str | None = None
    is_approved: bool


class AuditDeliveryTraceRecord(BaseModel):
    """Customer portal, email, or WhatsApp delivery record."""

    delivery_id: uuid.UUID
    delivery_channel: str
    delivery_status: str
    recipient_address: str | None = None
    client_ip: str | None = None
    sent_at: datetime | None = None
    acknowledged_at: datetime | None = None
    remarks: str | None = None


class ReportAuditTrailResponse(BaseModel):
    """Complete ISO/IEC 17025 compliance audit dossier for a test report."""

    report_id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_name: str
    nabl_accreditation_number: str | None = None
    report_number: str
    ulr_number: str
    current_status: str
    archive_status: str
    retention_policy_code: str
    retention_until_date: str | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    job_card_id: uuid.UUID
    job_card_number: str | None = None
    inward_numbers: list[str] = Field(default_factory=list)
    sample_numbers: list[str] = Field(default_factory=list)
    generated_at: datetime | None = None
    released_at: datetime | None = None
    exported_at: datetime
    hash_chain_algorithm: str
    tail_event_hash: str
    bundle_sha256: str
    total_events: int
    category_counts: dict[str, int] = Field(default_factory=dict)
    versions: list[AuditVersionRecord] = Field(default_factory=list)
    signatures: list[AuditSignatureRecord] = Field(default_factory=list)
    datasheets: list[AuditDatasheetTraceRecord] = Field(default_factory=list)
    equipment_usages: list[AuditEquipmentTraceRecord] = Field(default_factory=list)
    deviations: list[AuditDeviationTraceRecord] = Field(default_factory=list)
    deliveries: list[AuditDeliveryTraceRecord] = Field(default_factory=list)
    timeline: list[AuditTimelineEvent] = Field(default_factory=list)
