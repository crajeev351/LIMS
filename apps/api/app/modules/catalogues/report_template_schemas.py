"""Pydantic v2 validation schemas for Report Template Definitions and Anti-Tamper Quality Invariants."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LayoutType(StrEnum):
    """Layout and page orientation for test certificates and reports."""

    STANDARD_PORTRAIT = "STANDARD_PORTRAIT"
    COMPACT_LANDSCAPE = "COMPACT_LANDSCAPE"
    DETAILED_TABULAR = "DETAILED_TABULAR"


CORE_MANDATORY_QUALITY_FIELDS: tuple[str, ...] = (
    "ULR",
    "JOB_CARD_NO",
    "SAMPLE_ID",
    "TEST_DATE",
    "AUTHORIZED_SIGNATORY",
)

# Canonical field normalization aliases
QUALITY_FIELD_ALIASES: dict[str, str] = {
    "ulr": "ULR",
    "ulr_no": "ULR",
    "ulr_number": "ULR",
    "job_card": "JOB_CARD_NO",
    "job_card_no": "JOB_CARD_NO",
    "job_card_number": "JOB_CARD_NO",
    "sample_id": "SAMPLE_ID",
    "sample_code": "SAMPLE_ID",
    "sample_no": "SAMPLE_ID",
    "test_date": "TEST_DATE",
    "date_of_testing": "TEST_DATE",
    "testing_date": "TEST_DATE",
    "signatory": "AUTHORIZED_SIGNATORY",
    "authorized_signatory": "AUTHORIZED_SIGNATORY",
    "approver": "AUTHORIZED_SIGNATORY",
}


def normalize_and_validate_quality_fields(fields: list[str]) -> list[str]:
    """Normalizes field names and enforces the anti-tampering quality field invariant."""
    normalized: set[str] = set()
    ordered_list: list[str] = []

    for f in fields:
        raw = f.strip()
        if not raw:
            continue
        key = QUALITY_FIELD_ALIASES.get(raw.lower(), raw.upper())
        if key not in normalized:
            normalized.add(key)
            ordered_list.append(key)

    missing = set(CORE_MANDATORY_QUALITY_FIELDS) - normalized
    if missing:
        raise ValueError(
            f"Mandatory quality field invariant violated: missing required fields: {sorted(missing)}. "
            f"Regulatory compliance requires all 5 core fields: {list(CORE_MANDATORY_QUALITY_FIELDS)}"
        )

    return ordered_list


class HeaderConfigSchema(BaseModel):
    """Report header layout, branding, and accreditation emblem configuration."""

    show_logo: bool = True
    logo_position: str = Field(default="LEFT", pattern="^(LEFT|CENTER|RIGHT)$")
    show_nabl_logo: bool = True
    nabl_logo_position: str = Field(default="RIGHT", pattern="^(LEFT|RIGHT)$")
    lab_name: str | None = None
    contact_details: str | None = None
    custom_header_html: str | None = None

    model_config = ConfigDict(extra="ignore")


class FooterConfigSchema(BaseModel):
    """Report footer layout, signature blocks, and legal disclaimer configuration."""

    show_qr_code: bool = True
    qr_code_position: str = Field(default="LEFT", pattern="^(LEFT|RIGHT|CENTER)$")
    show_signatures: bool = True
    signatories_count: int = Field(default=2, ge=1, le=5)
    show_pagination: bool = True
    disclaimer_text: str | None = None
    custom_footer_html: str | None = None

    model_config = ConfigDict(extra="ignore")


class CreateReportTemplateRequest(BaseModel):
    """Creation payload for a new version-1 report template."""

    code: str = Field(..., min_length=2, max_length=100, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(..., min_length=2, max_length=255)
    layout_type: LayoutType = LayoutType.STANDARD_PORTRAIT
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    mandatory_quality_fields: list[str] = Field(
        default_factory=lambda: list(CORE_MANDATORY_QUALITY_FIELDS)
    )
    is_active: bool = True

    @field_validator("mandatory_quality_fields")
    @classmethod
    def validate_quality_fields(cls, v: list[str]) -> list[str]:
        if not v:
            return list(CORE_MANDATORY_QUALITY_FIELDS)
        return normalize_and_validate_quality_fields(v)


class UpdateReportTemplateRequest(BaseModel):
    """Update payload for modifying a report template."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    layout_type: LayoutType | None = None
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    mandatory_quality_fields: list[str] | None = None
    is_active: bool | None = None

    @field_validator("mandatory_quality_fields")
    @classmethod
    def validate_quality_fields(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_and_validate_quality_fields(v)


class CreateReportTemplateVersionRequest(BaseModel):
    """Payload for creating a new revision version of an existing report template."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    layout_type: LayoutType | None = None
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    mandatory_quality_fields: list[str] | None = None
    is_active: bool = True

    @field_validator("mandatory_quality_fields")
    @classmethod
    def validate_quality_fields(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_and_validate_quality_fields(v)


class ReportTemplateResponse(BaseModel):
    """Public representation of a report template."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    code: str
    name: str
    version: int
    layout_type: str
    header_config: dict[str, Any] | None
    footer_config: dict[str, Any] | None
    mandatory_quality_fields: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportTemplateListResponse(BaseModel):
    """Paginated list of report templates."""

    items: list[ReportTemplateResponse]
    total: int
