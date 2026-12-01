"""Module 9 — Billing, Invoicing, Payments, Customer Ledger & GST Management Schema.

Revision ID: 0024_module9_billing_schema
Revises: 0023_notification_escalation_pipeline
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_module9_billing_schema"
down_revision: str | None = "0023_notification_escalation_pipeline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UTC_NOW = sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)")


def _id_col() -> sa.Column[object]:
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False)


def _tenant_col(*, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(
        "tenant_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=nullable,
    )


def _money_col(
    name: str,
    *,
    precision: int = 14,
    scale: int = 2,
    nullable: bool = False,
    server_default: str | None = None,
) -> sa.Column[object]:
    kwargs: dict[str, object] = {"nullable": nullable}
    if server_default is not None:
        kwargs["server_default"] = sa.text(server_default)
    return sa.Column(name, sa.Numeric(precision, scale), **kwargs)


def _timestamp_cols() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=_UTC_NOW,
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=_UTC_NOW,
            nullable=False,
        ),
    ]


def _audit_actor_cols() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    ]


_TENANT_ONLY_TABLES: tuple[str, ...] = (
    "tax_configurations",
    "tax_components",
    "tax_rules",
    "approval_requests",
    "approval_decisions",
    "pricing_charge_rules",
    "service_pricing_snapshots",
    "payment_verification_policies",
    "credit_policies",
    "billing_trigger_policies",
    "terms_and_conditions_templates",
    "payment_instruction_templates",
    "bank_accounts",
    "expense_approval_policies",
    "quotations",
    "quotation_items",
    "proforma_invoices",
    "proforma_invoice_items",
    "invoices",
    "invoice_items",
    "billing_links",
    "payments",
    "payment_allocations",
    "payment_receipts",
    "payment_gateway_configs",
    "payment_webhook_events",
    "customer_ledger_entries",
    "opening_balance_entries",
    "collection_follow_up_notes",
    "credit_notes",
    "credit_note_items",
    "debit_notes",
    "debit_note_items",
    "refunds",
    "vendors",
    "expenses",
    "financial_periods",
)

_STARTER_NULLABLE_TABLES: tuple[str, ...] = (
    "hsn_sac_master",
    "gstin_validation_rules",
    "rounding_rules",
    "approval_policies",
    "payment_methods",
    "ageing_bucket_definitions",
    "document_labels",
    "collection_statuses",
    "expense_categories",
    "financial_report_definitions",
)


def upgrade() -> None:
    """Create Module 9 schema extensions, billing/ledger tables, RLS policies, and triggers."""
    # ------------------------------------------------------------------
    # 1. Existing table extensions without new-table FK dependencies
    # ------------------------------------------------------------------
    op.add_column("laboratories", sa.Column("state_code", sa.String(10), nullable=True))

    op.add_column("customers", sa.Column("billing_name", sa.String(255), nullable=True))
    op.add_column(
        "customers", sa.Column("credit_period_days_override", sa.Integer(), nullable=True)
    )
    op.add_column(
        "customers",
        sa.Column(
            "credit_hold_status",
            sa.String(30),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
    )
    op.add_column("customers", sa.Column("state_code", sa.String(10), nullable=True))

    op.add_column("customer_addresses", sa.Column("state_code", sa.String(10), nullable=True))

    op.add_column(
        "numbering_sequences",
        sa.Column(
            "is_gapless",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.add_column(
        "workflow_state_definitions",
        sa.Column("posts_to_ledger", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "workflow_state_definitions",
        sa.Column(
            "counts_as_outstanding",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "workflow_state_definitions",
        sa.Column("is_immutable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "workflow_state_definitions",
        sa.Column(
            "is_financial_terminal",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "workflow_state_definitions",
        sa.Column("allows_billing", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    # ------------------------------------------------------------------
    # 2. Configuration, Tax/GST, Policy, Approval & Snapshot Tables
    # ------------------------------------------------------------------
    op.create_table(
        "tax_configurations",
        _id_col(),
        _tenant_col(),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("tax_regime", sa.String(30), server_default=sa.text("'GST'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "effective_from", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False
        ),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("validated_by_professional_name", sa.String(150), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_tax_configurations_tenant_id", "tax_configurations", ["tenant_id"])
    op.create_index(
        "uq_tax_configurations_tenant_code_ver",
        "tax_configurations",
        ["tenant_id", "code", "version"],
        unique=True,
    )

    op.create_table(
        "tax_components",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("component_code", sa.String(30), nullable=False),
        sa.Column("component_name", sa.String(100), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_tax_components_tenant_id", "tax_components", ["tenant_id"])
    op.create_index(
        "ix_tax_components_tax_configuration_id",
        "tax_components",
        ["tax_configuration_id"],
    )
    op.create_index(
        "uq_tax_components_cfg_code",
        "tax_components",
        ["tenant_id", "tax_configuration_id", "component_code"],
        unique=True,
    )

    op.create_table(
        "tax_rules",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("supply_category", sa.String(40), nullable=False),
        sa.Column(
            "place_of_supply_mode",
            sa.String(50),
            server_default=sa.text("'ANY'"),
            nullable=False,
        ),
        sa.Column(
            "component_rates_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_reverse_charge", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "effective_from", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False
        ),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_tax_rules_tenant_id", "tax_rules", ["tenant_id"])
    op.create_index("ix_tax_rules_tax_configuration_id", "tax_rules", ["tax_configuration_id"])
    op.create_index(
        "ix_tax_rules_lookup",
        "tax_rules",
        ["tenant_id", "tax_configuration_id", "supply_category", "is_active"],
    )

    op.create_table(
        "hsn_sac_master",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("code_type", sa.String(10), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column(
            "default_tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "effective_from", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False
        ),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_hsn_sac_master_tenant_id", "hsn_sac_master", ["tenant_id"])
    op.create_index("uq_hsn_sac_tenant_code", "hsn_sac_master", ["tenant_id", "code"], unique=True)

    op.create_table(
        "gstin_validation_rules",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("country_code", sa.String(10), nullable=False),
        sa.Column("regex_pattern", sa.String(255), nullable=False),
        sa.Column("checksum_algorithm", sa.String(50), nullable=False),
        sa.Column(
            "state_code_map_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_gstin_validation_rules_tenant_id", "gstin_validation_rules", ["tenant_id"])
    op.create_index(
        "uq_gstin_validation_rules_tenant_country",
        "gstin_validation_rules",
        ["tenant_id", "country_code"],
        unique=True,
    )

    op.create_table(
        "rounding_rules",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column(
            "rounding_scope",
            sa.String(30),
            server_default=sa.text("'INVOICE_LEVEL'"),
            nullable=False,
        ),
        sa.Column(
            "rounding_mode",
            sa.String(30),
            server_default=sa.text("'HALF_UP'"),
            nullable=False,
        ),
        sa.Column("decimal_places", sa.Integer(), server_default=sa.text("2"), nullable=False),
        sa.Column(
            "emit_round_off_line", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_rounding_rules_tenant_id", "rounding_rules", ["tenant_id"])
    op.create_index(
        "uq_rounding_rules_tenant_code", "rounding_rules", ["tenant_id", "code"], unique=True
    )

    op.create_table(
        "approval_policies",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("subject_type", sa.String(60), nullable=False),
        sa.Column("required_levels", sa.Integer(), server_default=sa.text("1"), nullable=False),
        _money_col("min_amount_threshold"),
        sa.Column(
            "approver_role_codes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "enforce_maker_checker", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("required_levels >= 1", name="approval_policies_levels_positive"),
        sa.CheckConstraint("min_amount_threshold >= 0", name="approval_policies_threshold_nonneg"),
    )
    op.create_index("ix_approval_policies_tenant_id", "approval_policies", ["tenant_id"])
    op.create_index(
        "uq_approval_policies_tenant_subject",
        "approval_policies",
        ["tenant_id", "subject_type", "min_amount_threshold"],
        unique=True,
    )

    op.create_table(
        "approval_requests",
        _id_col(),
        _tenant_col(),
        sa.Column("subject_type", sa.String(60), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_policies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(30), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requested_at", sa.DateTime(timezone=True), server_default=_UTC_NOW, nullable=False
        ),
        sa.Column("current_level", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("required_levels", sa.Integer(), server_default=sa.text("1"), nullable=False),
        _money_col("amount_snapshot", nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_approval_requests_tenant_id", "approval_requests", ["tenant_id"])
    op.create_index(
        "ix_approval_requests_subject",
        "approval_requests",
        ["tenant_id", "subject_type", "subject_id"],
    )

    op.create_table(
        "approval_decisions",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("level_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column(
            "decided_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), server_default=_UTC_NOW, nullable=False
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_approval_decisions_tenant_id", "approval_decisions", ["tenant_id"])
    op.create_index(
        "ix_approval_decisions_approval_request_id",
        "approval_decisions",
        ["approval_request_id"],
    )

    op.create_table(
        "pricing_charge_rules",
        _id_col(),
        _tenant_col(),
        sa.Column("charge_type", sa.String(50), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(150), nullable=False),
        sa.Column(
            "calculation_mode",
            sa.String(30),
            server_default=sa.text("'FLAT_AMOUNT'"),
            nullable=False,
        ),
        _money_col("amount_or_percent", precision=12, scale=2),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column(
            "tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("amount_or_percent >= 0", name="pricing_charge_rules_nonneg"),
    )
    op.create_index("ix_pricing_charge_rules_tenant_id", "pricing_charge_rules", ["tenant_id"])
    op.create_index(
        "uq_pricing_charge_rules_tenant_code",
        "pricing_charge_rules",
        ["tenant_id", "code"],
        unique=True,
    )

    # Extend laboratory_enabled_tests and test_pricing_rules now that tax_configurations/hsn_sac_master exist
    op.add_column(
        "laboratory_enabled_tests",
        sa.Column(
            "tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "laboratory_enabled_tests",
        sa.Column(
            "hsn_sac_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hsn_sac_master.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.add_column(
        "test_pricing_rules",
        sa.Column(
            "pricing_dimension",
            sa.String(40),
            server_default=sa.text("'CUSTOMER_RATE'"),
            nullable=False,
        ),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column("material_category_code", sa.String(60), nullable=True),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column("contract_code", sa.String(80), nullable=True),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column("min_quantity", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column("discount_percent", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "test_pricing_rules",
        sa.Column("priority_order", sa.Integer(), server_default=sa.text("100"), nullable=False),
    )

    op.create_table(
        "service_pricing_snapshots",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "master_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("master_tests.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "lab_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "pricing_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_pricing_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pricing_source", sa.String(50), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("base_unit_rate"),
        _money_col("applied_unit_rate"),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column(
            "discount_percent", sa.Numeric(5, 2), server_default=sa.text("0.00"), nullable=False
        ),
        _money_col("discount_amount"),
        _money_col("additional_charges_amount"),
        sa.Column(
            "surcharges_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "minimum_charge_applied", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        _money_col("taxable_value"),
        sa.Column(
            "tax_configuration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tax_configurations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("supply_category", sa.String(40), nullable=True),
        sa.Column(
            "tax_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        _money_col("tax_amount"),
        _money_col("line_total"),
        sa.Column("effective_date_used", sa.Date(), nullable=False),
        sa.Column("snapshot_hash_sha256", sa.String(64), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("quantity > 0", name="service_pricing_snapshots_qty_pos"),
        sa.CheckConstraint("taxable_value >= 0", name="service_pricing_snapshots_taxable_nonneg"),
        sa.CheckConstraint("line_total >= 0", name="service_pricing_snapshots_total_nonneg"),
    )
    op.create_index(
        "ix_service_pricing_snapshots_tenant_id", "service_pricing_snapshots", ["tenant_id"]
    )

    op.create_table(
        "payment_methods",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column(
            "requires_reference", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "requires_bank_details", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "requires_cheque_details", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "is_online_gateway", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_payment_methods_tenant_id", "payment_methods", ["tenant_id"])
    op.create_index(
        "uq_payment_methods_tenant_code", "payment_methods", ["tenant_id", "code"], unique=True
    )

    op.create_table(
        "payment_verification_policies",
        _id_col(),
        _tenant_col(),
        sa.Column("payment_method_code", sa.String(40), nullable=False),
        _money_col("auto_verify_up_to_amount"),
        sa.Column(
            "require_second_person_verification",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "require_gateway_webhook",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "allowed_verifier_roles_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text('\'["ACCOUNTS_MGR", "LAB_ADMIN"]\'::jsonb'),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint(
            "auto_verify_up_to_amount >= 0",
            name="payment_verif_policies_amount_nonneg",
        ),
    )
    op.create_index(
        "ix_payment_verification_policies_tenant_id",
        "payment_verification_policies",
        ["tenant_id"],
    )
    op.create_index(
        "uq_payment_verif_policy_tenant_method",
        "payment_verification_policies",
        ["tenant_id", "payment_method_code"],
        unique=True,
    )

    op.create_table(
        "ageing_bucket_definitions",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("min_days_overdue", sa.Integer(), nullable=False),
        sa.Column("max_days_overdue", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("color_code", sa.String(30), server_default=sa.text("'slate'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("min_days_overdue >= 0", name="ageing_buckets_min_days_nonneg"),
    )
    op.create_index(
        "ix_ageing_bucket_definitions_tenant_id",
        "ageing_bucket_definitions",
        ["tenant_id"],
    )
    op.create_index(
        "uq_ageing_buckets_tenant_code",
        "ageing_bucket_definitions",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "credit_policies",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "limit_exceeded_action", sa.String(30), server_default=sa.text("'WARN'"), nullable=False
        ),
        sa.Column(
            "check_on_inward_create", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "check_on_inward_accept", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "require_reason_for_override",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "alert_accounts_manager", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.UniqueConstraint("tenant_id", name="uq_credit_policies_tenant_id"),
    )

    op.create_table(
        "billing_trigger_policies",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "trigger_mode",
            sa.String(40),
            server_default=sa.text("'ON_TEST_CONFIRMED'"),
            nullable=False,
        ),
        sa.Column(
            "exclude_internal_retests", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.UniqueConstraint("tenant_id", name="uq_billing_trigger_policies_tenant_id"),
    )

    op.create_table(
        "terms_and_conditions_templates",
        _id_col(),
        _tenant_col(),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("document_type", sa.String(40), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_terms_and_conditions_templates_tenant_id",
        "terms_and_conditions_templates",
        ["tenant_id"],
    )
    op.create_index(
        "uq_terms_templates_tenant_code",
        "terms_and_conditions_templates",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "payment_instruction_templates",
        _id_col(),
        _tenant_col(),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_payment_instruction_templates_tenant_id",
        "payment_instruction_templates",
        ["tenant_id"],
    )
    op.create_index(
        "uq_payment_instr_templates_tenant_code",
        "payment_instruction_templates",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "document_labels",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("document_type", sa.String(40), nullable=False),
        sa.Column("label_key", sa.String(60), nullable=False),
        sa.Column("label_text", sa.Text(), nullable=False),
        sa.Column("locale", sa.String(15), server_default=sa.text("'en'"), nullable=False),
        sa.Column(
            "is_protected_mandatory", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_document_labels_tenant_id", "document_labels", ["tenant_id"])
    op.create_index(
        "uq_document_labels_tenant_code_locale",
        "document_labels",
        ["tenant_id", "code", "locale"],
        unique=True,
    )

    op.create_table(
        "bank_accounts",
        _id_col(),
        _tenant_col(),
        sa.Column("account_label", sa.String(120), nullable=False),
        sa.Column("bank_name", sa.String(150), nullable=False),
        sa.Column("account_holder_name", sa.String(180), nullable=False),
        sa.Column("account_number_masked", sa.String(40), nullable=False),
        sa.Column("encrypted_account_number", sa.Text(), nullable=False),
        sa.Column("ifsc_code", sa.String(20), nullable=True),
        sa.Column("branch_name", sa.String(150), nullable=True),
        sa.Column("upi_id", sa.String(120), nullable=True),
        sa.Column("swift_code", sa.String(20), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_bank_accounts_tenant_id", "bank_accounts", ["tenant_id"])

    op.create_table(
        "collection_statuses",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("color_code", sa.String(30), server_default=sa.text("'slate'"), nullable=False),
        sa.Column("is_terminal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_collection_statuses_tenant_id", "collection_statuses", ["tenant_id"])
    op.create_index(
        "uq_collection_statuses_tenant_code",
        "collection_statuses",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "expense_categories",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column(
            "requires_attachment", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_expense_categories_tenant_id", "expense_categories", ["tenant_id"])
    op.create_index(
        "uq_expense_categories_tenant_code",
        "expense_categories",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "expense_approval_policies",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "expense_category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("expense_categories.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        _money_col("auto_approve_up_to_amount"),
        _money_col("approval_required_above_amount"),
        sa.Column("approver_role_code", sa.String(50), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_expense_approval_policies_tenant_id", "expense_approval_policies", ["tenant_id"]
    )

    op.create_table(
        "financial_report_definitions",
        _id_col(),
        _tenant_col(nullable=True),
        sa.Column("report_code", sa.String(60), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column(
            "supported_exports_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text('\'["JSON", "CSV", "XLSX", "PDF"]\'::jsonb'),
            nullable=False,
        ),
        sa.Column("required_permission_code", sa.String(80), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_financial_report_definitions_tenant_id",
        "financial_report_definitions",
        ["tenant_id"],
    )
    op.create_index(
        "uq_financial_report_defs_tenant_code",
        "financial_report_definitions",
        ["tenant_id", "report_code"],
        unique=True,
    )

    # ------------------------------------------------------------------
    # 3. Quotations, Proforma Invoices, Tax Invoices, Payments & Ledger
    # ------------------------------------------------------------------
    op.create_table(
        "quotations",
        _id_col(),
        _tenant_col(),
        sa.Column("quotation_number", sa.String(80), nullable=False),
        sa.Column("quotation_date", sa.Date(), nullable=False),
        sa.Column("validity_date", sa.Date(), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "inward_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "test_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("billing_address_snapshot", sa.Text(), nullable=True),
        sa.Column("site_address_snapshot", sa.Text(), nullable=True),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("subtotal_amount"),
        _money_col("discount_amount"),
        _money_col("taxable_amount"),
        _money_col("tax_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        _money_col("total_payable_amount"),
        sa.Column("terms_and_conditions", sa.Text(), nullable=True),
        sa.Column(
            "prepared_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "authorized_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        sa.Column("pdf_hash_sha256", sa.String(64), nullable=True),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_payable_amount >= 0", name="quotations_total_nonneg"),
    )
    op.create_index("ix_quotations_tenant_id", "quotations", ["tenant_id"])
    op.create_index("ix_quotations_customer_id", "quotations", ["customer_id"])
    op.create_index("ix_quotations_status", "quotations", ["status"])
    op.create_index(
        "uq_quotations_tenant_number",
        "quotations",
        ["tenant_id", "quotation_number"],
        unique=True,
    )

    op.create_table(
        "quotation_items",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "quotation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("quotations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("line_index", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        _money_col("unit_rate"),
        _money_col("discount_amount"),
        _money_col("taxable_value"),
        _money_col("tax_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        _money_col("line_total"),
        sa.Column(
            "pricing_snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("quantity > 0", name="quotation_items_qty_pos"),
    )
    op.create_index("ix_quotation_items_tenant_id", "quotation_items", ["tenant_id"])
    op.create_index("ix_quotation_items_quotation_id", "quotation_items", ["quotation_id"])

    op.create_table(
        "proforma_invoices",
        _id_col(),
        _tenant_col(),
        sa.Column("proforma_number", sa.String(80), nullable=False),
        sa.Column("proforma_date", sa.Date(), nullable=False),
        sa.Column("validity_date", sa.Date(), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "quotation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("quotations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "inward_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("subtotal_amount"),
        _money_col("discount_amount"),
        _money_col("taxable_amount"),
        _money_col("tax_estimate_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        _money_col("total_amount"),
        sa.Column("payment_instructions", sa.Text(), nullable=True),
        sa.Column("terms_and_conditions", sa.Text(), nullable=True),
        sa.Column("mandatory_marking_text", sa.String(200), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        sa.Column("pdf_hash_sha256", sa.String(64), nullable=True),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_amount >= 0", name="proforma_invoices_total_nonneg"),
    )
    op.create_index("ix_proforma_invoices_tenant_id", "proforma_invoices", ["tenant_id"])
    op.create_index("ix_proforma_invoices_customer_id", "proforma_invoices", ["customer_id"])
    op.create_index("ix_proforma_invoices_status", "proforma_invoices", ["status"])
    op.create_index(
        "uq_proforma_tenant_number",
        "proforma_invoices",
        ["tenant_id", "proforma_number"],
        unique=True,
    )

    op.create_table(
        "proforma_invoice_items",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "proforma_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("proforma_invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("line_index", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        _money_col("unit_rate"),
        _money_col("discount_amount"),
        _money_col("taxable_value"),
        _money_col("tax_estimate_amount"),
        _money_col("line_total"),
        sa.Column(
            "pricing_snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("quantity > 0", name="proforma_items_qty_pos"),
    )
    op.create_index("ix_proforma_invoice_items_tenant_id", "proforma_invoice_items", ["tenant_id"])
    op.create_index(
        "ix_proforma_invoice_items_proforma_invoice_id",
        "proforma_invoice_items",
        ["proforma_invoice_id"],
    )

    op.create_table(
        "invoices",
        _id_col(),
        _tenant_col(),
        sa.Column("invoice_number", sa.String(80), nullable=True),
        sa.Column("draft_reference", sa.String(80), nullable=False),
        sa.Column("financial_year_label", sa.String(20), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "quotation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("quotations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "proforma_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("proforma_invoices.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "inward_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_entries.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("customer_reference", sa.String(120), nullable=True),
        sa.Column("purchase_order_number", sa.String(120), nullable=True),
        sa.Column(
            "lab_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "customer_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("place_of_supply_state_code", sa.String(10), nullable=True),
        sa.Column("supply_category", sa.String(40), nullable=True),
        sa.Column(
            "is_reverse_charge", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("subtotal_amount"),
        _money_col("discount_amount"),
        _money_col("taxable_amount"),
        _money_col("cgst_amount"),
        _money_col("sgst_amount"),
        _money_col("igst_amount"),
        _money_col("cess_amount"),
        _money_col("round_off_amount"),
        _money_col("total_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(40), server_default=sa.text("'DRAFT'"), nullable=False),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "issued_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        sa.Column("pdf_hash_sha256", sa.String(64), nullable=True),
        sa.Column("e_invoice_irn", sa.String(128), nullable=True),
        sa.Column("e_invoice_ack_no", sa.String(64), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_amount >= 0", name="invoices_total_nonneg"),
        sa.CheckConstraint("taxable_amount >= 0", name="invoices_taxable_nonneg"),
    )
    op.create_index("ix_invoices_tenant_id", "invoices", ["tenant_id"])
    op.create_index("ix_invoices_invoice_date", "invoices", ["invoice_date"])
    op.create_index("ix_invoices_due_date", "invoices", ["due_date"])
    op.create_index("ix_invoices_customer_id", "invoices", ["customer_id"])
    op.create_index("ix_invoices_status", "invoices", ["status"])
    op.create_index(
        "uq_invoices_tenant_number",
        "invoices",
        ["tenant_id", "invoice_number"],
        unique=True,
        postgresql_where=sa.text("invoice_number IS NOT NULL"),
    )
    op.create_index(
        "uq_invoices_tenant_idempotency",
        "invoices",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_invoices_tenant_customer_date",
        "invoices",
        ["tenant_id", "customer_id", "invoice_date"],
    )

    op.create_table(
        "invoice_items",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("line_index", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("test_reference_code", sa.String(80), nullable=True),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        _money_col("unit_rate"),
        _money_col("discount_amount"),
        _money_col("taxable_value"),
        sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=False),
        _money_col("cgst_amount"),
        _money_col("sgst_amount"),
        _money_col("igst_amount"),
        _money_col("cess_amount"),
        _money_col("line_total"),
        sa.Column(
            "tax_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "pricing_snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("quantity > 0", name="invoice_items_qty_pos"),
        sa.CheckConstraint("line_total >= 0", name="invoice_items_total_nonneg"),
    )
    op.create_index("ix_invoice_items_tenant_id", "invoice_items", ["tenant_id"])
    op.create_index("ix_invoice_items_invoice_id", "invoice_items", ["invoice_id"])

    op.create_table(
        "billing_links",
        _id_col(),
        _tenant_col(),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "quotation_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("quotation_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "proforma_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("proforma_invoice_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "invoice_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoice_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "is_active_invoice_bill", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_billing_links_tenant_id", "billing_links", ["tenant_id"])
    op.create_index(
        "uq_billing_links_active_invoice_source",
        "billing_links",
        ["tenant_id", "source_type", "source_id"],
        unique=True,
        postgresql_where=sa.text("is_active_invoice_bill = true AND invoice_item_id IS NOT NULL"),
    )

    op.create_table(
        "payments",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "primary_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("payment_date", sa.Date(), nullable=False),
        _money_col("amount"),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("payment_method_code", sa.String(40), nullable=False),
        sa.Column("payment_reference", sa.String(150), nullable=True),
        sa.Column("bank_details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("cheque_number", sa.String(60), nullable=True),
        sa.Column("cheque_date", sa.Date(), nullable=True),
        sa.Column("attachment_file_key", sa.String(500), nullable=True),
        sa.Column(
            "received_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "verified_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_advance", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("amount > 0", name="payments_amount_positive"),
    )
    op.create_index("ix_payments_tenant_id", "payments", ["tenant_id"])
    op.create_index("ix_payments_customer_id", "payments", ["customer_id"])
    op.create_index("ix_payments_payment_date", "payments", ["payment_date"])
    op.create_index("ix_payments_status", "payments", ["status"])
    op.create_index(
        "uq_payments_tenant_method_ref",
        "payments",
        ["tenant_id", "payment_method_code", "payment_reference"],
        unique=True,
        postgresql_where=sa.text("payment_reference IS NOT NULL"),
    )
    op.create_index(
        "uq_payments_tenant_idempotency",
        "payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "payment_allocations",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        _money_col("allocated_amount"),
        sa.Column(
            "allocated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "allocated_at", sa.DateTime(timezone=True), server_default=_UTC_NOW, nullable=False
        ),
        sa.Column("is_reversed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("allocated_amount > 0", name="payment_allocations_amount_positive"),
    )
    op.create_index("ix_payment_allocations_tenant_id", "payment_allocations", ["tenant_id"])
    op.create_index("ix_payment_allocations_payment_id", "payment_allocations", ["payment_id"])
    op.create_index("ix_payment_allocations_invoice_id", "payment_allocations", ["invoice_id"])

    op.create_table(
        "payment_receipts",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("receipt_number", sa.String(80), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False),
        sa.Column(
            "is_advance_receipt", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        sa.Column("pdf_hash_sha256", sa.String(64), nullable=True),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_payment_receipts_tenant_id", "payment_receipts", ["tenant_id"])
    op.create_index(
        "uq_payment_receipts_tenant_number",
        "payment_receipts",
        ["tenant_id", "receipt_number"],
        unique=True,
    )

    op.create_table(
        "payment_gateway_configs",
        _id_col(),
        _tenant_col(),
        sa.Column("provider_code", sa.String(50), nullable=False),
        sa.Column("encrypted_credentials", sa.Text(), nullable=False),
        sa.Column("encrypted_webhook_secret", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_payment_gateway_configs_tenant_id", "payment_gateway_configs", ["tenant_id"]
    )
    op.create_index(
        "uq_payment_gw_cfg_tenant_provider",
        "payment_gateway_configs",
        ["tenant_id", "provider_code"],
        unique=True,
    )

    op.create_table(
        "payment_webhook_events",
        _id_col(),
        _tenant_col(),
        sa.Column("provider_code", sa.String(50), nullable=False),
        sa.Column("provider_event_id", sa.String(150), nullable=False),
        sa.Column("signature_verified", sa.Boolean(), nullable=False),
        sa.Column("payload_hash_sha256", sa.String(64), nullable=False),
        sa.Column("processing_status", sa.String(30), nullable=False),
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_timestamp_cols(),
    )
    op.create_index("ix_payment_webhook_events_tenant_id", "payment_webhook_events", ["tenant_id"])
    op.create_index(
        "uq_payment_webhook_provider_event",
        "payment_webhook_events",
        ["tenant_id", "provider_code", "provider_event_id"],
        unique=True,
    )

    op.create_table(
        "customer_ledger_entries",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), server_default=_UTC_NOW, nullable=False),
        sa.Column("entry_type", sa.String(40), nullable=False),
        sa.Column("source_entity_type", sa.String(50), nullable=False),
        sa.Column("source_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_document_number", sa.String(80), nullable=True),
        sa.Column("particulars", sa.String(300), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("debit_amount"),
        _money_col("credit_amount"),
        sa.Column(
            "reversal_of_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_ledger_entries.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "posted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=_UTC_NOW, nullable=False
        ),
        sa.CheckConstraint("debit_amount >= 0", name="ledger_debit_nonneg"),
        sa.CheckConstraint("credit_amount >= 0", name="ledger_credit_nonneg"),
        sa.CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)",
            name="ledger_single_side_nonzero",
        ),
    )
    op.create_index(
        "ix_customer_ledger_entries_tenant_id", "customer_ledger_entries", ["tenant_id"]
    )
    op.create_index(
        "ix_customer_ledger_entries_customer_id", "customer_ledger_entries", ["customer_id"]
    )
    op.create_index(
        "ix_customer_ledger_entries_transaction_date",
        "customer_ledger_entries",
        ["transaction_date"],
    )
    op.create_index(
        "ix_ledger_tenant_customer_date",
        "customer_ledger_entries",
        ["tenant_id", "customer_id", "transaction_date", "posted_at"],
    )
    op.create_index(
        "ix_ledger_source_ref",
        "customer_ledger_entries",
        ["tenant_id", "source_entity_type", "source_entity_id"],
    )

    op.create_table(
        "opening_balance_entries",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("balance_side", sa.String(10), nullable=False),
        _money_col("amount"),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "posted_ledger_entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_ledger_entries.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("amount > 0", name="opening_balance_amount_positive"),
    )
    op.create_index(
        "ix_opening_balance_entries_tenant_id", "opening_balance_entries", ["tenant_id"]
    )
    op.create_index(
        "ix_opening_balance_entries_customer_id", "opening_balance_entries", ["customer_id"]
    )

    op.create_table(
        "collection_follow_up_notes",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("collection_status_code", sa.String(40), nullable=False),
        sa.Column("commitment_date", sa.Date(), nullable=True),
        sa.Column("note_text", sa.Text(), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index(
        "ix_collection_follow_up_notes_tenant_id", "collection_follow_up_notes", ["tenant_id"]
    )
    op.create_index(
        "ix_collection_follow_up_notes_customer_id",
        "collection_follow_up_notes",
        ["customer_id"],
    )

    op.create_table(
        "credit_notes",
        _id_col(),
        _tenant_col(),
        sa.Column("credit_note_number", sa.String(80), nullable=True),
        sa.Column("credit_note_date", sa.Date(), nullable=False),
        sa.Column(
            "original_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reason_text", sa.Text(), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("taxable_amount"),
        _money_col("tax_amount"),
        _money_col("total_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_amount > 0", name="credit_notes_total_pos"),
    )
    op.create_index("ix_credit_notes_tenant_id", "credit_notes", ["tenant_id"])
    op.create_index("ix_credit_notes_original_invoice_id", "credit_notes", ["original_invoice_id"])
    op.create_index("ix_credit_notes_customer_id", "credit_notes", ["customer_id"])
    op.create_index(
        "uq_credit_notes_tenant_number",
        "credit_notes",
        ["tenant_id", "credit_note_number"],
        unique=True,
        postgresql_where=sa.text("credit_note_number IS NOT NULL"),
    )

    op.create_table(
        "credit_note_items",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "credit_note_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("credit_notes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "original_invoice_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoice_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        _money_col("unit_rate"),
        _money_col("taxable_value"),
        _money_col("tax_amount"),
        _money_col("line_total"),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_credit_note_items_tenant_id", "credit_note_items", ["tenant_id"])
    op.create_index("ix_credit_note_items_credit_note_id", "credit_note_items", ["credit_note_id"])

    op.create_table(
        "debit_notes",
        _id_col(),
        _tenant_col(),
        sa.Column("debit_note_number", sa.String(80), nullable=True),
        sa.Column("debit_note_date", sa.Date(), nullable=False),
        sa.Column(
            "original_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reason_text", sa.Text(), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        _money_col("taxable_amount"),
        _money_col("tax_amount"),
        _money_col("total_amount"),
        sa.Column(
            "tax_breakup_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pdf_file_key", sa.String(500), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_amount > 0", name="debit_notes_total_pos"),
    )
    op.create_index("ix_debit_notes_tenant_id", "debit_notes", ["tenant_id"])
    op.create_index("ix_debit_notes_original_invoice_id", "debit_notes", ["original_invoice_id"])
    op.create_index("ix_debit_notes_customer_id", "debit_notes", ["customer_id"])
    op.create_index(
        "uq_debit_notes_tenant_number",
        "debit_notes",
        ["tenant_id", "debit_note_number"],
        unique=True,
        postgresql_where=sa.text("debit_note_number IS NOT NULL"),
    )

    op.create_table(
        "debit_note_items",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "debit_note_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("debit_notes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "original_invoice_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoice_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        _money_col("unit_rate"),
        _money_col("taxable_value"),
        _money_col("tax_amount"),
        _money_col("line_total"),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_debit_note_items_tenant_id", "debit_note_items", ["tenant_id"])
    op.create_index("ix_debit_note_items_debit_note_id", "debit_note_items", ["debit_note_id"])

    op.create_table(
        "refunds",
        _id_col(),
        _tenant_col(),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "original_payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("refund_date", sa.Date(), nullable=False),
        _money_col("refund_amount"),
        sa.Column("refund_method_code", sa.String(40), nullable=False),
        sa.Column(
            "reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reason_text", sa.Text(), nullable=False),
        sa.Column(
            "convert_to_customer_credit",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("supporting_attachment_key", sa.String(500), nullable=True),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("refund_amount > 0", name="refunds_amount_positive"),
    )
    op.create_index("ix_refunds_tenant_id", "refunds", ["tenant_id"])
    op.create_index("ix_refunds_customer_id", "refunds", ["customer_id"])
    op.create_index("ix_refunds_original_payment_id", "refunds", ["original_payment_id"])
    op.create_index(
        "uq_refunds_tenant_idempotency",
        "refunds",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "vendors",
        _id_col(),
        _tenant_col(),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("gstin", sa.String(20), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("contact_phone", sa.String(30), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamp_cols(),
        *_audit_actor_cols(),
    )
    op.create_index("ix_vendors_tenant_id", "vendors", ["tenant_id"])
    op.create_index("uq_vendors_tenant_name", "vendors", ["tenant_id", "name"], unique=True)

    op.create_table(
        "expenses",
        _id_col(),
        _tenant_col(),
        sa.Column("expense_number", sa.String(80), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column(
            "vendor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("vendors.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "expense_category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("expense_categories.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "instrument_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("instruments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        _money_col("amount"),
        _money_col("tax_amount"),
        _money_col("total_amount"),
        sa.Column("tax_details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("vendor_gstin", sa.String(20), nullable=True),
        sa.Column("payment_method_code", sa.String(40), nullable=False),
        sa.Column("bill_attachment_key", sa.String(500), nullable=True),
        sa.Column(
            "entered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "approval_request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("total_amount >= 0", name="expenses_total_nonneg"),
    )
    op.create_index("ix_expenses_tenant_id", "expenses", ["tenant_id"])
    op.create_index("ix_expenses_expense_date", "expenses", ["expense_date"])
    op.create_index(
        "uq_expenses_tenant_number", "expenses", ["tenant_id", "expense_number"], unique=True
    )

    op.create_table(
        "financial_periods",
        _id_col(),
        _tenant_col(),
        sa.Column("period_code", sa.String(30), nullable=False),
        sa.Column("financial_year_label", sa.String(20), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(30), server_default=sa.text("'OPEN'"), nullable=False),
        sa.Column(
            "closed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reopened_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reopen_reason", sa.Text(), nullable=True),
        sa.Column("closing_summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        *_timestamp_cols(),
        *_audit_actor_cols(),
        sa.CheckConstraint("period_end >= period_start", name="financial_periods_date_order"),
    )
    op.create_index("ix_financial_periods_tenant_id", "financial_periods", ["tenant_id"])
    op.create_index(
        "uq_financial_periods_tenant_code",
        "financial_periods",
        ["tenant_id", "period_code"],
        unique=True,
    )

    # ------------------------------------------------------------------
    # 4. PostgreSQL Row-Level Security (RLS)
    # ------------------------------------------------------------------
    for tbl in _TENANT_ONLY_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"""
            CREATE POLICY {tbl}_tenant_isolation ON {tbl}
            FOR ALL
            USING (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
        """)

    for tbl in _STARTER_NULLABLE_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"""
            CREATE POLICY {tbl}_tenant_isolation ON {tbl}
            FOR ALL
            USING (
                tenant_id IS NULL
                OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
        """)

    # ------------------------------------------------------------------
    # 5. Append-Only & Issued Document Immutability Triggers
    # ------------------------------------------------------------------
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_customer_ledger_entry_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'customer_ledger_entries is append-only; UPDATE and DELETE are prohibited';
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_customer_ledger_entries_immutable
        BEFORE UPDATE OR DELETE ON customer_ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION prevent_customer_ledger_entry_mutation();
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_locked_invoice_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.is_locked THEN
                    RAISE EXCEPTION 'Issued invoice % is locked and cannot be deleted', OLD.id;
                END IF;
                RETURN OLD;
            END IF;

            IF OLD.is_locked THEN
                -- Allow only explicit first-time cancellation metadata or first-time PDF/e-invoice attachment
                IF (
                    NEW.tenant_id = OLD.tenant_id
                    AND NEW.invoice_number IS NOT DISTINCT FROM OLD.invoice_number
                    AND NEW.draft_reference = OLD.draft_reference
                    AND NEW.invoice_date = OLD.invoice_date
                    AND NEW.due_date = OLD.due_date
                    AND NEW.customer_id = OLD.customer_id
                    AND NEW.currency_code = OLD.currency_code
                    AND NEW.subtotal_amount = OLD.subtotal_amount
                    AND NEW.discount_amount = OLD.discount_amount
                    AND NEW.taxable_amount = OLD.taxable_amount
                    AND NEW.cgst_amount = OLD.cgst_amount
                    AND NEW.sgst_amount = OLD.sgst_amount
                    AND NEW.igst_amount = OLD.igst_amount
                    AND NEW.cess_amount = OLD.cess_amount
                    AND NEW.round_off_amount = OLD.round_off_amount
                    AND NEW.total_amount = OLD.total_amount
                    AND NEW.is_locked = OLD.is_locked
                ) AND (
                    (OLD.cancelled_at IS NULL AND NEW.cancelled_at IS NOT NULL AND NEW.status = 'CANCELLED')
                    OR (
                        NEW.cancelled_at IS NOT DISTINCT FROM OLD.cancelled_at
                        AND NEW.status = OLD.status
                        AND (
                            (OLD.pdf_file_key IS NULL AND NEW.pdf_file_key IS NOT NULL)
                            OR (OLD.e_invoice_irn IS NULL AND NEW.e_invoice_irn IS NOT NULL)
                        )
                    )
                ) THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'Issued invoice % is immutable after locking', OLD.id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_invoices_locked_immutable
        BEFORE UPDATE OR DELETE ON invoices
        FOR EACH ROW
        EXECUTE FUNCTION prevent_locked_invoice_mutation();
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_locked_financial_doc_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.is_locked THEN
                    RAISE EXCEPTION 'Locked financial document % in % cannot be deleted', OLD.id, TG_TABLE_NAME;
                END IF;
                RETURN OLD;
            END IF;

            IF OLD.is_locked THEN
                IF (
                    OLD.pdf_file_key IS NULL
                    AND NEW.pdf_file_key IS NOT NULL
                    AND NEW.is_locked = OLD.is_locked
                    AND NEW.status = OLD.status
                ) THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'Locked financial document % in % is immutable', OLD.id, TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    for doc_tbl in ("credit_notes", "debit_notes", "payment_receipts"):
        op.execute(f"""
            CREATE TRIGGER trg_{doc_tbl}_locked_immutable
            BEFORE UPDATE OR DELETE ON {doc_tbl}
            FOR EACH ROW
            EXECUTE FUNCTION prevent_locked_financial_doc_mutation();
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_locked_line_item_mutation()
        RETURNS TRIGGER AS $$
        DECLARE
            parent_locked BOOLEAN;
            parent_id UUID;
        BEGIN
            IF TG_TABLE_NAME = 'invoice_items' THEN
                parent_id := COALESCE(NEW.invoice_id, OLD.invoice_id);
                SELECT is_locked INTO parent_locked FROM invoices WHERE id = parent_id;
            ELSIF TG_TABLE_NAME = 'credit_note_items' THEN
                parent_id := COALESCE(NEW.credit_note_id, OLD.credit_note_id);
                SELECT is_locked INTO parent_locked FROM credit_notes WHERE id = parent_id;
            ELSIF TG_TABLE_NAME = 'debit_note_items' THEN
                parent_id := COALESCE(NEW.debit_note_id, OLD.debit_note_id);
                SELECT is_locked INTO parent_locked FROM debit_notes WHERE id = parent_id;
            END IF;

            IF COALESCE(parent_locked, false) THEN
                RAISE EXCEPTION 'Line items of locked financial document % (%) are immutable', parent_id, TG_TABLE_NAME;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    for item_tbl in ("invoice_items", "credit_note_items", "debit_note_items"):
        op.execute(f"""
            CREATE TRIGGER trg_{item_tbl}_locked_immutable
            BEFORE INSERT OR UPDATE OR DELETE ON {item_tbl}
            FOR EACH ROW
            EXECUTE FUNCTION prevent_locked_line_item_mutation();
        """)


def downgrade() -> None:
    """Drop Module 9 triggers, policies, tables, and column extensions cleanly."""
    for item_tbl in ("debit_note_items", "credit_note_items", "invoice_items"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{item_tbl}_locked_immutable ON {item_tbl};")
    op.execute("DROP FUNCTION IF EXISTS prevent_locked_line_item_mutation();")

    for doc_tbl in ("payment_receipts", "debit_notes", "credit_notes"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{doc_tbl}_locked_immutable ON {doc_tbl};")
    op.execute("DROP FUNCTION IF EXISTS prevent_locked_financial_doc_mutation();")

    op.execute("DROP TRIGGER IF EXISTS trg_invoices_locked_immutable ON invoices;")
    op.execute("DROP FUNCTION IF EXISTS prevent_locked_invoice_mutation();")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_customer_ledger_entries_immutable ON customer_ledger_entries;"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_customer_ledger_entry_mutation();")

    for tbl in reversed(_STARTER_NULLABLE_TABLES + _TENANT_ONLY_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl};")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")

    # Drop ledger & document tables in reverse dependency order
    op.drop_table("financial_periods")
    op.drop_table("expenses")
    op.drop_table("vendors")
    op.drop_table("refunds")
    op.drop_table("debit_note_items")
    op.drop_table("debit_notes")
    op.drop_table("credit_note_items")
    op.drop_table("credit_notes")
    op.drop_table("collection_follow_up_notes")
    op.drop_table("opening_balance_entries")
    op.drop_table("customer_ledger_entries")
    op.drop_table("payment_webhook_events")
    op.drop_table("payment_gateway_configs")
    op.drop_table("payment_receipts")
    op.drop_table("payment_allocations")
    op.drop_table("payments")
    op.drop_table("billing_links")
    op.drop_table("invoice_items")
    op.drop_table("invoices")
    op.drop_table("proforma_invoice_items")
    op.drop_table("proforma_invoices")
    op.drop_table("quotation_items")
    op.drop_table("quotations")

    op.drop_table("financial_report_definitions")
    op.drop_table("expense_approval_policies")
    op.drop_table("expense_categories")
    op.drop_table("collection_statuses")
    op.drop_table("bank_accounts")
    op.drop_table("document_labels")
    op.drop_table("payment_instruction_templates")
    op.drop_table("terms_and_conditions_templates")
    op.drop_table("billing_trigger_policies")
    op.drop_table("credit_policies")
    op.drop_table("ageing_bucket_definitions")
    op.drop_table("payment_verification_policies")
    op.drop_table("payment_methods")
    op.drop_table("service_pricing_snapshots")

    # Revert test_pricing_rules and laboratory_enabled_tests extensions
    op.drop_column("test_pricing_rules", "priority_order")
    op.drop_column("test_pricing_rules", "discount_percent")
    op.drop_column("test_pricing_rules", "min_quantity")
    op.drop_column("test_pricing_rules", "contract_code")
    op.drop_column("test_pricing_rules", "material_category_code")
    op.drop_column("test_pricing_rules", "section_id")
    op.drop_column("test_pricing_rules", "pricing_dimension")

    op.drop_column("laboratory_enabled_tests", "hsn_sac_id")
    op.drop_column("laboratory_enabled_tests", "tax_configuration_id")

    op.drop_table("pricing_charge_rules")
    op.drop_table("approval_decisions")
    op.drop_table("approval_requests")
    op.drop_table("approval_policies")
    op.drop_table("rounding_rules")
    op.drop_table("gstin_validation_rules")
    op.drop_table("hsn_sac_master")
    op.drop_table("tax_rules")
    op.drop_table("tax_components")
    op.drop_table("tax_configurations")

    op.drop_column("workflow_state_definitions", "allows_billing")
    op.drop_column("workflow_state_definitions", "is_financial_terminal")
    op.drop_column("workflow_state_definitions", "is_immutable")
    op.drop_column("workflow_state_definitions", "counts_as_outstanding")
    op.drop_column("workflow_state_definitions", "posts_to_ledger")
    op.drop_column("numbering_sequences", "is_gapless")
    op.drop_column("customer_addresses", "state_code")
    op.drop_column("customers", "state_code")
    op.drop_column("customers", "credit_hold_status")
    op.drop_column("customers", "credit_period_days_override")
    op.drop_column("customers", "billing_name")
    op.drop_column("laboratories", "state_code")
