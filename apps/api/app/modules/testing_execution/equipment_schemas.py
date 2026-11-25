"""Pydantic schemas for Module 7 Part L7.6: Equipment Tracking, Attachments, Deviations & Device-Adapter.

Compliance:
- Equipment calibration snapshot enforcement (Calibration lockout)
- Secure tenant-isolated file metadata
- Method deviations and environmental recordings
- Hardware device-adapter direct ingestion
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__test__ = False


class EquipmentUsageRecordRequest(BaseModel):
    """Payload to bind equipment used during test execution with calibration verification."""

    instrument_id: uuid.UUID = Field(
        ..., description="Target instrument from laboratory equipment inventory"
    )
    override_applied: bool = Field(
        False, description="Whether technician is requesting a supervised calibration override"
    )
    override_reason: str | None = Field(
        None, description="Mandatory justification if override_applied is True"
    )
    equipment_readings: dict[str, Any] | None = Field(
        None, description="Optional raw equipment readings captured"
    )


class EquipmentUsageResponse(BaseModel):
    """Immutable equipment usage audit record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    execution_id: uuid.UUID
    instrument_id: uuid.UUID
    instrument_name: str
    serial_number: str | None = None
    calibration_status_at_test: str
    calibration_valid_until: datetime | None = None
    is_calibration_valid: bool
    override_applied: bool
    override_reason: str | None = None
    equipment_readings: dict[str, Any] | None = None
    created_at: datetime


class AttachmentUploadResponse(BaseModel):
    """Persisted attachment metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    execution_id: uuid.UUID
    datasheet_record_id: uuid.UUID | None = None
    parameter_id: str | None = None
    observation_row_index: int | None = None
    file_name: str
    file_size_bytes: int
    mime_type: str
    storage_key: str
    sha256_hash: str
    caption: str | None = None
    attachment_type: str
    uploaded_at: datetime


class TestDeviationCreateRequest(BaseModel):
    """Payload to record a formal test method or procedure deviation."""

    __test__ = False

    deviation_type: str = Field(
        ..., description="OUT_OF_RANGE, PROCEDURE_DEVIATION, SAMPLE_DEFECT, EQUIPMENT_MALFUNCTION"
    )
    severity: str = Field("MEDIUM", description="LOW, MEDIUM, HIGH, CRITICAL")
    description: str = Field(
        ..., min_length=5, description="Clear description of the deviation occurrence"
    )
    reason_id: uuid.UUID | None = Field(None, description="Optional reason catalogue link")
    affected_parameter_id: str | None = Field(
        None, description="Specific parameter impacted if applicable"
    )
    observed_value: str | None = Field(None, description="Actual observed metric")
    expected_range: str | None = Field(None, description="Expected standard specification range")


class TestDeviationResponse(BaseModel):
    """Persisted deviation record with review status."""

    __test__ = False

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    execution_id: uuid.UUID
    deviation_type: str
    severity: str
    description: str
    reason_id: uuid.UUID | None = None
    affected_parameter_id: str | None = None
    observed_value: str | None = None
    expected_range: str | None = None
    is_approved: bool
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    reported_by_user_id: uuid.UUID
    created_at: datetime


class DeviceReadingIngestRequest(BaseModel):
    """Payload to ingest live instrumental readings through device adapters."""

    adapter_type: str = Field("MOCK", description="SERIAL_SCALE, TCP_UTM, or MOCK")
    raw_payload: str = Field(
        ..., description="Raw text, ASCII, or JSON payload received from hardware instrument"
    )
    target_parameter_id: str = Field(..., description="Datasheet observation parameter to populate")
    row_index: int | None = Field(
        None, description="Optional repeating specimen row index for tabular observations"
    )


class DeviceReadingIngestResponse(BaseModel):
    """Outcome of device adapter payload parsing and observation upsert."""

    target_parameter_id: str
    parsed_reading: Decimal | float
    unit: str | None = None
    adapter_type: str
    applied_to_datasheet: bool
    ingested_at: datetime
