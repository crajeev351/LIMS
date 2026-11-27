"""Customer Portal Onboarding, Password Setup & Isolated Authentication Schema.

Revision ID: 0013_customer_portal_schema
Revises: 0012_module_7_schema
Create Date: 2026-11-27 12:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0013_customer_portal_schema"
down_revision: str | None = "0012_module_7_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customer_portal_accounts",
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
            "laboratory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratories.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("normalized_email", sa.String(255), nullable=False),
        sa.Column("contact_name", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column(
            "status",
            sa.String(30),
            server_default=sa.text("'INVITED'"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "invited_by_user_id",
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
        sa.CheckConstraint(
            "status IN ('INVITED', 'ACTIVE', 'SUSPENDED', 'REVOKED')",
            name="ck_customer_portal_accounts_status",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_portal_accounts")),
    )
    op.create_index(
        op.f("ix_customer_portal_accounts_tenant_id"),
        "customer_portal_accounts",
        ["tenant_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_accounts_laboratory_id"),
        "customer_portal_accounts",
        ["laboratory_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_accounts_customer_id"),
        "customer_portal_accounts",
        ["customer_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_accounts_normalized_email"),
        "customer_portal_accounts",
        ["normalized_email"],
    )
    op.create_index(
        op.f("ix_customer_portal_accounts_status"),
        "customer_portal_accounts",
        ["status"],
    )
    op.create_index(
        "uq_customer_portal_tenant_email",
        "customer_portal_accounts",
        ["tenant_id", "normalized_email"],
        unique=True,
    )
    op.create_index(
        "ix_customer_portal_tenant_customer",
        "customer_portal_accounts",
        ["tenant_id", "customer_id"],
    )

    op.create_table(
        "customer_portal_invitations",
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
            "laboratory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("laboratories.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "portal_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_portal_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("normalized_email", sa.String(255), nullable=False),
        sa.Column(
            "invitation_type",
            sa.String(30),
            server_default=sa.text("'ONBOARDING'"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "status",
            sa.String(30),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "invited_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("personal_message", sa.Text(), nullable=True),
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
            "status IN ('PENDING', 'ACCEPTED', 'REVOKED', 'EXPIRED')",
            name="ck_customer_portal_invitations_status",
        ),
        sa.CheckConstraint(
            "invitation_type IN ('ONBOARDING', 'PASSWORD_RESET')",
            name="ck_customer_portal_invitations_type",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_portal_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_customer_portal_invitations_token_hash")),
    )
    op.create_index(
        op.f("ix_customer_portal_invitations_tenant_id"),
        "customer_portal_invitations",
        ["tenant_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_invitations_customer_id"),
        "customer_portal_invitations",
        ["customer_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_invitations_portal_account_id"),
        "customer_portal_invitations",
        ["portal_account_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_invitations_normalized_email"),
        "customer_portal_invitations",
        ["normalized_email"],
    )
    op.create_index(
        op.f("ix_customer_portal_invitations_status"),
        "customer_portal_invitations",
        ["status"],
    )

    op.create_table(
        "customer_portal_sessions",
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
            "portal_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_portal_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("refresh_token_hash", sa.String(64), nullable=False),
        sa.Column(
            "is_revoked",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_portal_sessions")),
        sa.UniqueConstraint(
            "refresh_token_hash", name=op.f("uq_customer_portal_sessions_refresh_token_hash")
        ),
    )
    op.create_index(
        op.f("ix_customer_portal_sessions_tenant_id"),
        "customer_portal_sessions",
        ["tenant_id"],
    )
    op.create_index(
        op.f("ix_customer_portal_sessions_portal_account_id"),
        "customer_portal_sessions",
        ["portal_account_id"],
    )

    for tbl in [
        "customer_portal_accounts",
        "customer_portal_invitations",
        "customer_portal_sessions",
    ]:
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


def downgrade() -> None:
    for tbl in [
        "customer_portal_sessions",
        "customer_portal_invitations",
        "customer_portal_accounts",
    ]:
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
