"""SQLAlchemy 2.x Domain Models for Datasheet Templates, Report Templates, Numbering Sequences, and Lab Settings."""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.reports.models import ReportSection

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DatasheetTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Datasheet Observation Parameters Definition and Layout Schema.

    Stores the structure of fields, observation rows, repeat specimen counts,
    and parameter bindings for datasheets. Master templates have tenant_id = NULL.
    """

    __tablename__ = "datasheet_templates"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master templates)",
    )
    master_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("master_tests.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Associated master test catalogue item",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Datasheet template code identifier (e.g. 'DS_CONC_CUBE_01')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Display title of the datasheet template",
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Template revision number",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active template status",
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Published status. Published templates are immutable.",
    )
    parameters: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Schema of parameters: [{id, label, symbol, field_type, unit_symbol, min, max, is_required, repeat_count}]",
    )
    calculation_bindings: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Mappings binding datasheet parameters to formula input parameters",
    )

    # Relationships
    master_test: Mapped[Any | None] = relationship(
        "MasterTest",
        foreign_keys=[master_test_id],
    )

    __table_args__ = (
        Index(
            "uq_datasheet_templates_system_code_version",
            "code",
            "version",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_datasheet_templates_tenant_code_version",
            "tenant_id",
            "code",
            "version",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class ReportTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Test Certificate and Report Layout Definition with Anti-Tamper Quality Invariants."""

    __tablename__ = "report_templates"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master templates)",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Report template code identifier (e.g. 'RPT_CIVIL_STD_01')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Descriptive report title",
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Template revision integer",
    )
    layout_type: Mapped[str] = mapped_column(
        String(50),
        default="STANDARD_PORTRAIT",
        server_default=text("'STANDARD_PORTRAIT'"),
        nullable=False,
        comment="Page orientation and layout architecture (STANDARD_PORTRAIT, COMPACT_LANDSCAPE, DETAILED_TABULAR)",
    )
    header_config: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Header configuration (logo placement, NABL emblem position, laboratory contact header)",
    )
    footer_config: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Footer configuration (signatories, pagination, standard legal disclaimer)",
    )
    mandatory_quality_fields: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Mandatory quality fields that CANNOT be omitted (e.g. ULR, Job Card, Sample ID, Test Date, Signatory)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active template status",
    )

    # Relationships
    sections: Mapped[list["ReportSection"]] = relationship(
        "app.modules.reports.models.ReportSection",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="app.modules.reports.models.ReportSection.sort_order",
    )

    __table_args__ = (
        Index(
            "uq_report_templates_system_code_version",
            "code",
            "version",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_report_templates_tenant_code_version",
            "tenant_id",
            "code",
            "version",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class NumberingSequence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Concurrency-Safe Server-Side Sequence Number Generator.

    Allocates sequential, unique identifiers using row-level locking (SELECT ... FOR UPDATE).
    Zero duplicate generation and zero reuse.
    """

    __tablename__ = "numbering_sequences"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Target business entity (SAMPLE, JOB_CARD, WORKSHEET, REPORT, INVOICE, RECEIPT)",
    )
    prefix: Mapped[str] = mapped_column(
        String(50),
        default="",
        server_default=text("''"),
        nullable=False,
        comment="Configurable sequence prefix (e.g. 'IMP/SMP/', 'IMP/RPT/2026/')",
    )
    suffix: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Optional sequence suffix",
    )
    current_number: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Latest allocated monotonic sequence integer",
    )
    padding_length: Mapped[int] = mapped_column(
        Integer,
        default=4,
        server_default=text("4"),
        nullable=False,
        comment="Zero-padding length (e.g. 4 -> 0001, 0002)",
    )
    reset_frequency: Mapped[str] = mapped_column(
        String(30),
        default="FINANCIAL_YEAR",
        server_default=text("'FINANCIAL_YEAR'"),
        nullable=False,
        comment="Periodic counter reset rule (FINANCIAL_YEAR, CALENDAR_YEAR, MONTHLY, NEVER)",
    )
    last_reset_year: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Year during which sequence was last reset",
    )
    last_reset_month: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Month (1-12) during which sequence was last reset",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active sequence configuration flag",
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Optional laboratory section assignment for section-specific sequences",
    )

    __table_args__ = (
        Index(
            "uq_numbering_sequences_tenant_entity",
            "tenant_id",
            "entity_type",
            unique=True,
        ),
    )


class LaboratoryOperationalSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory Facility General Operational Settings, Localization, and NABL Accreditation."""

    __tablename__ = "laboratory_operational_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    timezone: Mapped[str] = mapped_column(
        String(50),
        default="Asia/Kolkata",
        server_default=text("'Asia/Kolkata'"),
        nullable=False,
        comment="IANA timezone identifier",
    )
    date_format: Mapped[str] = mapped_column(
        String(20),
        default="YYYY-MM-DD",
        server_default=text("'YYYY-MM-DD'"),
        nullable=False,
        comment="Preferred display date format",
    )
    time_format: Mapped[str] = mapped_column(
        String(10),
        default="24H",
        server_default=text("'24H'"),
        nullable=False,
        comment="Time display format (12H or 24H)",
    )
    currency_code: Mapped[str] = mapped_column(
        String(10),
        default="INR",
        server_default=text("'INR'"),
        nullable=False,
        comment="ISO 4217 currency code",
    )
    financial_year_start_month: Mapped[int] = mapped_column(
        Integer,
        default=4,
        server_default=text("4"),
        nullable=False,
        comment="Starting calendar month of fiscal year (e.g. 4 for April)",
    )
    nabl_accreditation_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Official NABL certificate/accreditation number (e.g. TC-1234)",
    )
    nabl_valid_until: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Expiration date of current NABL accreditation cycle",
    )
    report_header_html: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Custom HTML content for official report letterhead",
    )
    report_footer_html: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Custom HTML content for official report footnote",
    )
    digital_signature_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether PDF reports require cryptographic digital signature",
    )
    qr_code_verification_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether public verification QR code is embedded in issued certificates",
    )
    custom_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
        comment="Extensible key-value laboratory configuration properties",
    )
    report_lab_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Report-facing laboratory display name (distinct from registered legal name)",
    )
    report_address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Report-facing laboratory physical testing facility address",
    )
    report_contact_email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Report-facing official customer service/inquiry email address",
    )
    report_contact_phone: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Report-facing official facility telephone number",
    )
    equipment_restriction_mode: Mapped[str] = mapped_column(
        String(30),
        default="BLOCK",
        server_default=text("'BLOCK'"),
        nullable=False,
        comment="Testing restriction enforcement on expired apparatus (BLOCK, REQUIRE_OVERRIDE, WARN)",
    )
    allow_custom_formula_overrides: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether platform permits laboratory-specific formula overrides",
    )

    __table_args__ = (
        Index(
            "uq_lab_operational_settings_tenant_lab",
            "tenant_id",
            "laboratory_id",
            unique=True,
        ),
    )


