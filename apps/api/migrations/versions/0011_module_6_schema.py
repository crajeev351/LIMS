"""Module 6 Schema Migration: Test Request Management, Test Scheduling, Technician Assignment, and Job Cards.

Revision ID: 0011_module_6_schema
Revises: 0010_label_formats_master
Create Date: 2026-11-24 12:00:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0011_module_6_schema"
down_revision: str | None = "0010_label_formats_master"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 0. Enable btree_gist for exclusion constraints
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")

    # --------------------------------------------------------------------------
    # 1. Dynamic Configuration & Master Tables
    # --------------------------------------------------------------------------

    op.create_table(
        "workflow_state_definitions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("workflow_code", sa.String(50), nullable=False),
        sa.Column("state_code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("color_code", sa.String(30), server_default=sa.text("'slate'"), nullable=False),
        sa.Column("is_terminal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("locks_editing", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "counts_as_overdue", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "counts_as_completed", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("allows_handover", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "allows_scheduling", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("custom_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_state_definitions")),
    )
    op.create_index(
        "ix_workflow_states_unique_tenant_code",
        "workflow_state_definitions",
        ["tenant_id", "workflow_code", "state_code"],
        unique=True,
    )
    op.create_index(
        "ix_workflow_states_code_order",
        "workflow_state_definitions",
        ["workflow_code", "display_order"],
    )

    op.create_table(
        "workflow_transitions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("workflow_code", sa.String(50), nullable=False),
        sa.Column("from_state_code", sa.String(50), nullable=False),
        sa.Column("to_state_code", sa.String(50), nullable=False),
        sa.Column("transition_name", sa.String(100), nullable=False),
        sa.Column("required_permission", sa.String(100), nullable=True),
        sa.Column("requires_reason", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("validation_hook", sa.String(100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_transitions")),
    )
    op.create_index(
        "ix_workflow_transitions_lookup",
        "workflow_transitions",
        ["workflow_code", "from_state_code", "to_state_code"],
    )

    op.create_table(
        "priority_definitions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("weight", sa.Integer(), server_default=sa.text("2"), nullable=False),
        sa.Column("color_code", sa.String(30), server_default=sa.text("'blue'"), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_priority_definitions")),
    )
    op.create_index(
        "ix_priority_definitions_tenant_code",
        "priority_definitions",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "reason_catalogue",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "requires_explanation", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reason_catalogue")),
    )
    op.create_index(
        "ix_reason_catalogue_lookup",
        "reason_catalogue",
        ["tenant_id", "category", "code"],
        unique=True,
    )

    op.create_table(
        "scheduling_settings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "working_days",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[1, 2, 3, 4, 5, 6]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "working_hours_start", sa.String(10), server_default=sa.text("'09:00'"), nullable=False
        ),
        sa.Column(
            "working_hours_end", sa.String(10), server_default=sa.text("'18:00'"), nullable=False
        ),
        sa.Column(
            "calendar_slot_granularity_minutes",
            sa.Integer(),
            server_default=sa.text("30"),
            nullable=False,
        ),
        sa.Column(
            "default_schedule_buffer_minutes",
            sa.Integer(),
            server_default=sa.text("15"),
            nullable=False,
        ),
        sa.Column(
            "daily_job_card_run_time",
            sa.String(10),
            server_default=sa.text("'18:00'"),
            nullable=False,
        ),
        sa.Column(
            "daily_job_card_grouping_mode",
            sa.String(30),
            server_default=sa.text("'TECHNICIAN_WISE'"),
            nullable=False,
        ),
        sa.Column(
            "workload_band_low_threshold", sa.Integer(), server_default=sa.text("3"), nullable=False
        ),
        sa.Column(
            "workload_band_high_threshold",
            sa.Integer(),
            server_default=sa.text("7"),
            nullable=False,
        ),
        sa.Column(
            "overdue_grace_hours", sa.Integer(), server_default=sa.text("24"), nullable=False
        ),
        sa.Column(
            "reminder_offset_hours", sa.Integer(), server_default=sa.text("4"), nullable=False
        ),
        sa.Column(
            "enforce_technician_competencies",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "allow_conflict_overrides", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "default_job_card_paper_size",
            sa.String(20),
            server_default=sa.text("'A4'"),
            nullable=False,
        ),
        sa.Column("suggestion_weights", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduling_settings")),
    )
    op.create_index(
        "ix_scheduling_settings_tenant", "scheduling_settings", ["tenant_id"], unique=True
    )

    op.create_table(
        "laboratory_holidays",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("holiday_name", sa.String(100), nullable=False),
        sa.Column("is_half_day", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratory_holidays")),
    )
    op.create_index(
        "ix_lab_holidays_tenant_date",
        "laboratory_holidays",
        ["tenant_id", "holiday_date"],
        unique=True,
    )

    op.create_table(
        "technician_unavailability",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "unavailability_type", sa.String(30), server_default=sa.text("'LEAVE'"), nullable=False
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_technician_unavailability")),
    )
    op.create_index(
        "ix_tech_unavail_range",
        "technician_unavailability",
        ["tenant_id", "user_id", "start_time", "end_time"],
    )

    op.create_table(
        "test_specimen_mapping_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("rule_code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_specimen_mapping_rules")),
    )
    op.create_index(
        "ix_specimen_mapping_tenant_code",
        "test_specimen_mapping_rules",
        ["tenant_id", "rule_code"],
        unique=True,
    )

    op.create_table(
        "job_card_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("template_name", sa.String(100), nullable=False),
        sa.Column(
            "layout_type", sa.String(30), server_default=sa.text("'STANDARD'"), nullable=False
        ),
        sa.Column("paper_size", sa.String(20), server_default=sa.text("'A4'"), nullable=False),
        sa.Column("fields_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_card_templates")),
    )

    op.create_table(
        "notification_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("event_code", sa.String(50), nullable=False),
        sa.Column("channel", sa.String(20), server_default=sa.text("'IN_APP'"), nullable=False),
        sa.Column("title_template", sa.String(200), nullable=False),
        sa.Column("body_template", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_templates")),
    )
    op.create_index(
        "ix_notif_template_tenant_event_chan",
        "notification_templates",
        ["tenant_id", "event_code", "channel"],
    )

    op.create_table(
        "in_app_notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "recipient_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_code", sa.String(50), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("action_url", sa.String(255), nullable=True),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_in_app_notifications")),
    )
    op.create_index(
        "ix_in_app_notif_unread",
        "in_app_notifications",
        ["tenant_id", "recipient_user_id", "is_read"],
    )

    # --------------------------------------------------------------------------
    # 2. Core Spec Tables (17 entities)
    # --------------------------------------------------------------------------

    op.create_table(
        "test_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "inward_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_entries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("request_number", sa.String(60), nullable=False),
        sa.Column("status", sa.String(50), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column(
            "verified_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "rejection_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rejection_remarks", sa.Text(), nullable=True),
        sa.Column(
            "hold_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("hold_remarks", sa.Text(), nullable=True),
        sa.Column("required_completion_date", sa.Date(), nullable=True),
        sa.Column("amendment_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_requests")),
    )
    op.create_index(
        "ix_test_requests_tenant_number",
        "test_requests",
        ["tenant_id", "request_number"],
        unique=True,
    )
    op.create_index("ix_test_requests_tenant_status", "test_requests", ["tenant_id", "status"])
    op.create_index("ix_test_requests_inward_entry", "test_requests", ["inward_entry_id"])

    op.create_table(
        "test_request_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "inward_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_items.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "inward_requested_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_requested_tests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lab_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_method_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_methods.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "test_standard_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_standards.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "confirmed_section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "is_sample_suitable", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "quantity_confirmed", sa.Numeric(10, 2), server_default=sa.text("1.00"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_request_items")),
    )
    op.create_index(
        "ix_request_items_sample_test", "test_request_items", ["sample_id", "lab_test_id"]
    )

    op.create_table(
        "test_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("test_id_number", sa.String(60), nullable=False),
        sa.Column(
            "test_request_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_request_items.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "inward_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_entries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "lab_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "pinned_catalogue_version", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column(
            "pinned_method_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_methods.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pinned_method_revision", sa.String(50), nullable=True),
        sa.Column(
            "pinned_standard_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_standards.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pinned_standard_revision", sa.String(50), nullable=True),
        sa.Column(
            "pinned_formula_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("calculation_formulas.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pinned_formula_version", sa.Integer(), nullable=True),
        sa.Column(
            "pinned_datasheet_template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pinned_datasheet_template_version", sa.Integer(), nullable=True),
        sa.Column(
            "pinned_report_template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pinned_report_template_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(50), server_default=sa.text("'CREATED'"), nullable=False),
        sa.Column(
            "specimen_mapping_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_specimen_mapping_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("priority", sa.String(30), server_default=sa.text("'NORMAL'"), nullable=False),
        sa.Column("is_retest", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "parent_test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "retest_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_records")),
    )
    op.create_index(
        "ix_test_records_tenant_number",
        "test_records",
        ["tenant_id", "test_id_number"],
        unique=True,
    )
    op.create_index("ix_test_records_tenant_status", "test_records", ["tenant_id", "status"])
    op.create_index("ix_test_records_section_date", "test_records", ["tenant_id", "section_id"])

    op.create_table(
        "test_record_samples",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("specimen_sub_index", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "contribution_role", sa.String(30), server_default=sa.text("'PRIMARY'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_record_samples")),
    )
    op.create_index(
        "ix_test_rec_sample_unique",
        "test_record_samples",
        ["test_record_id", "sample_id", "specimen_sub_index"],
        unique=True,
    )

    op.create_table(
        "test_schedule",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.String(10), nullable=False),
        sa.Column("end_time", sa.String(10), nullable=False),
        sa.Column("expected_duration_minutes", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(30), server_default=sa.text("'NORMAL'"), nullable=False),
        sa.Column("status", sa.String(50), server_default=sa.text("'SCHEDULED'"), nullable=False),
        sa.Column("requested_completion_date", sa.Date(), nullable=True),
        sa.Column("planned_completion_date", sa.Date(), nullable=False),
        sa.Column("actual_completion_date", sa.Date(), nullable=True),
        sa.Column(
            "assigned_technician_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "assigned_reviewer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "assigned_equipment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("instruments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("schedule_remarks", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_schedule")),
    )
    op.create_index(
        "ix_test_schedule_record_unique", "test_schedule", ["test_record_id"], unique=True
    )
    op.create_index(
        "ix_test_schedule_lookup", "test_schedule", ["tenant_id", "section_id", "scheduled_date"]
    )
    op.create_index(
        "ix_test_schedule_tech_date",
        "test_schedule",
        ["tenant_id", "assigned_technician_id", "scheduled_date"],
    )

    op.create_table(
        "test_schedule_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_schedule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_schedule.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("change_type", sa.String(30), nullable=False),
        sa.Column("previous_scheduled_date", sa.Date(), nullable=True),
        sa.Column("previous_start_time", sa.String(10), nullable=True),
        sa.Column("new_scheduled_date", sa.Date(), nullable=True),
        sa.Column("new_start_time", sa.String(10), nullable=True),
        sa.Column("previous_completion_date", sa.Date(), nullable=True),
        sa.Column("new_completion_date", sa.Date(), nullable=True),
        sa.Column(
            "reschedule_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "delay_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "customer_notification_required",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_schedule_history")),
    )
    op.create_index(
        "ix_schedule_hist_test_rec", "test_schedule_history", ["tenant_id", "test_record_id"]
    )

    op.create_table(
        "test_assignments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "test_schedule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_schedule.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "technician_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("status", sa.String(30), server_default=sa.text("'ASSIGNED'"), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("assignment_period", postgresql.TSTZRANGE(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_assignments")),
    )
    op.create_index(
        "ix_test_assign_tech_active",
        "test_assignments",
        ["tenant_id", "technician_id", "is_active"],
    )

    op.create_table(
        "technician_availability",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "is_available_for_dispatch",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "current_active_assignments_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "current_workload_band", sa.String(20), server_default=sa.text("'LOW'"), nullable=False
        ),
        sa.Column("last_assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_technician_availability")),
    )
    op.create_index(
        "ix_tech_avail_user_sec",
        "technician_availability",
        ["tenant_id", "user_id", "section_id"],
        unique=True,
    )

    op.create_table(
        "technician_competencies",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "master_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("master_tests.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "test_method_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_methods.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "authorization_level",
            sa.String(30),
            server_default=sa.text("'TECHNICIAN'"),
            nullable=False,
        ),
        sa.Column("certified_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column(
            "authorized_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_technician_competencies")),
    )
    op.create_index(
        "ix_tech_comp_lookup", "technician_competencies", ["tenant_id", "user_id", "test_method_id"]
    )

    op.create_table(
        "job_cards",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("job_card_number", sa.String(60), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=True),
        sa.Column(
            "grouping_mode", sa.String(30), server_default=sa.text("'INDIVIDUAL'"), nullable=False
        ),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "technician_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("status", sa.String(50), server_default=sa.text("'DRAFT'"), nullable=False),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_card_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("special_instructions", sa.Text(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("generated_pdf_url", sa.String(255), nullable=True),
        sa.Column("reprint_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_cards")),
    )
    op.create_index(
        "ix_job_cards_tenant_number", "job_cards", ["tenant_id", "job_card_number"], unique=True
    )
    op.create_index(
        "ix_job_cards_tenant_idempotency",
        "job_cards",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_job_cards_date_section", "job_cards", ["tenant_id", "scheduled_date", "section_id"]
    )

    op.create_table(
        "job_card_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_card_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("line_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_schedule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_schedule.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("item_instructions", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_card_items")),
    )
    op.create_index(
        "ix_job_card_items_line", "job_card_items", ["job_card_id", "line_number"], unique=True
    )

    op.create_table(
        "job_card_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_card_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("from_status", sa.String(50), nullable=True),
        sa.Column("to_status", sa.String(50), nullable=True),
        sa.Column(
            "performed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_card_history")),
    )
    op.create_index("ix_jc_hist_recorded", "job_card_history", ["job_card_id", "recorded_at"])

    op.create_table(
        "sample_handover_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_card_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_cards.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "handed_over_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "received_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity_handed_over", sa.Numeric(10, 2), nullable=False),
        sa.Column("unit_of_measure", sa.String(20), nullable=True),
        sa.Column(
            "sample_condition_at_handover",
            sa.String(30),
            server_default=sa.text("'GOOD'"),
            nullable=False,
        ),
        sa.Column(
            "discrepancy_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "handover_timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("is_acknowledged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_handover_records")),
    )
    op.create_index(
        "ix_handover_sample_jc",
        "sample_handover_records",
        ["tenant_id", "sample_id", "job_card_id"],
    )

    op.create_table(
        "sample_custody_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_custody_status", sa.String(50), nullable=True),
        sa.Column("to_custody_status", sa.String(50), nullable=False),
        sa.Column("location_or_holder", sa.String(100), nullable=False),
        sa.Column("quantity_transferred", sa.Numeric(10, 2), nullable=True),
        sa.Column(
            "action_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "handover_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sample_handover_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_custody_history")),
    )
    op.create_index(
        "ix_custody_hist_sample",
        "sample_custody_history",
        ["tenant_id", "sample_id", "recorded_at"],
    )

    op.create_table(
        "equipment_reservations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "instrument_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("instruments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_schedule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_schedule.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reservation_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.String(10), nullable=False),
        sa.Column("end_time", sa.String(10), nullable=False),
        sa.Column("reservation_period", postgresql.TSTZRANGE(), nullable=True),
        sa.Column("status", sa.String(30), server_default=sa.text("'RESERVED'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equipment_reservations")),
    )
    op.create_index(
        "ix_equip_res_instrument_active",
        "equipment_reservations",
        ["instrument_id", "reservation_date", "is_active"],
    )

    op.create_table(
        "test_priority_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_priority", sa.String(30), nullable=False),
        sa.Column("to_priority", sa.String(30), nullable=False),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_priority_history")),
    )
    op.create_index(
        "ix_priority_hist_test", "test_priority_history", ["test_record_id", "recorded_at"]
    )

    op.create_table(
        "test_status_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_status", sa.String(50), nullable=False),
        sa.Column("to_status", sa.String(50), nullable=False),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_status_history")),
    )
    op.create_index(
        "ix_test_status_hist_test", "test_status_history", ["test_record_id", "recorded_at"]
    )

    op.create_table(
        "scheduling_audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column(
            "performed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("before_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip_address", sa.String(50), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduling_audit_logs")),
    )
    op.create_index(
        "ix_sched_audit_entity", "scheduling_audit_logs", ["tenant_id", "entity_type", "entity_id"]
    )
    op.create_index(
        "ix_sched_audit_recorded", "scheduling_audit_logs", ["tenant_id", "recorded_at"]
    )

    # --------------------------------------------------------------------------
    # 3. PostgreSQL Exclusion Constraints (Double-Booking Prevention)
    # --------------------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE equipment_reservations ADD CONSTRAINT ex_equipment_reservation_no_overlap
        EXCLUDE USING gist (
            tenant_id WITH =,
            instrument_id WITH =,
            reservation_period WITH &&
        ) WHERE (is_active = true AND status != 'CANCELLED' AND reservation_period IS NOT NULL);
        """
    )

    op.execute(
        """
        ALTER TABLE test_assignments ADD CONSTRAINT ex_technician_assignment_no_overlap
        EXCLUDE USING gist (
            tenant_id WITH =,
            technician_id WITH =,
            assignment_period WITH &&
        ) WHERE (is_active = true AND status != 'CANCELLED' AND assignment_period IS NOT NULL);
        """
    )

    # --------------------------------------------------------------------------
    # 4. Append-Only Triggers (Immutability Enforcement)
    # --------------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_module6_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only. UPDATE and DELETE operations are forbidden.', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    append_only_tables = [
        "test_schedule_history",
        "job_card_history",
        "test_priority_history",
        "test_status_history",
        "sample_custody_history",
        "scheduling_audit_logs",
    ]

    for tbl in append_only_tables:
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_append_only
            BEFORE UPDATE OR DELETE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION enforce_module6_append_only();
            """
        )

    # --------------------------------------------------------------------------
    # 5. Row-Level Security (RLS) Tenant Isolation
    # --------------------------------------------------------------------------
    master_tables = [
        "workflow_state_definitions",
        "workflow_transitions",
        "priority_definitions",
        "reason_catalogue",
        "test_specimen_mapping_rules",
        "job_card_templates",
        "notification_templates",
    ]

    for tbl in master_tables:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {tbl}_master_and_tenant_select ON {tbl}
            FOR SELECT
            USING (
                tenant_id IS NULL
                OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )
        op.execute(
            f"""
            CREATE POLICY {tbl}_master_and_tenant_modify ON {tbl}
            FOR ALL
            USING (
                (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                OR current_setting('app.is_super_admin', true) = 'true'
            )
            WITH CHECK (
                (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )

    tenant_isolated_tables = [
        "scheduling_settings",
        "laboratory_holidays",
        "technician_unavailability",
        "in_app_notifications",
        "test_requests",
        "test_request_items",
        "test_records",
        "test_record_samples",
        "test_schedule",
        "test_schedule_history",
        "test_assignments",
        "technician_availability",
        "technician_competencies",
        "job_cards",
        "job_card_items",
        "job_card_history",
        "sample_handover_records",
        "sample_custody_history",
        "equipment_reservations",
        "test_priority_history",
        "test_status_history",
        "scheduling_audit_logs",
    ]

    for tbl in tenant_isolated_tables:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {tbl}_tenant_isolation ON {tbl}
            FOR ALL
            USING (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            )
            WITH CHECK (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )

    # --------------------------------------------------------------------------
    # 6. Automatic Idempotent Seeding of Global Starter Defaults
    # --------------------------------------------------------------------------
    seeds_dir = Path(__file__).resolve().parents[2] / "data" / "seeds"

    # Seed Workflow States
    states_path = seeds_dir / "module6_workflow_states.json"
    if states_path.exists():
        with open(states_path, encoding="utf-8") as f:
            states_data = json.load(f)
            table_workflow_states = sa.table(
                "workflow_state_definitions",
                sa.column("workflow_code", sa.String),
                sa.column("state_code", sa.String),
                sa.column("display_name", sa.String),
                sa.column("display_order", sa.Integer),
                sa.column("color_code", sa.String),
                sa.column("is_terminal", sa.Boolean),
                sa.column("locks_editing", sa.Boolean),
                sa.column("counts_as_overdue", sa.Boolean),
                sa.column("counts_as_completed", sa.Boolean),
                sa.column("allows_handover", sa.Boolean),
                sa.column("allows_scheduling", sa.Boolean),
            )
            op.bulk_insert(table_workflow_states, states_data)

    # Seed Workflow Transitions
    trans_path = seeds_dir / "module6_workflow_transitions.json"
    if trans_path.exists():
        with open(trans_path, encoding="utf-8") as f:
            trans_data = json.load(f)
            table_transitions = sa.table(
                "workflow_transitions",
                sa.column("workflow_code", sa.String),
                sa.column("from_state_code", sa.String),
                sa.column("to_state_code", sa.String),
                sa.column("transition_name", sa.String),
                sa.column("required_permission", sa.String),
                sa.column("requires_reason", sa.Boolean),
            )
            op.bulk_insert(table_transitions, trans_data)

    # Seed Priorities
    prio_path = seeds_dir / "module6_priorities.json"
    if prio_path.exists():
        with open(prio_path, encoding="utf-8") as f:
            prio_data = json.load(f)
            table_prio = sa.table(
                "priority_definitions",
                sa.column("code", sa.String),
                sa.column("name", sa.String),
                sa.column("weight", sa.Integer),
                sa.column("color_code", sa.String),
                sa.column("is_default", sa.Boolean),
                sa.column("is_active", sa.Boolean),
            )
            op.bulk_insert(table_prio, prio_data)

    # Seed Reason Catalogue
    reasons_path = seeds_dir / "module6_reason_catalogue.json"
    if reasons_path.exists():
        with open(reasons_path, encoding="utf-8") as f:
            reasons_data = json.load(f)
            table_reasons = sa.table(
                "reason_catalogue",
                sa.column("category", sa.String),
                sa.column("code", sa.String),
                sa.column("title", sa.String),
                sa.column("description", sa.String),
                sa.column("requires_explanation", sa.Boolean),
                sa.column("is_active", sa.Boolean),
            )
            op.bulk_insert(table_reasons, reasons_data)

    # Seed Specimen Mapping Rules
    mapping_path = seeds_dir / "module6_specimen_mapping_rules.json"
    if mapping_path.exists():
        with open(mapping_path, encoding="utf-8") as f:
            mapping_data = json.load(f)
            table_mapping = sa.table(
                "test_specimen_mapping_rules",
                sa.column("rule_code", sa.String),
                sa.column("name", sa.String),
                sa.column("description", sa.Text),
            )
            op.bulk_insert(table_mapping, mapping_data)

    # Seed Job Card Templates
    jc_templates_path = seeds_dir / "module6_job_card_templates.json"
    if jc_templates_path.exists():
        with open(jc_templates_path, encoding="utf-8") as f:
            jc_templates_data = json.load(f)
            table_jc_templates = sa.table(
                "job_card_templates",
                sa.column("template_name", sa.String),
                sa.column("layout_type", sa.String),
                sa.column("paper_size", sa.String),
                sa.column("fields_config", postgresql.JSONB),
                sa.column("is_active", sa.Boolean),
            )
            op.bulk_insert(table_jc_templates, jc_templates_data)

    # Seed Notification Templates
    notif_templates_path = seeds_dir / "module6_notification_templates.json"
    if notif_templates_path.exists():
        with open(notif_templates_path, encoding="utf-8") as f:
            notif_templates_data = json.load(f)
            table_notif_templates = sa.table(
                "notification_templates",
                sa.column("event_code", sa.String),
                sa.column("channel", sa.String),
                sa.column("title_template", sa.String),
                sa.column("body_template", sa.Text),
                sa.column("is_active", sa.Boolean),
            )
            op.bulk_insert(table_notif_templates, notif_templates_data)


def downgrade() -> None:
    # 1. Drop append-only triggers and function
    append_only_tables = [
        "test_schedule_history",
        "job_card_history",
        "test_priority_history",
        "test_status_history",
        "sample_custody_history",
        "scheduling_audit_logs",
    ]
    for tbl in append_only_tables:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_append_only ON {tbl};")
    op.execute("DROP FUNCTION IF EXISTS enforce_module6_append_only();")

    # 2. Drop tables in reverse dependency order
    all_tables = [
        "scheduling_audit_logs",
        "test_status_history",
        "test_priority_history",
        "equipment_reservations",
        "sample_custody_history",
        "sample_handover_records",
        "job_card_history",
        "job_card_items",
        "job_cards",
        "technician_competencies",
        "technician_availability",
        "test_assignments",
        "test_schedule_history",
        "test_schedule",
        "test_record_samples",
        "test_records",
        "test_request_items",
        "test_requests",
        "in_app_notifications",
        "notification_templates",
        "job_card_templates",
        "test_specimen_mapping_rules",
        "technician_unavailability",
        "laboratory_holidays",
        "scheduling_settings",
        "reason_catalogue",
        "priority_definitions",
        "workflow_transitions",
        "workflow_state_definitions",
    ]

    for tbl in all_tables:
        op.drop_table(tbl)
