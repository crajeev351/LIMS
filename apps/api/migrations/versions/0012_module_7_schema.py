"""Module 7 Schema Migration: Testing Execution, Technician Datasheets & Result Calculations.

Revision ID: 0012_module_7_schema
Revises: 0011_module_6_schema
Create Date: 2026-11-25 12:00:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0012_module_7_schema"
down_revision: str | None = "0011_module_6_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --------------------------------------------------------------------------
    # 1. Physical Test Execution Management
    # --------------------------------------------------------------------------

    op.create_table(
        "test_executions",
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
            index=True,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column(
            "job_card_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_cards.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "technician_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "status",
            sa.String(50),
            server_default=sa.text("'ASSIGNED'"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "total_pause_duration_minutes",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "sample_verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "sample_verification_details",
            postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column(
            "sample_verification_mismatch",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "hold_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_test_executions_tenant_status",
        "test_executions",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_test_executions_technician",
        "test_executions",
        ["tenant_id", "technician_id"],
    )

    op.create_table(
        "test_execution_events",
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
            index=True,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_executions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("from_status", sa.String(50), nullable=True),
        sa.Column("to_status", sa.String(50), nullable=False),
        sa.Column(
            "triggered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "event_timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("event_metadata", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_test_exec_events_exec_time",
        "test_execution_events",
        ["execution_id", "event_timestamp"],
    )

    # --------------------------------------------------------------------------
    # 2. Dynamic Datasheet Records & Revisions
    # --------------------------------------------------------------------------

    op.create_table(
        "datasheet_records",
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
            index=True,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_executions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_templates.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(50),
            server_default=sa.text("'NOT_STARTED'"),
            nullable=False,
        ),
        sa.Column(
            "current_version_number",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "is_locked",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "submitted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_datasheet_records_tenant_status",
        "datasheet_records",
        ["tenant_id", "status"],
    )

    op.create_table(
        "datasheet_record_versions",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("field_values_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("observations_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("calculations_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("validation_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column(
            "submitted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("submission_remarks", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "datasheet_record_id",
            "version_number",
            name="uq_datasheet_record_versions_ver",
        ),
    )

    # --------------------------------------------------------------------------
    # 3. Observation Values, Tables & History
    # --------------------------------------------------------------------------

    op.create_table(
        "datasheet_field_values",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("parameter_id", sa.String(50), nullable=False),
        sa.Column("field_type", sa.String(50), nullable=False),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("numeric_value", sa.Numeric(18, 6), nullable=True),
        sa.Column("boolean_value", sa.Boolean(), nullable=True),
        sa.Column("datetime_value", sa.DateTime(timezone=True), nullable=True),
        sa.Column("json_value", postgresql.JSONB(), nullable=True),
        sa.Column("unit_symbol", sa.String(50), nullable=True),
        sa.Column(
            "is_calculated",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "is_out_of_range",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("out_of_range_reason", sa.Text(), nullable=True),
        sa.Column(
            "entered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "datasheet_record_id",
            "parameter_id",
            name="uq_datasheet_field_values_param",
        ),
    )

    op.create_table(
        "datasheet_field_value_history",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("parameter_id", sa.String(50), nullable=False),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=False),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason_text", sa.Text(), nullable=True),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_field_history_ds_param",
        "datasheet_field_value_history",
        ["datasheet_record_id", "parameter_id"],
    )

    op.create_table(
        "datasheet_observations",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column(
            "specimen_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_record_samples.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("specimen_identifier", sa.String(100), nullable=True),
        sa.Column("observation_data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "is_retest",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("retest_reason", sa.Text(), nullable=True),
        sa.Column(
            "entered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "datasheet_record_id",
            "row_index",
            name="uq_datasheet_observations_row",
        ),
    )

    # --------------------------------------------------------------------------
    # 4. Result Records & Validation Logs
    # --------------------------------------------------------------------------

    op.create_table(
        "test_result_records",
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
            index=True,
        ),
        sa.Column(
            "test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "datasheet_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_record_versions.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "calculation_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("calculation_records.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column("result_name", sa.String(255), nullable=False),
        sa.Column("result_value", sa.Numeric(18, 6), nullable=False),
        sa.Column("unit_symbol", sa.String(50), nullable=True),
        sa.Column(
            "precision_applied",
            sa.Integer(),
            server_default=sa.text("2"),
            nullable=False,
        ),
        sa.Column("formatted_result", sa.String(100), nullable=False),
        sa.Column("is_passing", sa.Boolean(), nullable=True),
        sa.Column("specification_min", sa.Numeric(18, 6), nullable=True),
        sa.Column("specification_max", sa.Numeric(18, 6), nullable=True),
        sa.Column(
            "result_status",
            sa.String(50),
            server_default=sa.text("'CALCULATED'"),
            nullable=False,
        ),
        sa.Column(
            "version_number",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "calculated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_test_result_records_test_ver",
        "test_result_records",
        ["test_record_id", "version_number"],
    )

    op.create_table(
        "test_validation_records",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("validation_type", sa.String(50), nullable=False),
        sa.Column("is_valid", sa.Boolean(), nullable=False),
        sa.Column(
            "blocking_errors",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "warnings",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "validated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "validated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    # --------------------------------------------------------------------------
    # 5. Attachments, Equipment Usage, Deviations, Retests & Audits
    # --------------------------------------------------------------------------

    op.create_table(
        "test_attachments",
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
            index=True,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_executions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("parameter_id", sa.String(50), nullable=True),
        sa.Column("observation_row_index", sa.Integer(), nullable=True),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("sha256_hash", sa.String(64), nullable=False),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column(
            "attachment_type",
            sa.String(50),
            server_default=sa.text("'EVIDENCE_PHOTO'"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "test_equipment_usage",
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
            index=True,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_executions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "instrument_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("instruments.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("instrument_name", sa.String(255), nullable=False),
        sa.Column("serial_number", sa.String(100), nullable=True),
        sa.Column("calibration_status_at_test", sa.String(50), nullable=False),
        sa.Column("calibration_valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_calibration_valid", sa.Boolean(), nullable=False),
        sa.Column(
            "override_applied",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column(
            "override_authorized_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("equipment_readings", postgresql.JSONB(), nullable=True),
        sa.Column(
            "recorded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "test_deviation_records",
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
            index=True,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_executions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("deviation_type", sa.String(50), nullable=False),
        sa.Column(
            "severity",
            sa.String(30),
            server_default=sa.text("'MEDIUM'"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("affected_parameter_id", sa.String(50), nullable=True),
        sa.Column("observed_value", sa.String(255), nullable=True),
        sa.Column("expected_range", sa.String(255), nullable=True),
        sa.Column(
            "is_approved",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reported_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "test_retest_records",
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
            index=True,
        ),
        sa.Column(
            "original_test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "replacement_test_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_records.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("retest_type", sa.String(50), nullable=False),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("justification", sa.Text(), nullable=False),
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "authorized_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(50),
            server_default=sa.text("'PENDING_APPROVAL'"),
            nullable=False,
        ),
        sa.Column("original_result_summary", postgresql.JSONB(), nullable=True),
        sa.Column("replacement_result_summary", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_test_retest_records_orig",
        "test_retest_records",
        ["original_test_record_id"],
    )

    op.create_table(
        "datasheet_submission_history",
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
            index=True,
        ),
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "datasheet_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_record_versions.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("from_status", sa.String(50), nullable=False),
        sa.Column("to_status", sa.String(50), nullable=False),
        sa.Column(
            "action_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "action_timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "testing_audit_logs",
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
            index=True,
        ),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column(
            "performed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("details", postgresql.JSONB(), nullable=True),
        sa.Column("client_ip", sa.String(50), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_testing_audit_logs_tenant_time",
        "testing_audit_logs",
        ["tenant_id", "timestamp"],
    )
    op.create_index(
        "ix_testing_audit_logs_entity",
        "testing_audit_logs",
        ["entity_type", "entity_id"],
    )

    # --------------------------------------------------------------------------
    # 6. Dynamic Configuration & Offline Sync Tables
    # --------------------------------------------------------------------------

    op.create_table(
        "execution_settings",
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
            unique=True,
            index=True,
        ),
        sa.Column(
            "required_sample_verification_checks",
            postgresql.JSONB(),
            server_default=sa.text(
                '\'["IDENTITY", "CONDITION", "QUANTITY", "EQUIPMENT", "INSTRUCTIONS"]\'::jsonb'
            ),
            nullable=False,
        ),
        sa.Column(
            "allow_technician_pause",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "max_pause_duration_hours",
            sa.Integer(),
            server_default=sa.text("24"),
            nullable=False,
        ),
        sa.Column(
            "equipment_calibration_enforcement",
            sa.String(30),
            server_default=sa.text("'BLOCK'"),
            nullable=False,
        ),
        sa.Column(
            "max_attachment_size_mb",
            sa.Integer(),
            server_default=sa.text("10"),
            nullable=False,
        ),
        sa.Column(
            "allowed_attachment_mimes",
            postgresql.JSONB(),
            server_default=sa.text('\'["image/jpeg", "image/png", "application/pdf"]\'::jsonb'),
            nullable=False,
        ),
        sa.Column(
            "offline_sync_max_batch_size",
            sa.Integer(),
            server_default=sa.text("50"),
            nullable=False,
        ),
        sa.Column(
            "offline_cache_ttl_hours",
            sa.Integer(),
            server_default=sa.text("72"),
            nullable=False,
        ),
        sa.Column(
            "idempotency_ttl_seconds",
            sa.Integer(),
            server_default=sa.text("86400"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "validation_policies",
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
            index=True,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="CASCADE"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "lab_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_enabled_tests.id", ondelete="CASCADE"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "out_of_range_action",
            sa.String(50),
            server_default=sa.text("'REQUIRE_REASON'"),
            nullable=False,
        ),
        sa.Column(
            "allow_auto_save_on_warning",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "block_submission_on_unapproved_deviation",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "sync_batches",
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
            index=True,
        ),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column(
            "technician_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("device_identifier", sa.String(100), nullable=False),
        sa.Column("client_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(50),
            server_default=sa.text("'PROCESSED'"),
            nullable=False,
        ),
        sa.Column("result_summary", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    op.create_table(
        "sync_conflicts",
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
            index=True,
        ),
        sa.Column(
            "sync_batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sync_batches.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("server_version", sa.Integer(), nullable=False),
        sa.Column("client_version", sa.Integer(), nullable=False),
        sa.Column("server_payload", postgresql.JSONB(), nullable=False),
        sa.Column("client_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "is_resolved",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "resolved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("resolution_strategy", sa.String(50), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
    )

    # --------------------------------------------------------------------------
    # 7. Extend calculation_records
    # --------------------------------------------------------------------------

    op.add_column(
        "calculation_records",
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "calculation_records",
        sa.Column("datasheet_version_number", sa.Integer(), nullable=True),
    )
    op.add_column(
        "calculation_records",
        sa.Column(
            "engine_version",
            sa.String(50),
            server_default=sa.text("'1.0.0'"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_calc_records_datasheet",
        "calculation_records",
        ["datasheet_record_id"],
    )

    # --------------------------------------------------------------------------
    # 8. Row Level Security Policies
    # --------------------------------------------------------------------------

    m7_tables = [
        "test_executions",
        "test_execution_events",
        "datasheet_records",
        "datasheet_record_versions",
        "datasheet_field_values",
        "datasheet_field_value_history",
        "datasheet_observations",
        "test_result_records",
        "test_validation_records",
        "test_attachments",
        "test_equipment_usage",
        "test_deviation_records",
        "test_retest_records",
        "datasheet_submission_history",
        "testing_audit_logs",
        "execution_settings",
        "validation_policies",
        "sync_batches",
        "sync_conflicts",
    ]

    for tbl in m7_tables:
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
    # 9. Immutability & Append-Only Triggers
    # --------------------------------------------------------------------------

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_datasheet_record_versions_immutable()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'datasheet_record_versions is append-only and cannot be modified or deleted.';
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_datasheet_record_versions_no_modify
        BEFORE UPDATE OR DELETE ON datasheet_record_versions
        FOR EACH ROW EXECUTE FUNCTION trg_datasheet_record_versions_immutable();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_datasheet_records_lock_check()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.is_locked = TRUE AND NEW.is_locked = TRUE AND NEW.current_version_number = OLD.current_version_number AND NEW.status = OLD.status AND OLD.status != 'REOPENED' THEN
                RAISE EXCEPTION 'Submitted datasheet record is locked against direct edits. A formal revision or reopen is required.';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_datasheet_records_protect_locked
        BEFORE UPDATE ON datasheet_records
        FOR EACH ROW EXECUTE FUNCTION trg_datasheet_records_lock_check();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_enforce_module7_append_only()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only. Updates and deletions are forbidden.', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    for tbl in [
        "test_execution_events",
        "datasheet_submission_history",
        "testing_audit_logs",
        "datasheet_field_value_history",
    ]:
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_append_only
            BEFORE UPDATE OR DELETE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION trg_enforce_module7_append_only();
            """
        )

    # --------------------------------------------------------------------------
    # 10. Seed Data Loading
    # --------------------------------------------------------------------------

    seeds_dir = Path(__file__).resolve().parents[2] / "data" / "seeds"

    # Seed Workflow States
    states_path = seeds_dir / "module7_workflow_states.json"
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
    trans_path = seeds_dir / "module7_workflow_transitions.json"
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

    # Seed Reason Catalogue
    reason_path = seeds_dir / "module7_reason_catalogue.json"
    if reason_path.exists():
        with open(reason_path, encoding="utf-8") as f:
            reason_data = json.load(f)
            table_reasons = sa.table(
                "reason_catalogue",
                sa.column("category", sa.String),
                sa.column("code", sa.String),
                sa.column("title", sa.String),
                sa.column("description", sa.String),
                sa.column("requires_explanation", sa.Boolean),
            )
            op.bulk_insert(table_reasons, reason_data)

    # Seed Notification Templates
    notif_path = seeds_dir / "module7_notification_templates.json"
    if notif_path.exists():
        with open(notif_path, encoding="utf-8") as f:
            notif_data = json.load(f)
            table_notifs = sa.table(
                "notification_templates",
                sa.column("event_code", sa.String),
                sa.column("channel", sa.String),
                sa.column("title_template", sa.String),
                sa.column("body_template", sa.String),
                sa.column("is_active", sa.Boolean),
            )
            op.bulk_insert(table_notifs, notif_data)


