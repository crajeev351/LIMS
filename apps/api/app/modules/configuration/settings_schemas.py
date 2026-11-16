"""Pydantic v2 schemas for Laboratory Profile, General Localization Settings, and Section Configurations."""

import re
import uuid
import zoneinfo
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email

ALLOWED_DATE_FORMATS: frozenset[str] = frozenset(
    {"YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY", "DD-MM-YYYY", "YYYY/MM/DD"}
)
ALLOWED_TIME_FORMATS: frozenset[str] = frozenset({"12H", "24H"})


class LaboratoryProfileResponse(BaseModel):
    """Laboratory organization profile and contact information."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    name: str
    legal_name: str
    lab_type_code: str | None = None
    gst_number: str | None = None
    pan_number: str | None = None
    contact_number: str
    official_email: str
    website: str | None = None
    address_line1: str
    address_line2: str | None = None
    city: str
    state: str
    pincode: str
    country: str
    status: str
    logo_url: str | None = None

    model_config = ConfigDict(from_attributes=True)


class UpdateLaboratoryProfileRequest(BaseModel):
    """Payload to update laboratory trade profile and address details."""

    name: str | None = Field(default=None, min_length=2, max_length=150)
    legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    gst_number: str | None = Field(default=None, max_length=15)
    pan_number: str | None = Field(default=None, max_length=10)
    contact_number: str | None = Field(default=None, min_length=7, max_length=20)
    official_email: str | None = None
    website: str | None = Field(default=None, max_length=255)
    address_line1: str | None = Field(default=None, min_length=2, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, min_length=2, max_length=100)
    pincode: str | None = Field(default=None, min_length=3, max_length=20)
    country: str | None = Field(default=None, min_length=2, max_length=100)

    @field_validator("official_email")
    @classmethod
    def validate_email(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if v:
                return normalize_email(v)
        return v

    @field_validator("gst_number")
    @classmethod
    def validate_gst(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip().upper()
            if v and not re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$", v):
                raise ValueError("Invalid Indian GSTIN format (e.g. 27AAAAA0000A1Z5).")
        return v

    @field_validator("pan_number")
    @classmethod
    def validate_pan(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip().upper()
            if v and not re.match(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$", v):
                raise ValueError("Invalid Indian PAN format (e.g. ABCDE1234F).")
        return v


class LaboratoryOperationalSettingsResponse(BaseModel):
    """Laboratory operational settings, NABL accreditation, and localization preferences."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    timezone: str
    date_format: str
    time_format: str
    currency_code: str
    financial_year_start_month: int
    nabl_accreditation_number: str | None
    nabl_valid_until: date | None
    report_header_html: str | None
    report_footer_html: str | None
    digital_signature_enabled: bool
    qr_code_verification_enabled: bool
    custom_settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UpdateLaboratoryOperationalSettingsRequest(BaseModel):
    """Payload to update laboratory operational settings and accreditation parameters."""

    timezone: str | None = None
    date_format: str | None = None
    time_format: str | None = None
    currency_code: str | None = None
    financial_year_start_month: int | None = Field(default=None, ge=1, le=12)
    nabl_accreditation_number: str | None = Field(default=None, max_length=50)
    nabl_valid_until: date | None = None
    report_header_html: str | None = None
    report_footer_html: str | None = None
    digital_signature_enabled: bool | None = None
    qr_code_verification_enabled: bool | None = None
    custom_settings: dict[str, Any] | None = None

    @field_validator("timezone")
    @classmethod
    def validate_tz(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            try:
                zoneinfo.ZoneInfo(v)
            except Exception as exc:
                raise ValueError(f"Invalid IANA timezone identifier '{v}'.") from exc
        return v

    @field_validator("date_format")
    @classmethod
    def validate_df(cls, v: str | None) -> str | None:
        if v is not None and v not in ALLOWED_DATE_FORMATS:
            raise ValueError(
                f"Unsupported date format '{v}'. Allowed formats: {sorted(ALLOWED_DATE_FORMATS)}"
            )
        return v

    @field_validator("time_format")
    @classmethod
    def validate_tf(cls, v: str | None) -> str | None:
        if v is not None and v not in ALLOWED_TIME_FORMATS:
            raise ValueError(
                f"Unsupported time format '{v}'. Allowed formats: {sorted(ALLOWED_TIME_FORMATS)}"
            )
        return v

    @field_validator("currency_code")
    @classmethod
    def validate_currency(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip().upper()
            if not re.match(r"^[A-Z]{3}$", v):
                raise ValueError("Currency code must be a 3-letter ISO 4217 code (e.g. INR, USD).")
        return v


class FullLaboratorySettingsResponse(BaseModel):
    """Consolidated laboratory profile and operational preferences."""

    profile: LaboratoryProfileResponse
    operational_settings: LaboratoryOperationalSettingsResponse


class SectionOperationalSettingsResponse(BaseModel):
    """Section-specific numbering prefix, default test mappings, and parameters."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    name: str
    code: str
    description: str | None
    numbering_prefix: str | None
    operational_settings: dict[str, Any] | None
    default_test_ids: list[str] | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class UpdateSectionOperationalSettingsRequest(BaseModel):
    """Payload to update testing section operational settings and sample numbering prefix."""

    numbering_prefix: str | None = Field(default=None, max_length=20)
    operational_settings: dict[str, Any] | None = None
    default_test_ids: list[str] | None = None
