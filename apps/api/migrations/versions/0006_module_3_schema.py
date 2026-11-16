"""Module 3 Laboratory Configuration, Master Data, Formulas, Equipment, and RLS Migration.

Revision ID: 0006_module_3_schema
Revises: 0005_invitation_details
Create Date: 2026-11-16 17:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_module_3_schema"
down_revision: str | None = "0005_invitation_details"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Creates Module 3 tables, indexes, check constraints, RLS policies, and seeds baseline master data."""
    # --------------------------------------------------------------------------
    # 1. Measurement Units Table (Platform Master + Tenant Custom)
    # --------------------------------------------------------------------------
    op.create_table(
        "measurement_units",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("dimension", sa.String(length=50), nullable=False),
        sa.Column("base_unit_symbol", sa.String(length=20), nullable=False),
        sa.Column(
            "conversion_factor_to_base",
            sa.Numeric(precision=18, scale=8),
            server_default=sa.text("1.0"),
            nullable=False,
        ),
        sa.Column(
            "conversion_offset",
            sa.Numeric(precision=18, scale=8),
            server_default=sa.text("0.0"),
            nullable=False,
        ),
        sa.Column(
            "is_system",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_measurement_units_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_measurement_units")),
    )
    op.create_index(
        op.f("ix_measurement_units_tenant_id"), "measurement_units", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_measurement_units_dimension"), "measurement_units", ["dimension"], unique=False
    )
    op.create_index(
        "uq_measurement_units_system_symbol",
        "measurement_units",
        ["symbol"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_measurement_units_tenant_symbol",
        "measurement_units",
        ["tenant_id", "symbol"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 2. Test Standards Table (Platform Master + Tenant Custom)
    # --------------------------------------------------------------------------
    op.create_table(
        "test_standards",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("organization", sa.String(length=50), nullable=False),
        sa.Column("year", sa.String(length=20), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'CURRENT'"),
            nullable=False,
        ),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("superseded_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_test_standards_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["test_standards.id"],
            name=op.f("fk_test_standards_superseded_by_id_test_standards"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_standards")),
    )
    op.create_index(
        op.f("ix_test_standards_tenant_id"), "test_standards", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_test_standards_organization"), "test_standards", ["organization"], unique=False
    )
    op.create_index(op.f("ix_test_standards_status"), "test_standards", ["status"], unique=False)
    op.create_index(
        "uq_test_standards_system_code",
        "test_standards",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_test_standards_tenant_code",
        "test_standards",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 3. Test Methods Table
    # --------------------------------------------------------------------------
    op.create_table(
        "test_methods",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("standard_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("apparatus_required", sa.Text(), nullable=True),
        sa.Column("sample_preparation", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_test_methods_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["standard_id"],
            ["test_standards.id"],
            name=op.f("fk_test_methods_standard_id_test_standards"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_methods")),
    )
    op.create_index(op.f("ix_test_methods_tenant_id"), "test_methods", ["tenant_id"], unique=False)
    op.create_index(
        op.f("ix_test_methods_standard_id"), "test_methods", ["standard_id"], unique=False
    )
    op.create_index(
        "uq_test_methods_system_code",
        "test_methods",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_test_methods_tenant_code",
        "test_methods",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 4. Calculation Formulas Table
    # --------------------------------------------------------------------------
    op.create_table(
        "calculation_formulas",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("current_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_calculation_formulas_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calculation_formulas")),
    )
    op.create_index(
        op.f("ix_calculation_formulas_tenant_id"),
        "calculation_formulas",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "uq_calculation_formulas_system_code",
        "calculation_formulas",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_calculation_formulas_tenant_code",
        "calculation_formulas",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 5. Formula Versions Table (Immutable Once Published)
    # --------------------------------------------------------------------------
    op.create_table(
        "formula_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("formula_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, default=1),
        sa.Column("expression", sa.Text(), nullable=False),
        sa.Column("ast_representation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("input_parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_unit_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "rounding_places",
            sa.Integer(),
            server_default=sa.text("2"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "is_locked",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_formula_versions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["formula_id"],
            ["calculation_formulas.id"],
            name=op.f("fk_formula_versions_formula_id_calculation_formulas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["output_unit_id"],
            ["measurement_units.id"],
            name=op.f("fk_formula_versions_output_unit_id_measurement_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["users.id"],
            name=op.f("fk_formula_versions_approved_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_formula_versions")),
        sa.UniqueConstraint(
            "formula_id", "version_number", name=op.f("uq_formula_versions_formula_id_version")
        ),
    )
    op.create_index(
        op.f("ix_formula_versions_tenant_id"), "formula_versions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_formula_versions_formula_id"), "formula_versions", ["formula_id"], unique=False
    )
    op.create_index(
        op.f("ix_formula_versions_status"), "formula_versions", ["status"], unique=False
    )

    # --------------------------------------------------------------------------
    # 6. Master Tests Table
    # --------------------------------------------------------------------------
    op.create_table(
        "master_tests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("discipline", sa.String(length=50), nullable=False),
        sa.Column("sub_discipline", sa.String(length=100), nullable=True),
        sa.Column("default_section_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("standard_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("method_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("formula_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("default_unit_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "turnaround_time_hours",
            sa.Integer(),
            server_default=sa.text("24"),
            nullable=False,
        ),
        sa.Column(
            "sample_retention_days",
            sa.Integer(),
            server_default=sa.text("30"),
            nullable=False,
        ),
        sa.Column("minimum_sample_quantity", sa.String(length=100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_master_tests_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["default_section_id"],
            ["laboratory_sections.id"],
            name=op.f("fk_master_tests_default_section_id_laboratory_sections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["standard_id"],
            ["test_standards.id"],
            name=op.f("fk_master_tests_standard_id_test_standards"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["method_id"],
            ["test_methods.id"],
            name=op.f("fk_master_tests_method_id_test_methods"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["formula_id"],
            ["calculation_formulas.id"],
            name=op.f("fk_master_tests_formula_id_calculation_formulas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["default_unit_id"],
            ["measurement_units.id"],
            name=op.f("fk_master_tests_default_unit_id_measurement_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_master_tests")),
    )
    op.create_index(op.f("ix_master_tests_tenant_id"), "master_tests", ["tenant_id"], unique=False)
    op.create_index(
        op.f("ix_master_tests_discipline"), "master_tests", ["discipline"], unique=False
    )
    op.create_index(
        op.f("ix_master_tests_sub_discipline"), "master_tests", ["sub_discipline"], unique=False
    )
    op.create_index(
        "uq_master_tests_system_code",
        "master_tests",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_master_tests_tenant_code",
        "master_tests",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 7. Laboratory Enabled Tests Table (Tenant-Scoped)
    # --------------------------------------------------------------------------
    op.create_table(
        "laboratory_enabled_tests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("master_test_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("custom_formula_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("section_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "standard_price",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "minimum_price",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "sac_code",
            sa.String(length=20),
            server_default=sa.text("'998346'"),
            nullable=False,
        ),
        sa.Column(
            "gst_rate_percent",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("18.00"),
            nullable=False,
        ),
        sa.Column(
            "is_accredited",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "turnaround_days",
            sa.Integer(),
            server_default=sa.text("3"),
            nullable=False,
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_laboratory_enabled_tests_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_laboratory_enabled_tests_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["master_test_id"],
            ["master_tests.id"],
            name=op.f("fk_laboratory_enabled_tests_master_test_id_master_tests"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["custom_formula_id"],
            ["calculation_formulas.id"],
            name=op.f("fk_laboratory_enabled_tests_custom_formula_id_calculation_formulas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["laboratory_sections.id"],
            name=op.f("fk_laboratory_enabled_tests_section_id_laboratory_sections"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratory_enabled_tests")),
        sa.CheckConstraint(
            "custom_formula_id IS NULL",
            name=op.f("ck_laboratory_enabled_tests_chk_custom_formula_prohibited"),
        ),
    )
    op.create_index(
        op.f("ix_laboratory_enabled_tests_tenant_id"),
        "laboratory_enabled_tests",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_laboratory_enabled_tests_laboratory_id"),
        "laboratory_enabled_tests",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_laboratory_enabled_tests_master_test_id"),
        "laboratory_enabled_tests",
        ["master_test_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_laboratory_enabled_tests_section_id"),
        "laboratory_enabled_tests",
        ["section_id"],
        unique=False,
    )
    op.create_index(
        "uq_lab_enabled_tests_tenant_test",
        "laboratory_enabled_tests",
        ["tenant_id", "master_test_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 8. Test Pricing Rules Table
    # --------------------------------------------------------------------------
    op.create_table(
        "test_pricing_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_enabled_test_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rate", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_test_pricing_rules_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_enabled_test_id"],
            ["laboratory_enabled_tests.id"],
            name=op.f("fk_test_pricing_rules_laboratory_enabled_test_id_laboratory_enabled_tests"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_pricing_rules")),
    )
    op.create_index(
        op.f("ix_test_pricing_rules_tenant_id"), "test_pricing_rules", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_test_pricing_rules_laboratory_enabled_test_id"),
        "test_pricing_rules",
        ["laboratory_enabled_test_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_test_pricing_rules_customer_id"),
        "test_pricing_rules",
        ["customer_id"],
        unique=False,
    )

    # --------------------------------------------------------------------------
    # 9. Instruments / Equipment Table
    # --------------------------------------------------------------------------
    op.create_table(
        "instruments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("instrument_id", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("manufacturer", sa.String(length=100), nullable=True),
        sa.Column("model_number", sa.String(length=100), nullable=True),
        sa.Column("serial_number", sa.String(length=100), nullable=True),
        sa.Column("range_minimum", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("range_maximum", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("unit_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("least_count", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("installation_date", sa.Date(), nullable=True),
        sa.Column(
            "calibration_frequency_days",
            sa.Integer(),
            server_default=sa.text("365"),
            nullable=False,
        ),
        sa.Column("current_calibration_due", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_instruments_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_instruments_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["laboratory_sections.id"],
            name=op.f("fk_instruments_section_id_laboratory_sections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["measurement_units.id"],
            name=op.f("fk_instruments_unit_id_measurement_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instruments")),
    )
    op.create_index(op.f("ix_instruments_tenant_id"), "instruments", ["tenant_id"], unique=False)
    op.create_index(
        op.f("ix_instruments_laboratory_id"), "instruments", ["laboratory_id"], unique=False
    )
    op.create_index(op.f("ix_instruments_section_id"), "instruments", ["section_id"], unique=False)
    op.create_index(op.f("ix_instruments_status"), "instruments", ["status"], unique=False)
    op.create_index(
        op.f("ix_instruments_current_calibration_due"),
        "instruments",
        ["current_calibration_due"],
        unique=False,
    )
    op.create_index(
        "uq_instruments_tenant_asset_code",
        "instruments",
        ["tenant_id", "instrument_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 10. Instrument Calibrations Table
    # --------------------------------------------------------------------------
    op.create_table(
        "instrument_calibrations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("instrument_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("calibration_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("calibrated_by_agency", sa.String(length=255), nullable=False),
        sa.Column("certificate_number", sa.String(length=100), nullable=False),
        sa.Column("certificate_file_url", sa.String(length=500), nullable=True),
        sa.Column("traceability_details", sa.Text(), nullable=True),
        sa.Column("uncertainty_measurement", sa.String(length=100), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'VALID'"),
            nullable=False,
        ),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("overridden_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("overridden_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_instrument_calibrations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_instrument_calibrations_instrument_id_instruments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["overridden_by_user_id"],
            ["users.id"],
            name=op.f("fk_instrument_calibrations_overridden_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instrument_calibrations")),
    )
    op.create_index(
        op.f("ix_instrument_calibrations_tenant_id"),
        "instrument_calibrations",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instrument_calibrations_instrument_id"),
        "instrument_calibrations",
        ["instrument_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instrument_calibrations_due_date"),
        "instrument_calibrations",
        ["due_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instrument_calibrations_status"),
        "instrument_calibrations",
        ["status"],
        unique=False,
    )
    op.create_index(
        "uq_instrument_calibrations_tenant_cert",
        "instrument_calibrations",
        ["tenant_id", "certificate_number"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 11. Instrument Maintenance Logs Table
    # --------------------------------------------------------------------------
    op.create_table(
        "instrument_maintenance_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("instrument_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("maintenance_date", sa.Date(), nullable=False),
        sa.Column(
            "event_type",
            sa.String(length=50),
            server_default=sa.text("'PREVENTIVE'"),
            nullable=False,
        ),
        sa.Column("service_provider", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "cost",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column("performed_by_name", sa.String(length=100), nullable=True),
        sa.Column("next_scheduled_date", sa.Date(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_instrument_maintenance_logs_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_instrument_maintenance_logs_instrument_id_instruments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instrument_maintenance_logs")),
    )
    op.create_index(
        op.f("ix_instrument_maintenance_logs_tenant_id"),
        "instrument_maintenance_logs",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instrument_maintenance_logs_instrument_id"),
        "instrument_maintenance_logs",
        ["instrument_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instrument_maintenance_logs_event_type"),
        "instrument_maintenance_logs",
        ["event_type"],
        unique=False,
    )

    # --------------------------------------------------------------------------
    # 12. Datasheet Templates Table
    # --------------------------------------------------------------------------
    op.create_table(
        "datasheet_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("master_test_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_published",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("calculation_bindings", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_datasheet_templates_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["master_test_id"],
            ["master_tests.id"],
            name=op.f("fk_datasheet_templates_master_test_id_master_tests"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_datasheet_templates")),
    )
    op.create_index(
        op.f("ix_datasheet_templates_tenant_id"), "datasheet_templates", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_datasheet_templates_master_test_id"),
        "datasheet_templates",
        ["master_test_id"],
        unique=False,
    )
    op.create_index(
        "uq_datasheet_templates_system_code_version",
        "datasheet_templates",
        ["code", "version"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_datasheet_templates_tenant_code_version",
        "datasheet_templates",
        ["tenant_id", "code", "version"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 13. Report Templates Table
    # --------------------------------------------------------------------------
    op.create_table(
        "report_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "layout_type",
            sa.String(length=50),
            server_default=sa.text("'STANDARD_PORTRAIT'"),
            nullable=False,
        ),
        sa.Column("header_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("footer_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "mandatory_quality_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_report_templates_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_templates")),
    )
    op.create_index(
        op.f("ix_report_templates_tenant_id"), "report_templates", ["tenant_id"], unique=False
    )
    op.create_index(
        "uq_report_templates_system_code_version",
        "report_templates",
        ["code", "version"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_report_templates_tenant_code_version",
        "report_templates",
        ["tenant_id", "code", "version"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 14. Numbering Sequences Table (Concurrency Safe)
    # --------------------------------------------------------------------------
    op.create_table(
        "numbering_sequences",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("prefix", sa.String(length=50), server_default=sa.text("''"), nullable=False),
        sa.Column("suffix", sa.String(length=50), nullable=True),
        sa.Column("current_number", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("padding_length", sa.Integer(), server_default=sa.text("4"), nullable=False),
        sa.Column(
            "reset_frequency",
            sa.String(length=30),
            server_default=sa.text("'FINANCIAL_YEAR'"),
            nullable=False,
        ),
        sa.Column("last_reset_year", sa.Integer(), nullable=True),
        sa.Column("last_reset_month", sa.Integer(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_numbering_sequences_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_numbering_sequences")),
    )
    op.create_index(
        op.f("ix_numbering_sequences_tenant_id"), "numbering_sequences", ["tenant_id"], unique=False
    )
    op.create_index(
        "uq_numbering_sequences_tenant_entity",
        "numbering_sequences",
        ["tenant_id", "entity_type"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 15. Laboratory Operational Settings Table
    # --------------------------------------------------------------------------
    op.create_table(
        "laboratory_operational_settings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=50),
            server_default=sa.text("'Asia/Kolkata'"),
            nullable=False,
        ),
        sa.Column(
            "date_format",
            sa.String(length=20),
            server_default=sa.text("'YYYY-MM-DD'"),
            nullable=False,
        ),
        sa.Column(
            "time_format",
            sa.String(length=10),
            server_default=sa.text("'24H'"),
            nullable=False,
        ),
        sa.Column(
            "currency_code",
            sa.String(length=10),
            server_default=sa.text("'INR'"),
            nullable=False,
        ),
        sa.Column(
            "financial_year_start_month",
            sa.Integer(),
            server_default=sa.text("4"),
            nullable=False,
        ),
        sa.Column("nabl_accreditation_number", sa.String(length=50), nullable=True),
        sa.Column("nabl_valid_until", sa.Date(), nullable=True),
        sa.Column("report_header_html", sa.Text(), nullable=True),
        sa.Column("report_footer_html", sa.Text(), nullable=True),
        sa.Column(
            "digital_signature_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "qr_code_verification_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "custom_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_laboratory_operational_settings_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_laboratory_operational_settings_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratory_operational_settings")),
    )
    op.create_index(
        op.f("ix_laboratory_operational_settings_tenant_id"),
        "laboratory_operational_settings",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_laboratory_operational_settings_laboratory_id"),
        "laboratory_operational_settings",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        "uq_lab_operational_settings_tenant_lab",
        "laboratory_operational_settings",
        ["tenant_id", "laboratory_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 16. Extend laboratory_sections with Operational Columns (Decision 5)
    # --------------------------------------------------------------------------
    op.add_column(
        "laboratory_sections",
        sa.Column(
            "operational_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=True,
            comment="Section-specific operational settings",
        ),
    )
    op.add_column(
        "laboratory_sections",
        sa.Column(
            "numbering_prefix",
            sa.String(length=20),
            nullable=True,
            comment="Custom numbering prefix for samples and worksheets in this section",
        ),
    )
    op.add_column(
        "laboratory_sections",
        sa.Column(
            "default_test_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
            comment="Default master test IDs mapped to this section",
        ),
    )

    # --------------------------------------------------------------------------
    # 17. Row-Level Security (RLS) Configuration
    # --------------------------------------------------------------------------
    # Platform Master Tables (Platform Master records have tenant_id = NULL)
    master_tables = [
        "measurement_units",
        "test_standards",
        "test_methods",
        "calculation_formulas",
        "formula_versions",
        "master_tests",
        "datasheet_templates",
        "report_templates",
    ]

    for tbl in master_tables:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        # SELECT: Read platform master (tenant_id IS NULL) or tenant's own records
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
        # ALL modifications: Tenants can only modify their own custom records (tenant_id IS NOT NULL)
        # Super admin can modify both master and tenant records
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

    # Tenant-Scoped Operational Tables (Strict Isolation)
    tenant_isolated_tables = [
        "laboratory_enabled_tests",
        "test_pricing_rules",
        "instruments",
        "instrument_calibrations",
        "instrument_maintenance_logs",
        "numbering_sequences",
        "laboratory_operational_settings",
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
    # 18. Seed Baseline SI Measurement Units
    # --------------------------------------------------------------------------
    units_data = [
        # (name, symbol, dimension, base_unit, factor, offset)
        ("Millimeter", "mm", "LENGTH", "m", 0.001, 0.0),
        ("Centimeter", "cm", "LENGTH", "m", 0.01, 0.0),
        ("Meter", "m", "LENGTH", "m", 1.0, 0.0),
        ("Gram", "g", "MASS", "kg", 0.001, 0.0),
        ("Kilogram", "kg", "MASS", "kg", 1.0, 0.0),
        ("Newton", "N", "FORCE", "N", 1.0, 0.0),
        ("Kilonewton", "kN", "FORCE", "N", 1000.0, 0.0),
        ("Pascal", "Pa", "PRESSURE", "Pa", 1.0, 0.0),
        ("Kilopascal", "kPa", "PRESSURE", "Pa", 1000.0, 0.0),
        ("Megapascal", "MPa", "PRESSURE", "Pa", 1000000.0, 0.0),
        ("Bar", "bar", "PRESSURE", "Pa", 100000.0, 0.0),
        ("N/mm2", "N/mm2", "PRESSURE", "Pa", 1000000.0, 0.0),
        ("Degree Celsius", "°C", "TEMPERATURE", "K", 1.0, 273.15),
        ("Percentage", "%", "PERCENTAGE", "%", 1.0, 0.0),
        ("Second", "s", "TIME", "s", 1.0, 0.0),
        ("Minute", "min", "TIME", "s", 60.0, 0.0),
        ("Hour", "hr", "TIME", "s", 3600.0, 0.0),
        ("Kilogram per Cubic Meter", "kg/m³", "MASS_DENSITY", "kg/m³", 1.0, 0.0),
        ("Gram per Cubic Centimeter", "g/cm³", "MASS_DENSITY", "kg/m³", 1000.0, 0.0),
    ]

    units_table = sa.table(
        "measurement_units",
        sa.column("id", postgresql.UUID),
        sa.column("tenant_id", postgresql.UUID),
        sa.column("name", sa.String),
        sa.column("symbol", sa.String),
        sa.column("dimension", sa.String),
        sa.column("base_unit_symbol", sa.String),
        sa.column("conversion_factor_to_base", sa.Numeric),
        sa.column("conversion_offset", sa.Numeric),
        sa.column("is_system", sa.Boolean),
        sa.column("is_active", sa.Boolean),
    )

    for name, symbol, dimension, base_unit, factor, offset in units_data:
        op.execute(
            units_table.insert().values(
                name=name,
                symbol=symbol,
                dimension=dimension,
                base_unit_symbol=base_unit,
                conversion_factor_to_base=factor,
                conversion_offset=offset,
                is_system=True,
                is_active=True,
            )
        )

    # --------------------------------------------------------------------------
    # 19. Seed Baseline Master Test Standards
    # --------------------------------------------------------------------------
    standards_data = [
        (
            "IS 516 (Part 1/Sec 1): 2021",
            "Hardened Concrete - Methods of Test for Strength",
            "BIS",
            "2021",
        ),
        ("IS 456: 2000", "Plain and Reinforced Concrete - Code of Practice", "BIS", "2000"),
        (
            "IS 2720 (Part 4): 1985",
            "Methods of Test for Soils - Grain Size Analysis",
            "BIS",
            "1985",
        ),
        (
            "ASTM C39/C39M-21",
            "Standard Test Method for Compressive Strength of Cylindrical Concrete Specimens",
            "ASTM",
            "2021",
        ),
        (
            "ISO/IEC 17025:2017",
            "General requirements for the competence of testing and calibration laboratories",
            "ISO",
            "2017",
        ),
    ]

    standards_table = sa.table(
        "test_standards",
        sa.column("id", postgresql.UUID),
        sa.column("tenant_id", postgresql.UUID),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("organization", sa.String),
        sa.column("year", sa.String),
        sa.column("status", sa.String),
        sa.column("is_active", sa.Boolean),
    )

    for code, name, org, yr in standards_data:
        op.execute(
            standards_table.insert().values(
                code=code,
                name=name,
                organization=org,
                year=yr,
                status="CURRENT",
                is_active=True,
            )
        )


def downgrade() -> None:
    """Drops Module 3 tables, columns, and policies in reverse dependency order."""
    # 1. Drop added columns from laboratory_sections
    op.drop_column("laboratory_sections", "default_test_ids")
    op.drop_column("laboratory_sections", "numbering_prefix")
    op.drop_column("laboratory_sections", "operational_settings")

    # 2. Drop tables in reverse order
    tables = [
        "laboratory_operational_settings",
        "numbering_sequences",
        "report_templates",
        "datasheet_templates",
        "instrument_maintenance_logs",
        "instrument_calibrations",
        "instruments",
        "test_pricing_rules",
        "laboratory_enabled_tests",
        "master_tests",
        "formula_versions",
        "calculation_formulas",
        "test_methods",
        "test_standards",
        "measurement_units",
    ]

    for tbl in tables:
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
