"""Pydantic v2 schemas for Laboratory Equipment, Instruments, and Maintenance Logs."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InstrumentStatus(StrEnum):
    """Operational status of a laboratory instrument/apparatus."""

    ACTIVE = "ACTIVE"
    MAINTENANCE = "MAINTENANCE"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"
    DECOMMISSIONED = "DECOMMISSIONED"


class MaintenanceEventType(StrEnum):
    """Classification of maintenance or inspection event."""

    PREVENTIVE = "PREVENTIVE"
    BREAKDOWN = "BREAKDOWN"
    VERIFICATION = "VERIFICATION"
    SERVICE = "SERVICE"


class CreateInstrumentRequest(BaseModel):
    """Payload to register a new laboratory instrument or apparatus asset."""

    instrument_id: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Unique internal asset identification code (e.g. 'EQ-CIV-001', 'BAL-CHEM-04')",
    )
    name: str = Field(..., min_length=1, max_length=255)
    section_id: uuid.UUID | None = None
    manufacturer: str | None = Field(default=None, max_length=100)
    model_number: str | None = Field(default=None, max_length=100)
    serial_number: str | None = Field(default=None, max_length=100)
    range_minimum: Decimal | None = None
    range_maximum: Decimal | None = None
    unit_id: uuid.UUID | None = None
    least_count: Decimal | None = None
    purchase_date: date | None = None
    installation_date: date | None = None
    calibration_frequency_days: int = Field(default=365, ge=1, le=3650)
    status: InstrumentStatus = InstrumentStatus.ACTIVE
    is_active: bool = True

    @model_validator(mode="after")
    def validate_instrument_bounds(self) -> "CreateInstrumentRequest":
        if (
            self.range_minimum is not None
            and self.range_maximum is not None
            and self.range_minimum > self.range_maximum
        ):
            raise ValueError(
                f"Operational range minimum ({self.range_minimum}) cannot be greater than "
                f"range maximum ({self.range_maximum})."
            )
        if (
            self.purchase_date is not None
            and self.installation_date is not None
            and self.purchase_date > self.installation_date
        ):
            raise ValueError(
                f"Purchase date ({self.purchase_date}) cannot be later than "
                f"installation date ({self.installation_date})."
            )
        return self


class UpdateInstrumentRequest(BaseModel):
    """Payload to modify laboratory instrument details."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    section_id: uuid.UUID | None = None
    manufacturer: str | None = Field(default=None, max_length=100)
    model_number: str | None = Field(default=None, max_length=100)
    serial_number: str | None = Field(default=None, max_length=100)
    range_minimum: Decimal | None = None
    range_maximum: Decimal | None = None
    unit_id: uuid.UUID | None = None
    least_count: Decimal | None = None
    purchase_date: date | None = None
    installation_date: date | None = None
    calibration_frequency_days: int | None = Field(default=None, ge=1, le=3650)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_range_bounds(self) -> "UpdateInstrumentRequest":
        if (
            self.range_minimum is not None
            and self.range_maximum is not None
            and self.range_minimum > self.range_maximum
        ):
            raise ValueError(
                f"Operational range minimum ({self.range_minimum}) cannot be greater than "
                f"range maximum ({self.range_maximum})."
            )
        return self


class InstrumentStatusTransitionRequest(BaseModel):
    """Payload to transition an instrument's operational status."""

    status: InstrumentStatus
    reason: str | None = Field(default=None, max_length=500)


class InstrumentResponse(BaseModel):
    """Detailed representation of a laboratory equipment asset."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    section_id: uuid.UUID | None = None
    section_name: str | None = None
    instrument_id: str
    name: str
    manufacturer: str | None = None
    model_number: str | None = None
    serial_number: str | None = None
    range_minimum: Decimal | None = None
    range_maximum: Decimal | None = None
    unit_id: uuid.UUID | None = None
    unit_symbol: str | None = None
    least_count: Decimal | None = None
    purchase_date: date | None = None
    installation_date: date | None = None
    calibration_frequency_days: int
    current_calibration_due: date | None = None
    status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InstrumentListResponse(BaseModel):
    """Paginated list of laboratory instruments."""

    items: list[InstrumentResponse]
    total: int


class CreateMaintenanceLogRequest(BaseModel):
    """Payload to record a preventive or breakdown maintenance event."""

    maintenance_date: date
    event_type: MaintenanceEventType = MaintenanceEventType.PREVENTIVE
    service_provider: str | None = Field(default=None, max_length=255)
    description: str = Field(..., min_length=3)
    cost: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    performed_by_name: str | None = Field(default=None, max_length=100)
    next_scheduled_date: date | None = None
    update_status_to: InstrumentStatus | None = None


class MaintenanceLogResponse(BaseModel):
    """Representation of an instrument maintenance entry."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    instrument_id: uuid.UUID
    maintenance_date: date
    event_type: str
    service_provider: str | None = None
    description: str
    cost: Decimal
    performed_by_name: str | None = None
    next_scheduled_date: date | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MaintenanceLogListResponse(BaseModel):
    """Paginated list of maintenance logs for an instrument."""

    items: list[MaintenanceLogResponse]
    total: int


class EquipmentTestLinkRequest(BaseModel):
    """Payload to link an instrument with a master test."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    master_test_id: uuid.UUID
    is_mandatory: bool = True


class EquipmentTestLinkResponse(BaseModel):
    """Mapping between an instrument and master test."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    instrument_id: uuid.UUID
    master_test_id: uuid.UUID
    master_test_code: str | None = None
    master_test_name: str | None = None
    instrument_code: str | None = None
    instrument_name: str | None = None
    is_mandatory: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