def downgrade() -> None:
    # 1. Drop triggers and functions
    for tbl in [
        "test_execution_events",
        "datasheet_submission_history",
        "testing_audit_logs",
        "datasheet_field_value_history",
    ]:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_append_only ON {tbl};")
    op.execute("DROP FUNCTION IF EXISTS trg_enforce_module7_append_only();")

    op.execute("DROP TRIGGER IF EXISTS trg_datasheet_records_protect_locked ON datasheet_records;")
    op.execute("DROP FUNCTION IF EXISTS trg_datasheet_records_lock_check();")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_datasheet_record_versions_no_modify ON datasheet_record_versions;"
    )
    op.execute("DROP FUNCTION IF EXISTS trg_datasheet_record_versions_immutable();")

    # 2. Revert calculation_records extension
    op.drop_index("ix_calc_records_datasheet", table_name="calculation_records")
    op.drop_column("calculation_records", "engine_version")
    op.drop_column("calculation_records", "datasheet_version_number")
    op.drop_column("calculation_records", "datasheet_record_id")

    # 3. Drop tables in reverse dependency order
    all_tables = [
        "sync_conflicts",
        "sync_batches",
        "validation_policies",
        "execution_settings",
        "testing_audit_logs",
        "datasheet_submission_history",
        "test_retest_records",
        "test_deviation_records",
        "test_equipment_usage",
        "test_attachments",
        "test_validation_records",
        "test_result_records",
        "datasheet_observations",
        "datasheet_field_value_history",
        "datasheet_field_values",
        "datasheet_record_versions",
        "datasheet_records",
        "test_execution_events",
        "test_executions",
    ]

    for tbl in all_tables:
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")

    # 4. Cleanup seeded workflow states, transitions and reasons
    op.execute(
        "DELETE FROM workflow_transitions WHERE workflow_code IN ('TEST_EXECUTION', 'DATASHEET');"
    )
    op.execute(
        "DELETE FROM workflow_state_definitions WHERE workflow_code IN ('TEST_EXECUTION', 'DATASHEET');"
    )
    op.execute(
        "DELETE FROM reason_catalogue WHERE category IN ('HOLD', 'ISSUE_DEVIATION', 'RETURN_FOR_CORRECTION', 'REOPEN', 'RETEST', 'CORRECTION', 'CANCEL');"
    )
    op.execute(
        "DELETE FROM notification_templates WHERE event_code IN ('TEST_STARTED', 'TEST_PUT_ON_HOLD', 'DATASHEET_SUBMITTED', 'DATASHEET_RETURNED', 'RETEST_REQUESTED', 'EQUIPMENT_ISSUE', 'OVERDUE_TESTING');"
    )
