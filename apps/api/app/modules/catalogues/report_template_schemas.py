"""Pydantic v2 validation schemas for Report Template Definitions, Categories, Inheritance, and Preview (L8.6)."""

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
    "sample_ids": "SAMPLE_ID",
    "sample_code": "SAMPLE_ID",
    "sample_no": "SAMPLE_ID",
    "test_date": "TEST_DATE",
    "test_dates": "TEST_DATE",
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


class WatermarkConfigSchema(BaseModel):
    """Configurable watermark overlay settings for draft, copy, or controlled reports."""

    enabled: bool = False
    text: str | None = None
    opacity: float = Field(default=0.12, ge=0.02, le=0.9)
    angle_deg: int = Field(default=-35, ge=-90, le=90)
    show_on_draft_only: bool = True

    model_config = ConfigDict(extra="allow")


class MandatoryStatementItem(BaseModel):
    """Configurable legal/accreditation statement block."""

    code: str = Field(..., min_length=2, max_length=100)
    text: str = Field(..., min_length=2)
    is_required: bool = True

    model_config = ConfigDict(extra="ignore")


class PlaceholderDefinition(BaseModel):
    """Metadata description of a template placeholder."""

    key: str
    aliases: list[str] = Field(default_factory=list)
    label: str
    source_path: str
    description: str | None = None


