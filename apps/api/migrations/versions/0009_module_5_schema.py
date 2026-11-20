"""Module 5 Customer Management & Material Inward Schema Migration.

Revision ID: 0009_module_5_schema
Revises: 0008_module_4_schema_extensions
Create Date: 2026-11-19 18:00:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009_module_5_schema"
down_revision: str | None = "0008_module_4_schema_extensions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --------------------------------------------------------------------------
    # 1. Customer Dynamic Master Tables
    # --------------------------------------------------------------------------
    op.create_table(
        "customer_types",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_types")),
    )
    op.create_index(
        op.f("ix_customer_types_tenant_code"), "customer_types", ["tenant_id", "code"], unique=True
    )

    op.create_table(
        "customer_categories",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column(
            "discount_rate_default",
            sa.Numeric(5, 2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_categories")),
    )
    op.create_index(
        op.f("ix_customer_categories_tenant_code"),
        "customer_categories",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "payment_terms",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("credit_days", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_terms")),
    )
    op.create_index(
        op.f("ix_payment_terms_tenant_code"), "payment_terms", ["tenant_id", "code"], unique=True
    )

    # --------------------------------------------------------------------------
    # 2. Customers Table
    # --------------------------------------------------------------------------
    op.create_table(
        "customers",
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
        sa.Column("customer_code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "customer_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_types.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "customer_type", sa.String(50), server_default=sa.text("'COMPANY'"), nullable=False
        ),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "category", sa.String(50), server_default=sa.text("'REGULAR_CLIENT'"), nullable=False
        ),
        sa.Column(
            "payment_term_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payment_terms.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "credit_limit", sa.Numeric(14, 2), server_default=sa.text("0.00"), nullable=False
        ),
        sa.Column("currency", sa.String(10), server_default=sa.text("'INR'"), nullable=False),
        sa.Column("encrypted_gstin", sa.Text(), nullable=True),
        sa.Column("gstin_bidx", sa.String(64), nullable=True),
        sa.Column("encrypted_pan", sa.Text(), nullable=True),
        sa.Column("pan_bidx", sa.String(64), nullable=True),
        sa.Column("encrypted_email", sa.Text(), nullable=True),
        sa.Column("email_bidx", sa.String(64), nullable=True),
        sa.Column("encrypted_mobile", sa.Text(), nullable=True),
        sa.Column("mobile_bidx", sa.String(64), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state", sa.String(100), nullable=True),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("country", sa.String(100), server_default=sa.text("'India'"), nullable=False),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("status", sa.String(30), server_default=sa.text("'ACTIVE'"), nullable=False),
        sa.Column(
            "merged_into_customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customers")),
    )
    op.create_index(
        op.f("ix_customers_tenant_code"), "customers", ["tenant_id", "customer_code"], unique=True
    )
    op.create_index(op.f("ix_customers_tenant_name"), "customers", ["tenant_id", "name"])
    op.create_index(op.f("ix_customers_tenant_status"), "customers", ["tenant_id", "status"])
    op.create_index(op.f("ix_customers_gstin_bidx"), "customers", ["tenant_id", "gstin_bidx"])
    op.create_index(op.f("ix_customers_pan_bidx"), "customers", ["tenant_id", "pan_bidx"])
    op.create_index(op.f("ix_customers_email_bidx"), "customers", ["tenant_id", "email_bidx"])
    op.create_index(op.f("ix_customers_mobile_bidx"), "customers", ["tenant_id", "mobile_bidx"])

    # --------------------------------------------------------------------------
    # 3. Customer Contacts, Addresses, Documents, Notes, Merge, Activity Logs
    # --------------------------------------------------------------------------
    op.create_table(
        "customer_contacts",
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
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("designation", sa.String(100), nullable=True),
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("encrypted_email", sa.Text(), nullable=True),
        sa.Column("email_bidx", sa.String(64), nullable=True),
        sa.Column("encrypted_mobile", sa.Text(), nullable=True),
        sa.Column("mobile_bidx", sa.String(64), nullable=True),
        sa.Column("telephone", sa.String(50), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "is_billing_contact", sa.Boolean(), server_default=sa.text("false"), nullable=False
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_contacts")),
    )
    op.create_index(op.f("ix_customer_contacts_customer_id"), "customer_contacts", ["customer_id"])

    op.create_table(
        "customer_addresses",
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
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "address_type", sa.String(50), server_default=sa.text("'BILLING'"), nullable=False
        ),
        sa.Column("site_or_branch_name", sa.String(150), nullable=True),
        sa.Column("address_line1", sa.String(255), nullable=False),
        sa.Column("address_line2", sa.String(255), nullable=True),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("state", sa.String(100), nullable=False),
        sa.Column("postal_code", sa.String(20), nullable=False),
        sa.Column("country", sa.String(100), server_default=sa.text("'India'"), nullable=False),
        sa.Column("encrypted_gstin", sa.Text(), nullable=True),
        sa.Column("gstin_bidx", sa.String(64), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_addresses")),
    )
    op.create_index(
        op.f("ix_customer_addresses_customer_id"), "customer_addresses", ["customer_id"]
    )

    op.create_table(
        "customer_documents",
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
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_name", sa.String(255), nullable=False),
        sa.Column(
            "document_type", sa.String(50), server_default=sa.text("'OTHER'"), nullable=False
        ),
        sa.Column("file_key", sa.String(500), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=True),
        sa.Column(
            "uploaded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_documents")),
    )
    op.create_index(
        op.f("ix_customer_documents_customer_id"), "customer_documents", ["customer_id"]
    )

    op.create_table(
        "customer_notes",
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
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("note_text", sa.Text(), nullable=False),
        sa.Column(
            "author_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_notes")),
    )
    op.create_index(op.f("ix_customer_notes_customer_id"), "customer_notes", ["customer_id"])

    op.create_table(
        "customer_merge_history",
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
            "source_customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "survivor_customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "merged_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "snapshot_data",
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_merge_history")),
    )

    op.create_table(
        "customer_activity_logs",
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
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("ip_address", sa.String(45), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_activity_logs")),
    )
    op.create_index(
        op.f("ix_customer_activity_logs_customer_id"), "customer_activity_logs", ["customer_id"]
    )

    # --------------------------------------------------------------------------
    # 4. Material Inward Dynamic Master Tables & Storage Locations
    # --------------------------------------------------------------------------
    op.create_table(
        "material_categories",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_material_categories")),
    )
    op.create_index(
        op.f("ix_material_categories_tenant_code"),
        "material_categories",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "delivery_modes",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column(
            "requires_courier_details",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_modes")),
    )
    op.create_index(
        op.f("ix_delivery_modes_tenant_code"), "delivery_modes", ["tenant_id", "code"], unique=True
    )

    op.create_table(
        "rejection_reasons",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(150), nullable=False),
        sa.Column("severity", sa.String(30), server_default=sa.text("'HIGH'"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rejection_reasons")),
    )
    op.create_index(
        op.f("ix_rejection_reasons_tenant_code"),
        "rejection_reasons",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "inward_statuses",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("badge_color", sa.String(30), server_default=sa.text("'gray'"), nullable=False),
        sa.Column("is_terminal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_statuses")),
    )
    op.create_index(
        op.f("ix_inward_statuses_tenant_code"),
        "inward_statuses",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "sample_operational_statuses",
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
            nullable=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("badge_color", sa.String(30), server_default=sa.text("'blue'"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_operational_statuses")),
    )
    op.create_index(
        op.f("ix_sample_operational_statuses_tenant_code"),
        "sample_operational_statuses",
        ["tenant_id", "code"],
        unique=True,
    )

    op.create_table(
        "storage_locations",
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
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("room", sa.String(100), nullable=True),
        sa.Column("rack", sa.String(100), nullable=True),
        sa.Column("shelf", sa.String(100), nullable=True),
        sa.Column("temperature_condition", sa.String(100), nullable=True),
        sa.Column("capacity_items", sa.Integer(), server_default=sa.text("100"), nullable=False),
        sa.Column("current_occupancy", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_locations")),
    )
    op.create_index(
        op.f("ix_storage_locations_tenant_code"),
        "storage_locations",
        ["tenant_id", "code"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 5. Inward Entries Table (Consignments)
    # --------------------------------------------------------------------------
    op.create_table(
        "inward_entries",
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
        sa.Column("inward_number", sa.String(50), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_contact_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "received_date",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "received_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "delivery_mode",
            sa.String(50),
            server_default=sa.text("'HAND_DELIVERY'"),
            nullable=False,
        ),
        sa.Column("courier_name", sa.String(150), nullable=True),
        sa.Column("tracking_number", sa.String(100), nullable=True),
        sa.Column("carrier_vehicle_no", sa.String(50), nullable=True),
        sa.Column("customer_ref_number", sa.String(100), nullable=True),
        sa.Column("customer_ref_date", sa.Date(), nullable=True),
        sa.Column("sample_condition_on_receipt", sa.String(100), nullable=True),
        sa.Column("temperature_celsius", sa.Numeric(5, 2), nullable=True),
        sa.Column("seal_intact", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("special_instructions", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), server_default=sa.text("'DRAFT'"), nullable=False),
        sa.Column("total_items_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_samples_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "is_downstream_locked", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_entries")),
    )
    op.create_index(
        op.f("ix_inward_entries_tenant_number"),
        "inward_entries",
        ["tenant_id", "inward_number"],
        unique=True,
    )
    op.create_index(
        op.f("ix_inward_entries_tenant_customer"), "inward_entries", ["tenant_id", "customer_id"]
    )
    op.create_index(
        op.f("ix_inward_entries_tenant_status"), "inward_entries", ["tenant_id", "status"]
    )
    op.create_index(
        op.f("ix_inward_entries_received_date"), "inward_entries", ["tenant_id", "received_date"]
    )

    # --------------------------------------------------------------------------
    # 6. Inward Items (Consignment Line Items)
    # --------------------------------------------------------------------------
    op.create_table(
        "inward_items",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_index", sa.Integer(), nullable=False),
        sa.Column(
            "material_category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("material_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sample_name", sa.String(255), nullable=False),
        sa.Column("grade_or_specification", sa.String(150), nullable=True),
        sa.Column("batch_number", sa.String(100), nullable=True),
        sa.Column("lot_number", sa.String(100), nullable=True),
        sa.Column("heat_number", sa.String(100), nullable=True),
        sa.Column("sampling_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sampling_location", sa.String(255), nullable=True),
        sa.Column("sampled_by", sa.String(150), nullable=True),
        sa.Column("quantity", sa.Numeric(10, 3), server_default=sa.text("1.000"), nullable=False),
        sa.Column(
            "unit_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("measurement_units.id", ondelete="SET NULL"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_items")),
    )
    op.create_index(
        op.f("ix_inward_items_entry_index"),
        "inward_items",
        ["inward_entry_id", "item_index"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 7. Samples (Specimens)
    # --------------------------------------------------------------------------
    op.create_table(
        "samples",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "inward_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inward_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sample_number", sa.String(60), nullable=False),
        sa.Column("sample_sub_index", sa.Integer(), nullable=False),
        sa.Column(
            "storage_location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("storage_locations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "operational_status",
            sa.String(50),
            server_default=sa.text("'AVAILABLE_FOR_TESTING'"),
            nullable=False,
        ),
        sa.Column(
            "retention_period_days", sa.Integer(), server_default=sa.text("30"), nullable=False
        ),
        sa.Column("retention_expiry_date", sa.Date(), nullable=True),
        sa.Column(
            "is_acceptance_approved", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "rejection_reason_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rejection_reasons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rejection_remarks", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_samples")),
    )
    op.create_index(
        op.f("ix_samples_tenant_number"), "samples", ["tenant_id", "sample_number"], unique=True
    )
    op.create_index(
        op.f("ix_samples_tenant_operational_status"), "samples", ["tenant_id", "operational_status"]
    )
    op.create_index(
        op.f("ix_samples_retention_expiry"), "samples", ["tenant_id", "retention_expiry_date"]
    )

    # --------------------------------------------------------------------------
    # 8. Sample Identifiers (Opaque QR Tokens & Barcodes)
    # --------------------------------------------------------------------------
    op.create_table(
        "sample_identifiers",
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
        sa.Column("qr_token", sa.String(100), nullable=False),
        sa.Column("barcode_value", sa.String(100), nullable=False),
        sa.Column(
            "label_type", sa.String(50), server_default=sa.text("'THERMAL_50X25'"), nullable=False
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_identifiers")),
    )
    op.create_index(
        op.f("ix_sample_identifiers_sample_id"), "sample_identifiers", ["sample_id"], unique=True
    )
    op.create_index(
        op.f("ix_sample_identifiers_qr_token"), "sample_identifiers", ["qr_token"], unique=True
    )

    # --------------------------------------------------------------------------
    # 9. Inward Requested Tests (Sample Test Bindings)
    # --------------------------------------------------------------------------
    op.create_table(
        "inward_requested_tests",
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
        sa.Column(
            "lab_test_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "test_standard_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_standards.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "test_method_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_methods.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status", sa.String(30), server_default=sa.text("'PENDING_SCHEDULING'"), nullable=False
        ),
        sa.Column(
            "quoted_price", sa.Numeric(12, 2), server_default=sa.text("0.00"), nullable=False
        ),
        sa.Column("priority", sa.String(30), server_default=sa.text("'REGULAR'"), nullable=False),
        sa.Column(
            "assigned_section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_requested_tests")),
    )
    op.create_index(
        op.f("ix_inward_requested_tests_sample_status"),
        "inward_requested_tests",
        ["sample_id", "status"],
    )
    op.create_index(
        op.f("ix_inward_requested_tests_assigned_section"),
        "inward_requested_tests",
        ["assigned_section_id"],
    )

    # --------------------------------------------------------------------------
    # 10. Inward Acceptance Records, Attachments, Labels, History, Amendments
    # --------------------------------------------------------------------------
    op.create_table(
        "inward_acceptance_records",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column(
            "decision_date",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("discrepancy_details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "acceptance_protocol_version",
            sa.String(20),
            server_default=sa.text("'v1.0'"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_acceptance_records")),
    )
    op.create_index(
        op.f("ix_inward_acceptance_records_entry_id"),
        "inward_acceptance_records",
        ["inward_entry_id"],
    )

    op.create_table(
        "sample_attachments",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sample_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("samples.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_key", sa.String(500), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column(
            "attachment_category",
            sa.String(50),
            server_default=sa.text("'SAMPLE_PHOTO_RECEIPT'"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_attachments")),
    )
    op.create_index(
        op.f("ix_sample_attachments_entry_id"), "sample_attachments", ["inward_entry_id"]
    )
    op.create_index(op.f("ix_sample_attachments_sample_id"), "sample_attachments", ["sample_id"])

    op.create_table(
        "sample_labels",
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
        sa.Column(
            "label_format", sa.String(50), server_default=sa.text("'THERMAL_50X25'"), nullable=False
        ),
        sa.Column(
            "printed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("print_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("is_reprint", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reprint_reason", sa.String(255), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sample_labels")),
    )
    op.create_index(op.f("ix_sample_labels_sample_id"), "sample_labels", ["sample_id"])

    op.create_table(
        "inward_status_history",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(50), nullable=False),
        sa.Column("new_status", sa.String(50), nullable=False),
        sa.Column(
            "changed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_status_history")),
    )
    op.create_index(
        op.f("ix_inward_status_history_entry_id"), "inward_status_history", ["inward_entry_id"]
    )

    op.create_table(
        "inward_amendments",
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
            sa.ForeignKey("inward_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("amendment_number", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "changes_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inward_amendments")),
    )
    op.create_index(
        op.f("ix_inward_amendments_entry_num"),
        "inward_amendments",
        ["inward_entry_id", "amendment_number"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 11. Enable Row Level Security (RLS) on all Module 5 tables
    # --------------------------------------------------------------------------
    master_tables = [
        "customer_types",
        "customer_categories",
        "payment_terms",
        "material_categories",
        "delivery_modes",
        "rejection_reasons",
        "inward_statuses",
        "sample_operational_statuses",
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
        "customers",
        "customer_contacts",
        "customer_addresses",
        "customer_documents",
        "customer_notes",
        "customer_merge_history",
        "customer_activity_logs",
        "storage_locations",
        "inward_entries",
        "inward_items",
        "samples",
        "sample_identifiers",
        "inward_requested_tests",
        "inward_acceptance_records",
        "sample_attachments",
        "sample_labels",
        "inward_status_history",
        "inward_amendments",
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
    # 12. Seed Master Baseline Data from JSON files
    # --------------------------------------------------------------------------
    seeds_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"

    bind = op.get_bind()

    # Customer Types
    customer_types_file = seeds_dir / "customer_types.json"
    if customer_types_file.exists():
        with open(customer_types_file, encoding="utf-8") as f:
            c_types = json.load(f)
            for item in c_types:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO customer_types (id, tenant_id, code, display_name, description, is_system, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :description, :is_system, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "description": item.get("description", ""),
                        "is_system": item.get("is_system", False),
                    },
                )

    # Customer Categories
    customer_cat_file = seeds_dir / "customer_categories.json"
    if customer_cat_file.exists():
        with open(customer_cat_file, encoding="utf-8") as f:
            c_cats = json.load(f)
            for item in c_cats:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO customer_categories (id, tenant_id, code, display_name, discount_rate_default, description, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :discount_rate_default, :description, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "discount_rate_default": item.get("discount_rate_default", 0.0),
                        "description": item.get("description", ""),
                    },
                )

    # Payment Terms
    payment_terms_file = seeds_dir / "payment_terms.json"
    if payment_terms_file.exists():
        with open(payment_terms_file, encoding="utf-8") as f:
            p_terms = json.load(f)
            for item in p_terms:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO payment_terms (id, tenant_id, code, display_name, credit_days, description, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :credit_days, :description, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "credit_days": item.get("credit_days", 0),
                        "description": item.get("description", ""),
                    },
                )

    # Material Categories
    mat_cat_file = seeds_dir / "material_categories.json"
    if mat_cat_file.exists():
        with open(mat_cat_file, encoding="utf-8") as f:
            m_cats = json.load(f)
            for item in m_cats:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO material_categories (id, tenant_id, code, display_name, description, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :description, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "description": item.get("description", ""),
                    },
                )

    # Delivery Modes
    del_modes_file = seeds_dir / "delivery_modes.json"
    if del_modes_file.exists():
        with open(del_modes_file, encoding="utf-8") as f:
            d_modes = json.load(f)
            for item in d_modes:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO delivery_modes (id, tenant_id, code, display_name, requires_courier_details, description, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :requires_courier_details, :description, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "requires_courier_details": item.get("requires_courier_details", False),
                        "description": item.get("description", ""),
                    },
                )

    # Rejection Reasons
    rej_reasons_file = seeds_dir / "rejection_reasons.json"
    if rej_reasons_file.exists():
        with open(rej_reasons_file, encoding="utf-8") as f:
            r_reasons = json.load(f)
            for item in r_reasons:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO rejection_reasons (id, tenant_id, code, display_name, severity, description, is_active)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :severity, :description, true)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "severity": item.get("severity", "HIGH"),
                        "description": item.get("description", ""),
                    },
                )

    # Inward Statuses
    inw_statuses_file = seeds_dir / "inward_statuses.json"
    if inw_statuses_file.exists():
        with open(inw_statuses_file, encoding="utf-8") as f:
            i_statuses = json.load(f)
            for item in i_statuses:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO inward_statuses (id, tenant_id, code, display_name, badge_color, is_terminal, sort_order, description)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :badge_color, :is_terminal, :sort_order, :description)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "badge_color": item.get("badge_color", "gray"),
                        "is_terminal": item.get("is_terminal", False),
                        "sort_order": item.get("sort_order", 1),
                        "description": item.get("description", ""),
                    },
                )

    # Sample Operational Statuses
    sample_statuses_file = seeds_dir / "sample_operational_statuses.json"
    if sample_statuses_file.exists():
        with open(sample_statuses_file, encoding="utf-8") as f:
            s_statuses = json.load(f)
            for item in s_statuses:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO sample_operational_statuses (id, tenant_id, code, display_name, badge_color, sort_order, description)
                        VALUES (gen_random_uuid(), NULL, :code, :display_name, :badge_color, :sort_order, :description)
                        ON CONFLICT DO NOTHING;
                        """
                    ),
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "badge_color": item.get("badge_color", "blue"),
                        "sort_order": item.get("sort_order", 1),
                        "description": item.get("description", ""),
                    },
                )


def downgrade() -> None:
    tables = [
        "inward_amendments",
        "inward_status_history",
        "sample_labels",
        "sample_attachments",
        "inward_acceptance_records",
        "inward_requested_tests",
        "sample_identifiers",
        "samples",
        "inward_items",
        "inward_entries",
        "storage_locations",
        "sample_operational_statuses",
        "inward_statuses",
        "rejection_reasons",
        "delivery_modes",
        "material_categories",
        "customer_activity_logs",
        "customer_merge_history",
        "customer_notes",
        "customer_documents",
        "customer_addresses",
        "customer_contacts",
        "customers",
        "payment_terms",
        "customer_categories",
        "customer_types",
    ]
    for tbl in tables:
        op.drop_table(tbl)
