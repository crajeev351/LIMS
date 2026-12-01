"""L8.12 Notification & Escalation Pipeline Schema.

Extends existing `in_app_notifications` table with severity, role targeting, entity linkage,
channels, and read attribution; and creates `escalation_logs` table with PostgreSQL RLS.

Revision ID: 0023_notification_escalation_pipeline
Revises: 0022_report_delivery_portal
Create Date: 2026-12-01 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0023_notification_escalation_pipeline"
down_revision: str | None = "0022_report_delivery_portal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend existing in_app_notifications table with L8.12 multi-channel & escalation columns
    op.alter_column(
        "in_app_notifications",
        "event_code",
        existing_type=sa.String(50),
        type_=sa.String(80),
        nullable=False,
    )
    op.add_column(
        "in_app_notifications",
        sa.Column("target_role_code", sa.String(60), nullable=True),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column(
            "severity",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'INFO'"),
        ),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column("entity_type", sa.String(60), nullable=True),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column(
            "channels_dispatched",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "in_app_notifications",
        sa.Column(
            "read_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_in_app_notifications_event_code",
        "in_app_notifications",
        ["event_code"],
    )
    op.create_index(
        "ix_in_app_notifications_entity_id",
        "in_app_notifications",
        ["entity_id"],
    )

    # 2. Create escalation_logs table
    op.create_table(
        "escalation_logs",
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
        sa.Column("rule_code", sa.String(80), nullable=False),
        sa.Column("escalation_level", sa.String(30), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_reference", sa.String(120), nullable=True),
        sa.Column("current_status", sa.String(40), nullable=False),
        sa.Column("threshold_hours", sa.Integer(), nullable=False),
        sa.Column("elapsed_hours", sa.Float(), nullable=False),
        sa.Column("escalated_to_role", sa.String(60), nullable=False),
        sa.Column(
            "escalated_to_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "triggered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "notification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("in_app_notifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "email_log_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("email_logs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "channels_dispatched",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "is_resolved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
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
    op.create_index("ix_escalation_logs_tenant_id", "escalation_logs", ["tenant_id"])
    op.create_index("ix_escalation_logs_rule_code", "escalation_logs", ["rule_code"])
    op.create_index("ix_escalation_logs_entity_id", "escalation_logs", ["entity_id"])
    op.create_index("ix_escalation_logs_is_resolved", "escalation_logs", ["is_resolved"])
    op.create_index(
        "ix_escalation_logs_tenant_entity",
        "escalation_logs",
        ["tenant_id", "entity_type", "entity_id"],
    )
    op.create_index(
        "ix_escalation_logs_tenant_resolved",
        "escalation_logs",
        ["tenant_id", "is_resolved"],
    )

    op.execute("ALTER TABLE escalation_logs ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY escalation_logs_tenant_isolation
        ON escalation_logs
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS escalation_logs_tenant_isolation ON escalation_logs;")
    op.execute("ALTER TABLE escalation_logs DISABLE ROW LEVEL SECURITY;")

    op.drop_index("ix_escalation_logs_tenant_resolved", table_name="escalation_logs")
    op.drop_index("ix_escalation_logs_tenant_entity", table_name="escalation_logs")
    op.drop_index("ix_escalation_logs_is_resolved", table_name="escalation_logs")
    op.drop_index("ix_escalation_logs_entity_id", table_name="escalation_logs")
    op.drop_index("ix_escalation_logs_rule_code", table_name="escalation_logs")
    op.drop_index("ix_escalation_logs_tenant_id", table_name="escalation_logs")
    op.drop_table("escalation_logs")

    op.drop_index("ix_in_app_notifications_entity_id", table_name="in_app_notifications")
    op.drop_index("ix_in_app_notifications_event_code", table_name="in_app_notifications")
    op.drop_column("in_app_notifications", "read_by_user_id")
    op.drop_column("in_app_notifications", "metadata_json")
    op.drop_column("in_app_notifications", "channels_dispatched")
    op.drop_column("in_app_notifications", "entity_id")
    op.drop_column("in_app_notifications", "entity_type")
    op.drop_column("in_app_notifications", "severity")
    op.drop_column("in_app_notifications", "target_role_code")
    op.alter_column(
        "in_app_notifications",
        "event_code",
        existing_type=sa.String(80),
        type_=sa.String(50),
        nullable=False,
    )
