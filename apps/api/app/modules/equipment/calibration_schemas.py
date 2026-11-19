"""Pydantic v2 schemas for Equipment Calibration Governance, Expiry Enforcement, and Overrides."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CalibrationStatus(StrEnum):
    """Accredited calibration compliance status under ISO 17025."""

    VALID = "VALID"
    EXPIRED = "EXPIRED"
    OVERRIDDEN = "OVERRIDDEN"


class CreateCalibrationRequest(BaseModel):
    """Payload to record an accredited instrument calibration event."""

    calibration_date: date
    due_date: date | None = None
    calibrated_by_agency: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="External accredited agency or certified metrology department",
    )
    certificate_number: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Official calibration certificate reference number",
    )
    certificate_file_url: str | None = Field(default=None, max_length=500)
    traceability_details: str | None = Field(
        default=None,
        description="National / international metrological traceability chain (e.g. NPL / NIST)",
    )
    uncertainty_measurement: str | None = Field(
        default=None,
        max_length=100,
        description="Expanded measurement uncertainty (e.g. '+/- 0.5% at k=2')",
    )

    @model_validator(mode="after")
    def validate_calibration_dates(self) -> "CreateCalibrationRequest":
        if self.due_date is not None and self.due_date <= self.calibration_date:
            raise ValueError(
                f"Calibration expiration due date ({self.due_date}) must be later than "
                f"the calibration execution date ({self.calibration_date})."
            )
        return self


class UpdateCalibrationRequest(BaseModel):
    """Payload to update auxiliary calibration metadata."""

    calibrated_by_agency: str | None = Field(default=None, max_length=255)
    certificate_number: str | None = Field(default=None, max_length=100)
    certificate_file_url: str | None = Field(default=None, max_length=500)
    traceability_details: str | None = None
    uncertainty_measurement: str | None = Field(default=None, max_length=100)


class OverrideCalibrationRequest(BaseModel):
    """Auditable technical justification for exceptional operation of an expired instrument."""

    override_reason: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="Mandatory formal justification by Quality Head or Technical Manager",
    )


class CalibrationResponse(BaseModel):
    """Detailed record of an accredited equipment calibration."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    instrument_id: uuid.UUID
    calibration_date: date
    due_date: date
    calibrated_by_agency: str
    certificate_number: str
    certificate_file_url: str | None = None
    traceability_details: str | None = None
    uncertainty_measurement: str | None = None
    status: str
    override_reason: str | None = None
    overridden_by_user_id: uuid.UUID | None = None
    overridden_by_name: str | None = None
    overridden_at: datetime | None = None
    days_until_expiry: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CalibrationListResponse(BaseModel):
    """List of calibration records for an instrument."""

    items: list[CalibrationResponse]
    total: int


class InstrumentReadinessResponse(BaseModel):
    """Compliance verification check for scheduling tests on an instrument."""

    instrument_id: uuid.UUID
    asset_code: str
    name: str
    operational_status: str
    calibration_status: str
    current_calibration_due: date | None = None
    days_until_expiry: int | None = None
    is_usable_for_testing: bool
    blocking_reasons: list[str]
    warnings: list[str] = Field(default_factory=list)
    restriction_mode: str | None = None


class ExpiringInstrumentResponse(BaseModel):
    """Instrument with imminent or overdue calibration deadline."""

    instrument_id: uuid.UUID
    asset_code: str
    name: str
    section_name: str | None = None
    current_calibration_due: date | None = None
    days_until_expiry: int
    calibration_status: str
    is_overdue: bool


class ExpiringInstrumentsListResponse(BaseModel):
    """Paginated list of equipment approaching calibration expiry."""

    items: list[ExpiringInstrumentResponse]
    total: int


class PresignedUploadUrlResponse(BaseModel):
    """Pre-signed URL for client-side direct certificate PDF upload to S3."""

    upload_url: str
    object_key: str
    expires_in: int