class ConfigurationAuditLog(UUIDPrimaryKeyMixin, Base):
    """Append-Only Configuration Audit Trail for Platform & Laboratory Technical Changes."""

    __tablename__ = "configuration_audit_logs"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for platform-wide changes, UUID for laboratory-specific changes)",
    )
    entity_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Target technical entity (MASTER_TEST, FORMULA, DATASHEET_TEMPLATE, REPORT_TEMPLATE, LAB_SETTINGS, SECTION, EQUIPMENT, PRICING, NUMBERING)",
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
        comment="Unique identifier of modified entity",
    )
    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Lifecycle mutation action (CREATE, UPDATE, DEACTIVATE, ENABLE, DISABLE, APPROVE, PUBLISH)",
    )
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who enacted the configuration revision",
    )
    before_state: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Entity state prior to mutation",
    )
    after_state: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Entity state after mutation",
    )
    change_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Mandatory engineering justification for configuration revision",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Client network IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Client user agent header",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
        index=True,
        comment="Immutable audit timestamp",
    )

    __table_args__ = (
        Index("ix_config_audit_tenant_time", "tenant_id", "created_at"),
        Index("ix_config_audit_entity", "entity_type", "entity_id"),
    )


class GlobalConfigurationVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Platform Master Configuration Release Snapshot (Level 1 Central Governance)."""

    __tablename__ = "global_configuration_versions"

    release_tag: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        comment="Platform release identifier (e.g. 'v1.0.0', '2026.1')",
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        unique=True,
        nullable=False,
        comment="Monotonic integer revision number",
    )
    manifest: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        comment="JSON manifest mapping entity IDs and published version hashes",
    )
    change_summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="High-level release notes and change descriptions",
    )
    published_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Platform administrator who published the bundle",
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
        comment="Timestamp of release publication",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational release status",
    )


class VoidedNumberRecord(UUIDPrimaryKeyMixin, Base):
    """Immutable Ledger of Cancelled or Voided Sequence Identifiers.

    Guarantees under ISO 17025 audit compliance that voided numbers are never recycled or reused.
    """

    __tablename__ = "voided_number_records"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Target business entity (SAMPLE, REPORT, INVOICE, JOB_CARD)",
    )
    allocated_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Specific allocated identifier code permanently retired",
    )
    voided_reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Mandatory reason for cancellation/voiding",
    )
    voided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Staff member who voided the record",
    )
    voided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
        comment="Timestamp when identifier was voided",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "uq_voided_number_records_tenant_entity_num",
            "tenant_id",
            "entity_type",
            "allocated_number",
            unique=True,
        ),
    )
