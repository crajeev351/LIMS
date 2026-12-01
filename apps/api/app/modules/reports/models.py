"""SQLAlchemy 2.x Domain Models for Test Report Generation, Versioning, and Authorized Signatories.

Implements immutable versioning pattern matching DatasheetRecordVersion/FormulaVersion.
Quality invariants: ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY.
"""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.configuration.models import ReportTemplate


class TestReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Test Report Master Record.

    One report per job_card. Contains latest version pointer and overall status.
    RLS via tenant_id (laboratory).
    """

    __tablename__ = "test_reports"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation (laboratory)",
    )
    job_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_cards.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent job card reference",
    )
    report_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Human-readable report number (e.g. RPT-2025-000123)",
    )
    ulr_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
        comment="Unique Lab Report number (e.g. ULR-TC1234-2025-000123)",
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="Pointer to latest TestReportVersion ID",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        nullable=False,
        index=True,
        comment="Lifecycle status (DRAFT, PENDING_SIGNATORY, SIGNED, PENDING_RELEASE, RELEASED, REJECTED, AMENDED)",
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("report_templates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Report template used for generation",
    )
    template_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Template version used at generation time",
    )
    generated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who triggered report generation",
    )
    generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of first generation",
    )
    released_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who released the report (Lab Director/QM)",
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of final release",
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Customer for portal access via InwardEntry linkage",
    )
    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Internal notes on report",
    )

    # Relationships
    versions: Mapped[list["TestReportVersion"]] = relationship(
        "TestReportVersion",
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="TestReportVersion.version_number.desc()",
    )
    job_card: Mapped[Any] = relationship(
        "JobCard",
        foreign_keys=[job_card_id],
    )
    template: Mapped["ReportTemplate"] = relationship(
        "ReportTemplate",
        foreign_keys=[template_id],
    )
    customer: Mapped[Any | None] = relationship(
        "Customer",
        foreign_keys=[customer_id],
    )

    __table_args__ = (
        Index("ix_test_reports_tenant_job", "tenant_id", "job_card_id", unique=True),
        Index("ix_test_reports_tenant_status", "tenant_id", "status"),
        Index("ix_test_reports_customer", "customer_id"),
    )


class TestReportVersion(UUIDPrimaryKeyMixin, Base):
    """Immutable Test Report Version Snapshot.

    Matches DatasheetRecordVersion/FormulaVersion pattern.
    Contains complete data snapshot, rendered HTML, PDF reference, and approval state.
    """

    __tablename__ = "test_report_versions"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_reports.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent test report reference",
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Sequential version integer (1, 2, 3...)",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        nullable=False,
        index=True,
        comment="Version lifecycle (DRAFT, PENDING_SIGNATORY, SIGNED, PENDING_RELEASE, RELEASED, REJECTED)",
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("report_templates.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Template used for this version",
    )
    template_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Template version snapshot",
    )
    html_content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Full rendered HTML content for PDF generation and preview",
    )
    data_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Complete assembled data snapshot: datasheets, equipment, deviations, formulas, samples, quality invariants",
    )
    pdf_file_key: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="S3 object key for generated PDF (e.g. reports/tenant_xyz/report_abc/v1.pdf)",
    )
    pdf_hash_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="SHA256 hash of PDF content for integrity verification",
    )
    pdf_size_bytes: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="PDF file size in bytes",
    )
    generation_duration_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Report generation duration in milliseconds",
    )
    quality_invariants_validated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether all quality invariants (ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY) passed validation",
    )
    validation_errors: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Quality validation error messages if validation failed",
    )
    generated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who triggered this version generation",
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
        comment="Timestamp when this version was generated",
    )
    signed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Authorized signatory who signed this version",
    )
    signed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of digital signature application",
    )
    signatory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("authorized_signatories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="AuthorizedSignatory record used for signature",
    )
    released_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who released this version",
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of version release",
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True if RELEASED - immutable, cannot be modified",
    )
    amendment_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Reason for amendment if this version amends a previous RELEASED version",
    )
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_report_versions.id", ondelete="SET NULL"),
        nullable=True,
        comment="Previous version ID if this is an amendment",
    )

    # Relationships
    report: Mapped["TestReport"] = relationship(
        "TestReport",
        back_populates="versions",
    )
    template: Mapped["ReportTemplate"] = relationship(
        "ReportTemplate",
        foreign_keys=[template_id],
    )
    signatory: Mapped["AuthorizedSignatory | None"] = relationship(
        "AuthorizedSignatory",
        foreign_keys=[signatory_id],
    )
    previous_version: Mapped["TestReportVersion | None"] = relationship(
        "TestReportVersion",
        remote_side="TestReportVersion.id",
        foreign_keys=[previous_version_id],
    )

    __table_args__ = (
        UniqueConstraint(
            "report_id", "version_number", name="uq_test_report_versions_report_version"
        ),
        Index("ix_test_report_versions_report_status", "report_id", "status"),
        Index("ix_test_report_versions_tenant_generated", "tenant_id", "generated_at"),
    )


class ReportSection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable Report Section Definition.

    Defines reusable sections that compose a report template (header, body tables, footer).
    Allows template customization without code changes.
    """

    __tablename__ = "report_sections"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master sections)",
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("report_templates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent report template",
    )
    section_key: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Machine key for section (e.g. 'HEADER', 'SAMPLE_INFO', 'TEST_RESULTS_TABLE', 'EQUIPMENT_USED', 'DEVIATIONS', 'FOOTER')",
    )
    display_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Human-readable section title",
    )
    section_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Section rendering type (STATIC_HTML, DYNAMIC_TABLE, SIGNATORY_BLOCK, QUALITY_INVARIANTS)",
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Display order within template",
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether section must appear in generated report",
    )
    config_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Section-specific configuration (columns, data bindings, formatting rules)",
    )
    html_template: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Jinja2 HTML template fragment for this section",
    )

    # Relationships
    template: Mapped["ReportTemplate"] = relationship(
        "app.modules.configuration.models.ReportTemplate",
        foreign_keys=[template_id],
    )

    __table_args__ = (
        UniqueConstraint("template_id", "section_key", name="uq_report_sections_template_key"),
        Index("ix_report_sections_template_order", "template_id", "sort_order"),
    )


