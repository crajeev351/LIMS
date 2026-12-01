"""L8.11 Customer Portal Report Access, Delivery Logs & Verification Schema.

Creates:
- report_delivery_logs table capturing portal access, email/WhatsApp dispatch,
  signed PDF downloads, and customer receipt acknowledgements with PostgreSQL RLS.

Revision ID: 0022_report_delivery_portal
Revises: 0021_report_archival_versioning
Create Date: 2026-12-01 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0022_report_delivery_portal"
down_revision: str | None = "0021_report_archival_versioning"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report_delivery_logs",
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
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "report_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_report_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("delivery_channel", sa.String(40), nullable=False),
        sa.Column("delivery_status", sa.String(40), nullable=False),
        sa.Column("recipient_address", sa.String(255), nullable=True),
        sa.Column(
            "email_log_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("email_logs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "sent_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "acknowledged_by_portal_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_portal_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("client_ip", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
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
    )

    op.create_index("ix_report_delivery_logs_tenant_id", "report_delivery_logs", ["tenant_id"])
    op.create_index("ix_report_delivery_logs_report_id", "report_delivery_logs", ["report_id"])
    op.create_index(
        "ix_report_delivery_logs_report_version_id",
        "report_delivery_logs",
        ["report_version_id"],
    )
    op.create_index("ix_report_delivery_logs_customer_id", "report_delivery_logs", ["customer_id"])
    op.create_index(
        "ix_report_delivery_logs_tenant_report",
        "report_delivery_logs",
        ["tenant_id", "report_id"],
    )
    op.create_index(
        "ix_report_delivery_logs_customer_status",
        "report_delivery_logs",
        ["customer_id", "delivery_status"],
    )

    # PostgreSQL Row-Level Security isolation
    op.execute("ALTER TABLE report_delivery_logs ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY report_delivery_logs_tenant_isolation
        ON report_delivery_logs
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS report_delivery_logs_tenant_isolation ON report_delivery_logs;"
    )
    op.execute("ALTER TABLE report_delivery_logs DISABLE ROW LEVEL SECURITY;")

    op.drop_index("ix_report_delivery_logs_customer_status", table_name="report_delivery_logs")
    op.drop_index("ix_report_delivery_logs_tenant_report", table_name="report_delivery_logs")
    op.drop_index("ix_report_delivery_logs_customer_id", table_name="report_delivery_logs")
    op.drop_index("ix_report_delivery_logs_report_version_id", table_name="report_delivery_logs")
    op.drop_index("ix_report_delivery_logs_report_id", table_name="report_delivery_logs")
    op.drop_index("ix_report_delivery_logs_tenant_id", table_name="report_delivery_logs")
    op.drop_table("report_delivery_logs")
