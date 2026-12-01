"""L8.5 Test Report Generation Engine Schema.

Creates tables for:
- test_reports: Master report record (one per job_card)
- test_report_versions: Immutable version snapshots with HTML, PDF, data snapshot
- report_sections: Configurable template sections
- authorized_signatories: Lab personnel authorized to sign reports per ISO 17025
- report_signatures: Digital signature audit trail for ISO 17025 compliance

Revision ID: 0016_reports_schema
Revises: 0015_add_remarks_to_formula_approvals
Create Date: 2026-11-30 11:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0016_reports_schema"
down_revision: str | None = "0015_add_remarks_to_formula_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. test_reports - Master report record
    op.create_table(
        "test_reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="Primary key UUID",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Tenant ID for RLS isolation (laboratory)",
        ),
        sa.Column(
            "job_card_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_cards.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Parent job card reference",
        ),
        sa.Column(
            "report_number",
            sa.String(100),
            nullable=False,
            comment="Human-readable report number (e.g. RPT-2025-000123)",
        ),
        sa.Column(
            "ulr_number",
            sa.String(100),
            nullable=False,
            unique=True,
            comment="Unique Lab Report number (e.g. ULR-TC1234-2025-000123)",
        ),
        sa.Column(
            "current_version_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Pointer to latest TestReportVersion ID",
        ),
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
            comment="Lifecycle status (DRAFT, PENDING_SIGNATORY, SIGNED, PENDING_RELEASE, RELEASED, REJECTED, AMENDED)",
        ),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Report template used for generation",
        ),
        sa.Column(
            "template_version",
            sa.Integer(),
            nullable=False,
            comment="Template version used at generation time",
        ),
        sa.Column(
            "generated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="User who triggered report generation",
        ),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp of first generation",
        ),
        sa.Column(
            "released_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="User who released the report (Lab Director/QM)",
        ),
        sa.Column(
            "released_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp of final release",
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
            comment="Customer for portal access via InwardEntry linkage",
        ),
        sa.Column(
            "notes",
            sa.Text(),
            nullable=True,
            comment="Internal notes on report",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_test_reports_tenant_job", "test_reports", ["tenant_id", "job_card_id"], unique=True
    )
    op.create_index("ix_test_reports_tenant_status", "test_reports", ["tenant_id", "status"])
    op.create_index("ix_test_reports_customer", "test_reports", ["customer_id"])

    # 2. authorized_signatories - Lab personnel authorized to sign (created before test_report_versions due to FK)
    op.create_table(
        "authorized_signatories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="Primary key UUID",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Tenant ID for RLS isolation (laboratory)",
        ),
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Linked employee user record",
        ),
        sa.Column(
            "designation",
            sa.String(100),
            nullable=False,
            comment="Official designation (e.g. 'Quality Manager', 'Technical Head', 'Lab Director')",
        ),
        sa.Column(
            "qualification",
            sa.Text(),
            nullable=True,
            comment="Educational/professional qualifications",
        ),
        sa.Column(
            "scope_category",
            sa.String(100),
            nullable=True,
            comment="Test category scope (e.g. 'CIVIL', 'MECHANICAL', 'CHEMICAL', 'ALL')",
        ),
        sa.Column(
            "scope_test_ids",
            postgresql.JSONB(),
            nullable=True,
            comment="Specific master_test IDs this signatory is authorized for (empty = all within category)",
        ),
        sa.Column(
            "digital_signature_url",
            sa.String(500),
            nullable=True,
            comment="S3 URL or base64 data URI of signature image",
        ),
        sa.Column(
            "digital_signature_hash",
            sa.String(64),
            nullable=True,
            comment="SHA256 of signature image for integrity",
        ),
        sa.Column(
            "valid_from",
            sa.Date(),
            nullable=False,
            comment="Signatory authorization start date",
        ),
        sa.Column(
            "valid_until",
            sa.Date(),
            nullable=True,
            comment="Signatory authorization expiry date (NULL = indefinite)",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="Active status",
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="User who approved this signatory (Lab Director/QM)",
        ),
        sa.Column(
            "approved_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp of approval",
        ),
        sa.Column(
            "approval_remarks",
            sa.Text(),
            nullable=True,
            comment="Approval notes",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_auth_signatories_tenant_employee",
        "authorized_signatories",
        ["tenant_id", "employee_id"],
    )
    op.create_index(
        "ix_auth_signatories_tenant_active", "authorized_signatories", ["tenant_id", "is_active"]
    )
    op.create_index(
        "ix_auth_signatories_validity", "authorized_signatories", ["valid_from", "valid_until"]
    )

    # 3. test_report_versions - Immutable version snapshots
    op.create_table(
        "test_report_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="Primary key UUID",
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Tenant ID for RLS isolation",
        ),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_reports.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Parent test report reference",
        ),
        sa.Column(
            "version_number",
            sa.Integer(),
            nullable=False,
            comment="Sequential version integer (1, 2, 3...)",
        ),
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
            comment="Version lifecycle (DRAFT, PENDING_SIGNATORY, SIGNED, PENDING_RELEASE, RELEASED, REJECTED)",
        ),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="RESTRICT"),
            nullable=False,
            comment="Template used for this version",
        ),
        sa.Column(
            "template_version",
            sa.Integer(),
            nullable=False,
            comment="Template version snapshot",
        ),
        sa.Column(
            "html_content",
            sa.Text(),
            nullable=False,
            comment="Full rendered HTML content for PDF generation and preview",
        ),
        sa.Column(
            "data_snapshot_json",
            postgresql.JSONB(),
            nullable=False,
            comment="Complete assembled data snapshot: datasheets, equipment, deviations, formulas, samples, quality invariants",
        ),
        sa.Column(
            "pdf_file_key",
            sa.String(500),
            nullable=True,
            comment="S3 object key for generated PDF (e.g. reports/tenant_xyz/report_abc/v1.pdf)",
        ),
        sa.Column(
            "pdf_hash_sha256",
            sa.String(64),
            nullable=True,
            comment="SHA256 hash of PDF content for integrity verification",
        ),
        sa.Column(
            "pdf_size_bytes",
            sa.Integer(),
            nullable=True,
            comment="PDF file size in bytes",
        ),
        sa.Column(
            "generation_duration_ms",
            sa.Integer(),
            nullable=True,
            comment="Report generation duration in milliseconds",
        ),
        sa.Column(
            "quality_invariants_validated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="Whether all quality invariants (ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY) passed validation",
        ),
        sa.Column(
            "validation_errors",
            postgresql.JSONB(),
            nullable=True,
            comment="Quality validation error messages if validation failed",
        ),
        sa.Column(
            "generated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="User who triggered this version generation",
        ),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
            comment="Timestamp when this version was generated",
        ),
        sa.Column(
            "signed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="Authorized signatory who signed this version",
        ),
        sa.Column(
            "signed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp of digital signature application",
        ),
        sa.Column(
            "signatory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("authorized_signatories.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
            comment="AuthorizedSignatory record used for signature",
        ),
        sa.Column(
            "released_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            comment="User who released this version",
        ),
        sa.Column(
            "released_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp of version release",
        ),
        sa.Column(
            "is_locked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="True if RELEASED - immutable, cannot be modified",
        ),
        sa.Column(
            "amendment_reason",
            sa.Text(),
            nullable=True,
            comment="Reason for amendment if this version amends a previous RELEASED version",
        ),
        sa.Column(
            "previous_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_report_versions.id", ondelete="SET NULL"),
            nullable=True,
            comment="Previous version ID if this is an amendment",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_unique_constraint(
        "uq_test_report_versions_report_version",
        "test_report_versions",
        ["report_id", "version_number"],
    )
    op.create_index(
        "ix_test_report_versions_report_status", "test_report_versions", ["report_id", "status"]
    )
    op.create_index(
        "ix_test_report_versions_tenant_generated",
        "test_report_versions",
        ["tenant_id", "generated_at"],
    )

    # 3. report_sections - Configurable template sections
    op.create_table(
        "report_sections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="Primary key UUID",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
            comment="Tenant ID for RLS isolation (NULL for platform master sections)",
        ),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Parent report template",
        ),
        sa.Column(
            "section_key",
            sa.String(100),
            nullable=False,
            comment="Machine key for section (e.g. 'HEADER', 'SAMPLE_INFO', 'TEST_RESULTS_TABLE', 'EQUIPMENT_USED', 'DEVIATIONS', 'FOOTER')",
        ),
        sa.Column(
            "display_name",
            sa.String(255),
            nullable=False,
            comment="Human-readable section title",
        ),
        sa.Column(
            "section_type",
            sa.String(50),
            nullable=False,
            comment="Section rendering type (STATIC_HTML, DYNAMIC_TABLE, SIGNATORY_BLOCK, QUALITY_INVARIANTS)",
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
            comment="Display order within template",
        ),
        sa.Column(
            "is_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="Whether section must appear in generated report",
        ),
        sa.Column(
            "config_json",
            postgresql.JSONB(),
            nullable=True,
            comment="Section-specific configuration (columns, data bindings, formatting rules)",
        ),
        sa.Column(
            "html_template",
            sa.Text(),
            nullable=True,
            comment="Jinja2 HTML template fragment for this section",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_unique_constraint(
        "uq_report_sections_template_key", "report_sections", ["template_id", "section_key"]
    )
    op.create_index(
        "ix_report_sections_template_order", "report_sections", ["template_id", "sort_order"]
    )

    # 4. report_signatures - Digital signature audit trail
    op.create_table(
        "report_signatures",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="Primary key UUID",
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Tenant ID for RLS isolation",
        ),
        sa.Column(
            "report_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_report_versions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Signed report version",
        ),
        sa.Column(
            "signatory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("authorized_signatories.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            comment="Authorized signatory who applied signature",
        ),
        sa.Column(
            "signature_image_url",
            sa.String(500),
            nullable=False,
            comment="S3 URL of signature image applied to this report",
        ),
        sa.Column(
            "signature_image_hash",
            sa.String(64),
            nullable=False,
            comment="SHA256 of signature image",
        ),
        sa.Column(
            "signed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
            comment="User who performed the signing action",
        ),
        sa.Column(
            "signed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
            comment="Exact signing timestamp",
        ),
        sa.Column(
            "ip_address",
            sa.String(50),
            nullable=True,
            comment="Signer IP address",
        ),
        sa.Column(
            "user_agent",
            sa.String(255),
            nullable=True,
            comment="Signer user agent",
        ),
        sa.Column(
            "is_valid",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="Signature validity (can be revoked if signatory authorization lapsed)",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_report_signatures_report_version", "report_signatures", ["report_version_id"]
    )
    op.create_index(
        "ix_report_signatures_signatory_time", "report_signatures", ["signatory_id", "signed_at"]
    )

    # 6. Enable Row-Level Security on all tables
    for table in [
        "test_reports",
        "test_report_versions",
        "report_sections",
        "authorized_signatories",
        "report_signatures",
    ]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            FOR ALL
            USING (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR tenant_id IS NULL
                OR current_setting('app.is_super_admin', true) = 'true'
            )
            WITH CHECK (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR tenant_id IS NULL
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )

    # 7. Add foreign key from test_reports.current_version_id to test_report_versions.id
    op.create_foreign_key(
        "fk_test_reports_current_version",
        "test_reports",
        "test_report_versions",
        ["current_version_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    # 1. Drop RLS policies and disable RLS
    for table in [
        "report_signatures",
        "authorized_signatories",
        "report_sections",
        "test_report_versions",
        "test_reports",
    ]:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table};")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    # 2. Drop foreign key
    op.drop_constraint("fk_test_reports_current_version", "test_reports", type_="foreignkey")

    # 3. Drop tables in reverse order
    op.drop_table("report_signatures")
    op.drop_table("authorized_signatories")
    op.drop_table("report_sections")
    op.drop_table("test_report_versions")
    op.drop_table("test_reports")
