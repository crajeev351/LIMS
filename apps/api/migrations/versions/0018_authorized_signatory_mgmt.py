"""L8.7 Authorized Signatory Management Schema.

Extends authorized_signatories with:
- signature_method, digital_signature_base64, stamp_image_url, stamp_image_hash
- status, revoked_by_user_id, revoked_at, revoked_reason

Creates report_template_signatories association table with PostgreSQL RLS
binding authorized signatories to report templates.

Revision ID: 0018_authorized_signatory_mgmt
Revises: 0017_report_template_config
Create Date: 2026-12-01 11:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0018_authorized_signatory_mgmt"
down_revision: str | None = "0017_report_template_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend existing authorized_signatories table
    op.add_column(
        "authorized_signatories",
        sa.Column(
            "signature_method",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'IMAGE_UPLOAD'"),
        ),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column("digital_signature_base64", sa.Text(), nullable=True),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column("stamp_image_url", sa.String(500), nullable=True),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column("stamp_image_hash", sa.String(64), nullable=True),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'ACTIVE'"),
        ),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "authorized_signatories",
        sa.Column("revoked_reason", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_auth_signatories_tenant_status",
        "authorized_signatories",
        ["tenant_id", "status"],
    )

    # Backfill status based on existing is_active flag
    op.execute(
        """
        UPDATE authorized_signatories
        SET status = CASE WHEN is_active THEN 'ACTIVE' ELSE 'INACTIVE' END;
        """
    )

    # 2. Create report_template_signatories association table
    op.create_table(
        "report_template_signatories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "signatory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("authorized_signatories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "is_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "assigned_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        ),
        sa.UniqueConstraint("template_id", "signatory_id", name="uq_report_template_signatory"),
    )

    op.create_index(
        "ix_report_template_signatories_tenant_id",
        "report_template_signatories",
        ["tenant_id"],
    )
    op.create_index(
        "ix_report_template_signatories_template_id",
        "report_template_signatories",
        ["template_id"],
    )
    op.create_index(
        "ix_report_template_signatories_signatory_id",
        "report_template_signatories",
        ["signatory_id"],
    )
    op.create_index(
        "ix_report_tpl_sig_tenant_tpl",
        "report_template_signatories",
        ["tenant_id", "template_id"],
    )

    # 3. Enable PostgreSQL RLS on report_template_signatories
    op.execute("ALTER TABLE report_template_signatories ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY report_template_signatories_tenant_isolation
        ON report_template_signatories
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS report_template_signatories_tenant_isolation ON report_template_signatories;"
    )
    op.execute("ALTER TABLE report_template_signatories DISABLE ROW LEVEL SECURITY;")

    op.drop_index("ix_report_tpl_sig_tenant_tpl", table_name="report_template_signatories")
    op.drop_index(
        "ix_report_template_signatories_signatory_id", table_name="report_template_signatories"
    )
    op.drop_index(
        "ix_report_template_signatories_template_id", table_name="report_template_signatories"
    )
    op.drop_index(
        "ix_report_template_signatories_tenant_id", table_name="report_template_signatories"
    )
    op.drop_table("report_template_signatories")

    op.drop_index("ix_auth_signatories_tenant_status", table_name="authorized_signatories")
    op.drop_column("authorized_signatories", "revoked_reason")
    op.drop_column("authorized_signatories", "revoked_at")
    op.drop_column("authorized_signatories", "revoked_by_user_id")
    op.drop_column("authorized_signatories", "status")
    op.drop_column("authorized_signatories", "stamp_image_hash")
    op.drop_column("authorized_signatories", "stamp_image_url")
    op.drop_column("authorized_signatories", "digital_signature_base64")
    op.drop_column("authorized_signatories", "signature_method")