class ReportTemplateCategoryResponse(BaseModel):
    """Public response for a report template category definition."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    code: str
    display_name: str
    description: str | None
    required_placeholders: list[dict[str, Any]]
    optional_placeholders: list[dict[str, Any]]
    default_mandatory_statements: list[dict[str, Any]]
    sample_preview_data: dict[str, Any]
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreateReportTemplateCategoryRequest(BaseModel):
    """Create a custom report template category."""

    code: str = Field(..., min_length=2, max_length=100, pattern=r"^[A-Z0-9_]+$")
    display_name: str = Field(..., min_length=2, max_length=255)
    description: str | None = None
    required_placeholders: list[dict[str, Any]] = Field(default_factory=list)
    optional_placeholders: list[dict[str, Any]] = Field(default_factory=list)
    default_mandatory_statements: list[dict[str, Any]] = Field(default_factory=list)
    sample_preview_data: dict[str, Any] = Field(default_factory=dict)
    display_order: int = 0
    is_active: bool = True


class UpdateReportTemplateCategoryRequest(BaseModel):
    """Update a report template category."""

    display_name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    required_placeholders: list[dict[str, Any]] | None = None
    optional_placeholders: list[dict[str, Any]] | None = None
    default_mandatory_statements: list[dict[str, Any]] | None = None
    sample_preview_data: dict[str, Any] | None = None
    display_order: int | None = None
    is_active: bool | None = None


class TemplateMetadataOptionsResponse(BaseModel):
    """Dynamic configuration metadata options for report templates (zero hardcoding)."""

    categories: list[ReportTemplateCategoryResponse]
    paper_sizes: list[dict[str, Any]]
    orientations: list[dict[str, Any]]
    layout_types: list[dict[str, Any]]
    template_statuses: list[dict[str, Any]]
    section_types: list[dict[str, Any]]


class CreateReportTemplateRequest(BaseModel):
    """Creation payload for a new version-1 report template."""

    code: str = Field(..., min_length=2, max_length=100, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(..., min_length=2, max_length=255)
    category: str = Field(default="TEST_REPORT", min_length=2, max_length=100)
    parent_template_id: uuid.UUID | None = None
    layout_type: LayoutType = LayoutType.STANDARD_PORTRAIT
    paper_size: str = Field(default="A4", min_length=2, max_length=30)
    orientation: str = Field(default="PORTRAIT", min_length=2, max_length=20)
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    watermark_config: WatermarkConfigSchema | dict[str, Any] | None = None
    mandatory_statements: list[MandatoryStatementItem | dict[str, Any]] | None = None
    body_template_html: str | None = None
    styles_css: str | None = None
    placeholder_schema: dict[str, Any] | None = None
    status: str = Field(default="DRAFT", min_length=2, max_length=30)
    is_default: bool = False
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
    category: str | None = Field(default=None, min_length=2, max_length=100)
    parent_template_id: uuid.UUID | None = None
    layout_type: LayoutType | None = None
    paper_size: str | None = Field(default=None, min_length=2, max_length=30)
    orientation: str | None = Field(default=None, min_length=2, max_length=20)
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    watermark_config: WatermarkConfigSchema | dict[str, Any] | None = None
    mandatory_statements: list[MandatoryStatementItem | dict[str, Any]] | None = None
    body_template_html: str | None = None
    styles_css: str | None = None
    placeholder_schema: dict[str, Any] | None = None
    status: str | None = Field(default=None, min_length=2, max_length=30)
    is_default: bool | None = None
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
    category: str | None = Field(default=None, min_length=2, max_length=100)
    parent_template_id: uuid.UUID | None = None
    layout_type: LayoutType | None = None
    paper_size: str | None = Field(default=None, min_length=2, max_length=30)
    orientation: str | None = Field(default=None, min_length=2, max_length=20)
    header_config: HeaderConfigSchema | dict[str, Any] | None = None
    footer_config: FooterConfigSchema | dict[str, Any] | None = None
    watermark_config: WatermarkConfigSchema | dict[str, Any] | None = None
    mandatory_statements: list[MandatoryStatementItem | dict[str, Any]] | None = None
    body_template_html: str | None = None
    styles_css: str | None = None
    placeholder_schema: dict[str, Any] | None = None
    status: str | None = Field(default=None, min_length=2, max_length=30)
    is_default: bool | None = None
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
    category: str
    parent_template_id: uuid.UUID | None = None
    version: int
    layout_type: str
    paper_size: str
    orientation: str
    header_config: dict[str, Any] | None
    footer_config: dict[str, Any] | None
    watermark_config: dict[str, Any] | None = None
    mandatory_statements: list[dict[str, Any]] | None = None
    body_template_html: str | None = None
    styles_css: str | None = None
    placeholder_schema: dict[str, Any] | None = None
    mandatory_quality_fields: list[str]
    status: str
    is_default: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportTemplateListResponse(BaseModel):
    """Paginated list of report templates."""

    items: list[ReportTemplateResponse]
    total: int


class ValidatePlaceholdersRequest(BaseModel):
    """Request to validate template HTML syntax and required category placeholders."""

    category: str = "TEST_REPORT"
    mandatory_quality_fields: list[str] = Field(
        default_factory=lambda: list(CORE_MANDATORY_QUALITY_FIELDS)
    )
    body_template_html: str | None = None
    custom_header_html: str | None = None
    custom_footer_html: str | None = None
    placeholder_schema: dict[str, Any] | None = None
    sections: list[dict[str, Any]] | None = None
    strict_html_placeholders: bool = False


class PlaceholderValidationResult(BaseModel):
    """Validation outcome for placeholders and Jinja2 syntax."""

    is_valid: bool
    category: str
    required_placeholders: list[str]
    detected_placeholders: list[str]
    missing_placeholders: list[str]
    syntax_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ResolvedReportTemplateResponse(BaseModel):
    """Effective report template configuration after traversing parent inheritance."""

    template: ReportTemplateResponse
    inheritance_chain: list[uuid.UUID]
    effective_category: str
    effective_layout_type: str
    effective_paper_size: str
    effective_orientation: str
    effective_header_config: dict[str, Any]
    effective_footer_config: dict[str, Any]
    effective_watermark_config: dict[str, Any]
    effective_mandatory_statements: list[dict[str, Any]]
    effective_mandatory_quality_fields: list[str]
    effective_body_template_html: str | None
    effective_styles_css: str | None
    effective_placeholder_schema: dict[str, Any]


class ReportTemplatePreviewRequest(BaseModel):
    """Optional transient overrides and custom sample data for live template preview."""

    overrides: UpdateReportTemplateRequest | None = None
    sample_data: dict[str, Any] | None = None
    include_draft_watermark: bool = True


class ReportTemplatePreviewResponse(BaseModel):
    """Rendered HTML preview response with placeholder validation report."""

    template_id: uuid.UUID
    template_code: str
    template_version: int
    category: str
    inheritance_chain: list[uuid.UUID]
    rendered_html: str
    sample_data_used: dict[str, Any]
    validation: PlaceholderValidationResult


class UpsertReportSectionRequest(BaseModel):
    """Create or update a configurable report template section."""

    section_key: str = Field(..., min_length=2, max_length=100, pattern=r"^[A-Z0-9_]+$")
    display_name: str = Field(..., min_length=2, max_length=255)
    section_type: str = Field(..., min_length=2, max_length=50)
    sort_order: int = 0
    is_required: bool = True
    config_json: dict[str, Any] | None = None
    html_template: str | None = None


class ReportSectionConfigResponse(BaseModel):
    """Public response for a configured report template section."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    template_id: uuid.UUID
    section_key: str
    display_name: str
    section_type: str
    sort_order: int
    is_required: bool
    config_json: dict[str, Any] | None
    html_template: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