class AuthorizedSignatory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authorized Signatory for Test Reports.

    Laboratory personnel authorized to sign test reports per ISO 17025.
    Includes digital signature image, scope, and validity period.
    """

    __tablename__ = "authorized_signatories"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation (laboratory)",
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Linked employee user record",
    )
    designation: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Official designation (e.g. 'Quality Manager', 'Technical Head', 'Lab Director')",
    )
    qualification: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Educational/professional qualifications",
    )
    scope_category: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Test category scope (e.g. 'CIVIL', 'MECHANICAL', 'CHEMICAL', 'ALL')",
    )
    scope_test_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Specific master_test IDs this signatory is authorized for (empty = all within category)",
    )
    digital_signature_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="S3 URL or base64 data URI of signature image",
    )
    digital_signature_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="SHA256 of signature image for integrity",
    )
    valid_from: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Signatory authorization start date",
    )
    valid_until: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Signatory authorization expiry date (NULL = indefinite)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active status",
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who approved this signatory (Lab Director/QM)",
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of approval",
    )
    approval_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Approval notes",
    )

    # Relationships
    employee: Mapped[Any] = relationship(
        "User",
        foreign_keys=[employee_id],
    )
    approved_by: Mapped[Any | None] = relationship(
        "User",
        foreign_keys=[approved_by_user_id],
    )

    __table_args__ = (
        Index("ix_auth_signatories_tenant_employee", "tenant_id", "employee_id"),
        Index("ix_auth_signatories_tenant_active", "tenant_id", "is_active"),
        Index("ix_auth_signatories_validity", "valid_from", "valid_until"),
    )


class ReportSignature(UUIDPrimaryKeyMixin, Base):
    """Digital Signature Record for Test Report Versions.

    Links report version, signatory, signature image, and timestamp.
    Immutable audit trail for ISO 17025 compliance.
    """

    __tablename__ = "report_signatures"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    report_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_report_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Signed report version",
    )
    signatory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("authorized_signatories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Authorized signatory who applied signature",
    )
    signature_image_url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="S3 URL of signature image applied to this report",
    )
    signature_image_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="SHA256 of signature image",
    )
    signed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        comment="User who performed the signing action",
    )
    signed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
        comment="Exact signing timestamp",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Signer IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Signer user agent",
    )
    is_valid: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Signature validity (can be revoked if signatory authorization lapsed)",
    )

    # Relationships
    report_version: Mapped["TestReportVersion"] = relationship(
        "TestReportVersion",
        foreign_keys=[report_version_id],
    )
    signatory: Mapped["AuthorizedSignatory"] = relationship(
        "AuthorizedSignatory",
        foreign_keys=[signatory_id],
    )
    signed_by: Mapped[Any] = relationship(
        "User",
        foreign_keys=[signed_by_user_id],
    )

    __table_args__ = (
        Index("ix_report_signatures_report_version", "report_version_id"),
        Index("ix_report_signatures_signatory_time", "signatory_id", "signed_at"),
    )
