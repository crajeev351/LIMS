"""Module 1 Core Domain Schema Migration (Super Admin, Onboarding, Subscriptions, Licenses).

Revision ID: 0002_module_1_schema
Revises: 0001_baseline
Create Date: 2026-11-03 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_module_1_schema"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Creates Module 1 tables, indexes, triggers, and Row-Level Security policies."""
    # --------------------------------------------------------------------------
    # 1. Platform Administration
    # --------------------------------------------------------------------------
    op.create_table(
        "platform_roles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column(
            "permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_system",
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_platform_roles_name")),
    )

    op.create_table(
        "platform_admins",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("mfa_secret", sa.String(length=128), nullable=True),
        sa.Column(
            "is_mfa_enabled",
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
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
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
            ["role_id"],
            ["platform_roles.id"],
            name=op.f("fk_platform_admins_role_id_platform_roles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_admins")),
        sa.UniqueConstraint("email", name=op.f("uq_platform_admins_email")),
    )
    op.create_index(op.f("ix_platform_admins_email"), "platform_admins", ["email"], unique=True)
    op.create_index(
        op.f("ix_platform_admins_role_id"), "platform_admins", ["role_id"], unique=False
    )

    op.create_table(
        "audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("actor_type", sa.String(length=30), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=100), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('PLATFORM_ADMIN', 'LAB_USER', 'SYSTEM')",
            name=op.f("ck_audit_logs_ck_audit_logs_actor_type"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(op.f("ix_audit_logs_action"), "audit_logs", ["action"], unique=False)
    op.create_index(op.f("ix_audit_logs_actor_id"), "audit_logs", ["actor_id"], unique=False)
    op.create_index(
        op.f("ix_audit_logs_correlation_id"),
        "audit_logs",
        ["correlation_id"],
        unique=False,
    )
    op.create_index(op.f("ix_audit_logs_created_at"), "audit_logs", ["created_at"], unique=False)
    op.create_index(op.f("ix_audit_logs_entity_id"), "audit_logs", ["entity_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_entity_type"), "audit_logs", ["entity_type"], unique=False)
    op.create_index(
        op.f("ix_audit_logs_laboratory_id"),
        "audit_logs",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(op.f("ix_audit_logs_tenant_id"), "audit_logs", ["tenant_id"], unique=False)
    op.create_index(
        "ix_audit_logs_tenant_created",
        "audit_logs",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_lab_created",
        "audit_logs",
        ["laboratory_id", "created_at"],
        unique=False,
    )

    # --------------------------------------------------------------------------
    # 2. Laboratories, Types & Tenants
    # --------------------------------------------------------------------------
    op.create_table(
        "laboratory_types",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratory_types")),
        sa.UniqueConstraint("code", name=op.f("uq_laboratory_types_code")),
        sa.UniqueConstraint("name", name=op.f("uq_laboratory_types_name")),
    )

    op.create_table(
        "laboratories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("lab_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=False),
        sa.Column("gst_number", sa.String(length=15), nullable=True),
        sa.Column("pan_number", sa.String(length=10), nullable=True),
        sa.Column("contact_number", sa.String(length=20), nullable=False),
        sa.Column("official_email", sa.String(length=255), nullable=False),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("address_line1", sa.String(length=255), nullable=False),
        sa.Column("address_line2", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("pincode", sa.String(length=20), nullable=False),
        sa.Column(
            "country",
            sa.String(length=100),
            server_default=sa.text("'India'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'PENDING_ACTIVATION'"),
            nullable=False,
        ),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suspended_reason", sa.String(length=500), nullable=True),
        sa.Column("internal_notes", sa.String(length=1000), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('PENDING_ACTIVATION', 'ACTIVE', 'SUSPENDED', 'DEACTIVATED')",
            name=op.f("ck_laboratories_ck_laboratories_status"),
        ),
        sa.ForeignKeyConstraint(
            ["lab_type_id"],
            ["laboratory_types.id"],
            name=op.f("fk_laboratories_lab_type_id_laboratory_types"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratories")),
    )
    op.create_index(op.f("ix_laboratories_city"), "laboratories", ["city"], unique=False)
    op.create_index(
        op.f("ix_laboratories_gst_number"), "laboratories", ["gst_number"], unique=False
    )
    op.create_index(
        op.f("ix_laboratories_lab_type_id"),
        "laboratories",
        ["lab_type_id"],
        unique=False,
    )
    op.create_index(op.f("ix_laboratories_name"), "laboratories", ["name"], unique=False)
    op.create_index(
        op.f("ix_laboratories_pan_number"), "laboratories", ["pan_number"], unique=False
    )
    op.create_index(op.f("ix_laboratories_state"), "laboratories", ["state"], unique=False)
    op.create_index(op.f("ix_laboratories_status"), "laboratories", ["status"], unique=False)

    op.create_table(
        "tenants",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("false"),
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
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_tenants_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
        sa.UniqueConstraint("laboratory_id", name=op.f("uq_tenants_laboratory_id")),
        sa.UniqueConstraint("slug", name=op.f("uq_tenants_slug")),
    )
    op.create_index(op.f("ix_tenants_laboratory_id"), "tenants", ["laboratory_id"], unique=True)
    op.create_index(op.f("ix_tenants_slug"), "tenants", ["slug"], unique=True)

    op.create_table(
        "lab_contacts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("designation", sa.String(length=100), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column(
            "is_primary",
            sa.Boolean(),
            server_default=sa.text("false"),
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
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_lab_contacts_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_lab_contacts_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lab_contacts")),
    )
    op.create_index(op.f("ix_lab_contacts_email"), "lab_contacts", ["email"], unique=False)
    op.create_index(
        op.f("ix_lab_contacts_laboratory_id"),
        "lab_contacts",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(op.f("ix_lab_contacts_tenant_id"), "lab_contacts", ["tenant_id"], unique=False)

    op.create_table(
        "lab_users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("normalized_email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("mobile_number", sa.String(length=20), nullable=False),
        sa.Column("designation", sa.String(length=100), nullable=True),
        sa.Column(
            "role",
            sa.String(length=50),
            server_default=sa.text("'LAB_ADMIN'"),
            nullable=False,
        ),
        sa.Column(
            "is_initial_admin",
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
            "is_mfa_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("mfa_secret", sa.String(length=128), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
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
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_lab_users_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_lab_users_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lab_users")),
    )
    op.create_index(
        op.f("ix_lab_users_is_initial_admin"),
        "lab_users",
        ["is_initial_admin"],
        unique=False,
    )
    op.create_index(
        op.f("ix_lab_users_laboratory_id"), "lab_users", ["laboratory_id"], unique=False
    )
    op.create_index(
        op.f("ix_lab_users_normalized_email"),
        "lab_users",
        ["normalized_email"],
        unique=False,
    )
    op.create_index(op.f("ix_lab_users_tenant_id"), "lab_users", ["tenant_id"], unique=False)
    # Unique email per tenant
    op.create_index(
        "uq_lab_users_tenant_normalized_email",
        "lab_users",
        ["tenant_id", "normalized_email"],
        unique=True,
    )
    # Spec Invariant: Exactly ONE initial admin per laboratory
    op.create_index(
        "uq_lab_users_initial_admin_per_lab",
        "lab_users",
        ["laboratory_id"],
        unique=True,
        postgresql_where=sa.text("is_initial_admin = true"),
    )
    # Spec Invariant: Unique normalized email across initial admins
    op.create_index(
        "uq_lab_users_initial_admin_normalized_email",
        "lab_users",
        ["normalized_email"],
        unique=True,
        postgresql_where=sa.text("is_initial_admin = true"),
    )

    # --------------------------------------------------------------------------
    # 3. Subscriptions & Billing
    # --------------------------------------------------------------------------
    op.create_table(
        "subscription_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("base_price_monthly", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "features",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_plans")),
        sa.UniqueConstraint("code", name=op.f("uq_subscription_plans_code")),
        sa.UniqueConstraint("name", name=op.f("uq_subscription_plans_name")),
    )

    op.create_table(
        "subscription_duration_options",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("months", sa.Integer(), nullable=True),
        sa.Column(
            "discount_percentage",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            server_default=sa.text("0"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_duration_options")),
        sa.UniqueConstraint("code", name=op.f("uq_subscription_duration_options_code")),
        sa.UniqueConstraint("name", name=op.f("uq_subscription_duration_options_name")),
    )

    op.create_table(
        "subscriptions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("duration_option_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("custom_duration_days", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("start_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activation_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_trial",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "auto_renew",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("internal_notes", sa.String(length=1000), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('PENDING', 'ACTIVE', 'EXPIRED', 'CANCELLED', 'SUSPENDED')",
            name=op.f("ck_subscriptions_ck_subscriptions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["duration_option_id"],
            ["subscription_duration_options.id"],
            name=op.f("fk_subscriptions_duration_option_id_subscription_duration_options"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_subscriptions_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["subscription_plans.id"],
            name=op.f("fk_subscriptions_plan_id_subscription_plans"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_subscriptions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscriptions")),
    )
    op.create_index(
        op.f("ix_subscriptions_duration_option_id"),
        "subscriptions",
        ["duration_option_id"],
        unique=False,
    )
    op.create_index(op.f("ix_subscriptions_end_date"), "subscriptions", ["end_date"], unique=False)
    op.create_index(
        op.f("ix_subscriptions_laboratory_id"),
        "subscriptions",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(op.f("ix_subscriptions_plan_id"), "subscriptions", ["plan_id"], unique=False)
    op.create_index(op.f("ix_subscriptions_status"), "subscriptions", ["status"], unique=False)
    op.create_index(
        op.f("ix_subscriptions_tenant_id"), "subscriptions", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_subscriptions_lab_status",
        "subscriptions",
        ["laboratory_id", "status"],
        unique=False,
    )

    op.create_table(
        "subscription_transactions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transaction_type", sa.String(length=30), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "tax_amount",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "discount_amount",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column("total_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'INR'"),
            nullable=False,
        ),
        sa.Column(
            "payment_status",
            sa.String(length=30),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("payment_method", sa.String(length=30), nullable=True),
        sa.Column("payment_reference", sa.String(length=100), nullable=True),
        sa.Column("payment_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_by_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint(
            "payment_method IS NULL OR payment_method IN ('BANK_TRANSFER', 'UPI', 'CREDIT_CARD', 'CHEQUE', 'CASH', 'GATEWAY')",
            name=op.f("ck_subscription_transactions_ck_sub_trans_payment_method"),
        ),
        sa.CheckConstraint(
            "payment_status IN ('PENDING', 'PAID', 'PARTIALLY_PAID', 'FAILED', 'REFUNDED')",
            name=op.f("ck_subscription_transactions_ck_sub_trans_payment_status"),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('INITIAL_PAYMENT', 'RENEWAL', 'PARTIAL_PAYMENT', 'REFUND', 'ADJUSTMENT')",
            name=op.f("ck_subscription_transactions_ck_sub_trans_type"),
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_subscription_transactions_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_admin_id"],
            ["platform_admins.id"],
            name=op.f("fk_subscription_transactions_recorded_by_admin_id_platform_admins"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_subscription_transactions_subscription_id_subscriptions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_transactions")),
    )
    op.create_index(
        op.f("ix_subscription_transactions_laboratory_id"),
        "subscription_transactions",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subscription_transactions_payment_status"),
        "subscription_transactions",
        ["payment_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subscription_transactions_recorded_by_admin_id"),
        "subscription_transactions",
        ["recorded_by_admin_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subscription_transactions_subscription_id"),
        "subscription_transactions",
        ["subscription_id"],
        unique=False,
    )
    op.create_index(
        "uq_sub_trans_reference",
        "subscription_transactions",
        ["payment_reference"],
        unique=True,
        postgresql_where=sa.text("payment_reference IS NOT NULL"),
    )

    op.create_table(
        "subscription_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("previous_status", sa.String(length=30), nullable=True),
        sa.Column("new_status", sa.String(length=30), nullable=False),
        sa.Column("effective_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_type", sa.String(length=30), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('PLATFORM_ADMIN', 'SYSTEM', 'LAB_USER')",
            name=op.f("ck_subscription_events_ck_sub_events_actor_type"),
        ),
        sa.CheckConstraint(
            "event_type IN ('CREATED', 'ACTIVATED', 'RENEWED', 'EXPIRED', 'SUSPENDED', 'REACTIVATED', 'CANCELLED')",
            name=op.f("ck_subscription_events_ck_sub_events_type"),
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_subscription_events_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_subscription_events_subscription_id_subscriptions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_events")),
    )
    op.create_index(
        op.f("ix_subscription_events_event_type"),
        "subscription_events",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subscription_events_laboratory_id"),
        "subscription_events",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subscription_events_subscription_id"),
        "subscription_events",
        ["subscription_id"],
        unique=False,
    )

    # --------------------------------------------------------------------------
    # 4. Licenses & Activation Monitoring
    # --------------------------------------------------------------------------
    op.create_table(
        "license_keys",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("registered_email", sa.String(length=255), nullable=False),
        sa.Column("normalized_email", sa.String(length=255), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'GENERATED'"),
            nullable=False,
        ),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("redeemed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('GENERATED', 'SENT', 'REDEEMED', 'EXPIRED', 'REVOKED')",
            name=op.f("ck_license_keys_ck_license_keys_status"),
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_license_keys_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["redeemed_by_user_id"],
            ["lab_users.id"],
            name=op.f("fk_license_keys_redeemed_by_user_id_lab_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_license_keys_subscription_id_subscriptions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_license_keys_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_license_keys")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_license_keys_key_hash")),
    )
    op.create_index(
        op.f("ix_license_keys_expires_at"),
        "license_keys",
        ["expires_at"],
        unique=False,
    )
    op.create_index(op.f("ix_license_keys_key_hash"), "license_keys", ["key_hash"], unique=True)
    op.create_index(
        op.f("ix_license_keys_laboratory_id"),
        "license_keys",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_license_keys_normalized_email"),
        "license_keys",
        ["normalized_email"],
        unique=False,
    )
    op.create_index(op.f("ix_license_keys_status"), "license_keys", ["status"], unique=False)
    op.create_index(
        op.f("ix_license_keys_subscription_id"),
        "license_keys",
        ["subscription_id"],
        unique=False,
    )
    op.create_index(op.f("ix_license_keys_tenant_id"), "license_keys", ["tenant_id"], unique=False)
    # One active or pending key per lab at any time
    op.create_index(
        "uq_license_keys_active_per_lab",
        "license_keys",
        ["laboratory_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('GENERATED', 'SENT')"),
    )

    op.create_table(
        "activation_attempts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("license_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("submitted_email", sa.String(length=255), nullable=False),
        sa.Column("submitted_key_prefix", sa.String(length=4), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=False),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("outcome", sa.String(length=30), nullable=False),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('SUCCESS', 'INVALID_KEY', 'INVALID_EMAIL', 'EXPIRED', 'ALREADY_REDEEMED', 'REVOKED', 'RATE_LIMITED')",
            name=op.f("ck_activation_attempts_ck_activation_attempts_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_activation_attempts_laboratory_id_laboratories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["license_id"],
            ["license_keys.id"],
            name=op.f("fk_activation_attempts_license_id_license_keys"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activation_attempts")),
    )
    op.create_index(
        op.f("ix_activation_attempts_ip_address"),
        "activation_attempts",
        ["ip_address"],
        unique=False,
    )
    op.create_index(
        op.f("ix_activation_attempts_laboratory_id"),
        "activation_attempts",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_activation_attempts_license_id"),
        "activation_attempts",
        ["license_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_activation_attempts_outcome"),
        "activation_attempts",
        ["outcome"],
        unique=False,
    )
    op.create_index(
        op.f("ix_activation_attempts_submitted_email"),
        "activation_attempts",
        ["submitted_email"],
        unique=False,
    )

    op.create_table(
        "otp_challenges",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("otp_code_hash", sa.String(length=255), nullable=False),
        sa.Column("purpose", sa.String(length=30), nullable=False),
        sa.Column("reference_id", sa.String(length=100), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "attempts_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            server_default=sa.text("3"),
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
        sa.CheckConstraint(
            "purpose IN ('LAB_ACTIVATION', 'PASSWORD_RESET', 'MFA_LOGIN')",
            name=op.f("ck_otp_challenges_ck_otp_challenges_purpose"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_challenges")),
    )
    op.create_index(op.f("ix_otp_challenges_email"), "otp_challenges", ["email"], unique=False)
    op.create_index(
        op.f("ix_otp_challenges_expires_at"),
        "otp_challenges",
        ["expires_at"],
        unique=False,
    )

    op.create_table(
        "refresh_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_type", sa.String(length=30), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_revoked",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint(
            "user_type IN ('PLATFORM_ADMIN', 'LAB_USER')",
            name=op.f("ck_refresh_sessions_ck_refresh_sessions_user_type"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_sessions_token_hash")),
    )
    op.create_index(
        op.f("ix_refresh_sessions_expires_at"),
        "refresh_sessions",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_refresh_sessions_is_revoked"),
        "refresh_sessions",
        ["is_revoked"],
        unique=False,
    )
    op.create_index(
        op.f("ix_refresh_sessions_tenant_id"),
        "refresh_sessions",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_refresh_sessions_token_hash"),
        "refresh_sessions",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        op.f("ix_refresh_sessions_user_id"),
        "refresh_sessions",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "email_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("template_name", sa.String(length=50), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'QUEUED'"),
            nullable=False,
        ),
        sa.Column("provider_message_id", sa.String(length=255), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "retry_count",
            sa.Integer(),
            server_default=sa.text("0"),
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
        sa.CheckConstraint(
            "status IN ('QUEUED', 'SENT', 'FAILED', 'BOUNCED')",
            name=op.f("ck_email_logs_ck_email_logs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_email_logs_laboratory_id_laboratories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_email_logs_tenant_id_tenants"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_logs")),
    )
    op.create_index(
        op.f("ix_email_logs_laboratory_id"),
        "email_logs",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_email_logs_recipient_email"),
        "email_logs",
        ["recipient_email"],
        unique=False,
    )
    op.create_index(op.f("ix_email_logs_status"), "email_logs", ["status"], unique=False)
    op.create_index(
        op.f("ix_email_logs_template_name"),
        "email_logs",
        ["template_name"],
        unique=False,
    )
    op.create_index(op.f("ix_email_logs_tenant_id"), "email_logs", ["tenant_id"], unique=False)

    # --------------------------------------------------------------------------
    # 5. Database Functions & Triggers (Immutability & Append-Only Guarantees)
    # --------------------------------------------------------------------------
    # 5.1 Append-only protection for audit_logs and subscription_events
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_append_only_modification()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only: UPDATE and DELETE operations are strictly forbidden.', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_append_only
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION prevent_append_only_modification();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_subscription_events_append_only
        BEFORE UPDATE OR DELETE ON subscription_events
        FOR EACH ROW EXECUTE FUNCTION prevent_append_only_modification();
        """
    )

    # 5.2 License Key single redemption & immutability trigger
    op.execute(
        """
        CREATE OR REPLACE FUNCTION check_license_redemption_immutability()
        RETURNS TRIGGER AS $$
        BEGIN
            -- Once redeemed, license row is permanently immutable
            IF TG_OP = 'DELETE' AND OLD.status = 'REDEEMED' THEN
                RAISE EXCEPTION 'Redeemed license keys are permanently immutable and cannot be deleted';
            END IF;

            IF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'REDEEMED' THEN
                    RAISE EXCEPTION 'Redeemed license keys are permanently immutable and cannot be updated';
                END IF;

                -- Validating redemption transition
                IF NEW.status = 'REDEEMED' THEN
                    IF NEW.redeemed_at IS NULL THEN
                        RAISE EXCEPTION 'Redeemed licenses must have redeemed_at populated';
                    END IF;
                    IF NEW.redeemed_by_user_id IS NULL THEN
                        RAISE EXCEPTION 'Redeemed licenses must have redeemed_by_user_id populated';
                    END IF;
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_license_redemption_immutability
        BEFORE UPDATE OR DELETE ON license_keys
        FOR EACH ROW EXECUTE FUNCTION check_license_redemption_immutability();
        """
    )

    # --------------------------------------------------------------------------
    # 6. Row-Level Security (RLS) Policies on Tenant-Owned and Platform Tables
    # --------------------------------------------------------------------------
    # 6.1 Tenant Isolation: lab_users
    op.execute("ALTER TABLE lab_users ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY lab_users_tenant_isolation ON lab_users
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )

    # 6.2 Tenant Isolation: lab_contacts
    op.execute("ALTER TABLE lab_contacts ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY lab_contacts_tenant_isolation ON lab_contacts
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )

    # 6.3 Super Admin Boundary: platform_admins and platform_roles
    op.execute("ALTER TABLE platform_admins ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY platform_admins_super_admin_only ON platform_admins
        FOR ALL
        USING (current_setting('app.is_super_admin', true) = 'true');
        """
    )

    op.execute("ALTER TABLE platform_roles ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY platform_roles_super_admin_only ON platform_roles
        FOR ALL
        USING (current_setting('app.is_super_admin', true) = 'true');
        """
    )


def downgrade() -> None:
    """Reverts Module 1 schema, triggers, and security policies in reverse dependency order."""
    # 1. Drop RLS Policies
    op.execute("DROP POLICY IF EXISTS platform_roles_super_admin_only ON platform_roles;")
    op.execute("DROP POLICY IF EXISTS platform_admins_super_admin_only ON platform_admins;")
    op.execute("DROP POLICY IF EXISTS lab_contacts_tenant_isolation ON lab_contacts;")
    op.execute("DROP POLICY IF EXISTS lab_users_tenant_isolation ON lab_users;")

    # 2. Drop Triggers and Functions
    op.execute("DROP TRIGGER IF EXISTS trg_license_redemption_immutability ON license_keys;")
    op.execute("DROP FUNCTION IF EXISTS check_license_redemption_immutability();")
    op.execute("DROP TRIGGER IF EXISTS trg_subscription_events_append_only ON subscription_events;")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_append_only ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS prevent_append_only_modification();")

    # 3. Drop Tables (in reverse topological order)
    op.drop_table("activation_attempts")
    op.drop_table("email_logs")
    op.drop_table("refresh_sessions")
    op.drop_table("otp_challenges")
    op.drop_table("license_keys")
    op.drop_table("subscription_events")
    op.drop_table("subscription_transactions")
    op.drop_table("subscriptions")
    op.drop_table("subscription_duration_options")
    op.drop_table("subscription_plans")
    op.drop_table("lab_users")
    op.drop_table("lab_contacts")
    op.drop_table("tenants")
    op.drop_table("laboratories")
    op.drop_table("laboratory_types")
    op.drop_table("audit_logs")
    op.drop_table("platform_admins")
    op.drop_table("platform_roles")
