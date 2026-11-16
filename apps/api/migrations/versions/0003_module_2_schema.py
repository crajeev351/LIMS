"""Module 2 Access Control and User Management Schema Migration.

Revision ID: 0003_module_2_schema
Revises: 0002_module_1_schema
Create Date: 2026-11-16 10:30:00.000000
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003_module_2_schema"
down_revision: str | None = "0002_module_1_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Creates Module 2 tables, indexes, triggers, RLS policies, seeds permissions & default roles."""
    # --------------------------------------------------------------------------
    # 1. Global User Identity Table
    # --------------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("normalized_email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_global_admin",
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("normalized_email", name=op.f("uq_users_normalized_email")),
    )
    op.create_index(op.f("ix_users_normalized_email"), "users", ["normalized_email"], unique=True)

    # --------------------------------------------------------------------------
    # 2. User Tenant Memberships Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_tenant_memberships",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'INVITED'"),
            nullable=False,
        ),
        sa.Column(
            "is_initial_admin",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "permission_version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            "status IN ('INVITED', 'PENDING_VERIFICATION', 'PENDING_APPROVAL', 'ACTIVE', 'SUSPENDED', 'DEACTIVATED', 'INVITATION_EXPIRED')",
            name="ck_user_tenant_memberships_status",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_tenant_memberships_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_user_tenant_memberships_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_user_tenant_memberships_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_tenant_memberships_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_tenant_memberships_updated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_tenant_memberships")),
    )
    op.create_index(
        op.f("ix_user_tenant_memberships_user_id"),
        "user_tenant_memberships",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_tenant_memberships_tenant_id"),
        "user_tenant_memberships",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_tenant_memberships_laboratory_id"),
        "user_tenant_memberships",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_tenant_memberships_status"),
        "user_tenant_memberships",
        ["status"],
        unique=False,
    )
    op.create_index(
        "uq_memberships_tenant_user",
        "user_tenant_memberships",
        ["tenant_id", "user_id"],
        unique=True,
    )
    op.create_index(
        "uq_memberships_initial_admin_per_lab",
        "user_tenant_memberships",
        ["laboratory_id"],
        unique=True,
        postgresql_where=sa.text("is_initial_admin = true"),
    )
    op.create_index(
        "uq_memberships_initial_admin_per_user",
        "user_tenant_memberships",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_initial_admin = true"),
    )

    # --------------------------------------------------------------------------
    # 3. Employee Profiles Table
    # --------------------------------------------------------------------------
    op.create_table(
        "employee_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", sa.String(length=50), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("official_email", sa.String(length=255), nullable=False),
        sa.Column("mobile_number", sa.String(length=20), nullable=False),
        sa.Column("designation", sa.String(length=100), nullable=True),
        sa.Column("department", sa.String(length=100), nullable=True),
        sa.Column("joining_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "employment_status",
            sa.String(length=30),
            server_default=sa.text("'FULL_TIME'"),
            nullable=False,
        ),
        sa.Column("reporting_manager_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("profile_photo_url", sa.String(length=500), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "security_status",
            sa.String(length=30),
            server_default=sa.text("'HEALTHY'"),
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
            name=op.f("fk_employee_profiles_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_employee_profiles_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reporting_manager_id"],
            ["employee_profiles.id"],
            name=op.f("fk_employee_profiles_reporting_manager_id_employee_profiles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee_profiles")),
        sa.UniqueConstraint("membership_id", name=op.f("uq_employee_profiles_membership_id")),
    )
    op.create_index(
        op.f("ix_employee_profiles_tenant_id"), "employee_profiles", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_employee_profiles_reporting_manager_id"),
        "employee_profiles",
        ["reporting_manager_id"],
        unique=False,
    )
    op.create_index(
        "uq_employee_profiles_tenant_employee_id",
        "employee_profiles",
        ["tenant_id", "employee_id"],
        unique=True,
    )
    op.create_index(
        "uq_employee_profiles_tenant_official_email",
        "employee_profiles",
        ["tenant_id", "official_email"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 4. Roles Table (Templates tenant_id IS NULL + Tenant Roles)
    # --------------------------------------------------------------------------
    op.create_table(
        "roles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column(
            "is_system_template",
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
            "can_approve_work",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "can_access_sensitive",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_roles_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_roles_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_roles_updated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
    )
    op.create_index(op.f("ix_roles_tenant_id"), "roles", ["tenant_id"], unique=False)
    op.create_index(
        "uq_roles_system_template_code",
        "roles",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_roles_tenant_name",
        "roles",
        ["tenant_id", "name"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )
    op.create_index(
        "uq_roles_tenant_code",
        "roles",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # --------------------------------------------------------------------------
    # 5. Permissions System Catalogue Table
    # --------------------------------------------------------------------------
    op.create_table(
        "permissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("module", sa.String(length=50), nullable=False),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("scope", sa.String(length=50), nullable=False),
        sa.Column("code", sa.String(length=150), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_index(op.f("ix_permissions_module"), "permissions", ["module"], unique=False)
    op.create_index(op.f("ix_permissions_action"), "permissions", ["action"], unique=False)
    op.create_index(op.f("ix_permissions_scope"), "permissions", ["scope"], unique=False)
    op.create_index(op.f("ix_permissions_code"), "permissions", ["code"], unique=True)

    # --------------------------------------------------------------------------
    # 6. Role Permissions Mapping Table
    # --------------------------------------------------------------------------
    op.create_table(
        "role_permissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("granted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_role_permissions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_permissions_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name=op.f("fk_role_permissions_granted_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_permissions")),
    )
    op.create_index(
        op.f("ix_role_permissions_tenant_id"), "role_permissions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_role_permissions_role_id"), "role_permissions", ["role_id"], unique=False
    )
    op.create_index(
        op.f("ix_role_permissions_permission_id"),
        "role_permissions",
        ["permission_id"],
        unique=False,
    )
    op.create_index(
        "uq_role_permissions_role_permission",
        "role_permissions",
        ["role_id", "permission_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 7. User Roles Assignment Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_roles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_user_roles_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_roles_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_user_roles_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_roles_assigned_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_roles")),
    )
    op.create_index(op.f("ix_user_roles_tenant_id"), "user_roles", ["tenant_id"], unique=False)
    op.create_index(
        op.f("ix_user_roles_membership_id"), "user_roles", ["membership_id"], unique=False
    )
    op.create_index(op.f("ix_user_roles_role_id"), "user_roles", ["role_id"], unique=False)
    op.create_index(
        "uq_user_roles_membership_role",
        "user_roles",
        ["membership_id", "role_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 8. User Permissions Override Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_permissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_granted",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("assigned_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_user_permissions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_permissions_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_user_permissions_permission_id_permissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_permissions_assigned_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_permissions")),
    )
    op.create_index(
        op.f("ix_user_permissions_tenant_id"), "user_permissions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_permissions_membership_id"),
        "user_permissions",
        ["membership_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_permissions_permission_id"),
        "user_permissions",
        ["permission_id"],
        unique=False,
    )
    op.create_index(
        "uq_user_permissions_membership_permission",
        "user_permissions",
        ["membership_id", "permission_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 9. Laboratory Sections Table
    # --------------------------------------------------------------------------
    op.create_table(
        "laboratory_sections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("section_manager_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_laboratory_sections_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_laboratory_sections_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["section_manager_id"],
            ["employee_profiles.id"],
            name=op.f("fk_laboratory_sections_section_manager_id_employee_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_laboratory_sections_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_laboratory_sections_updated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laboratory_sections")),
    )
    op.create_index(
        op.f("ix_laboratory_sections_tenant_id"), "laboratory_sections", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_laboratory_sections_laboratory_id"),
        "laboratory_sections",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_laboratory_sections_section_manager_id"),
        "laboratory_sections",
        ["section_manager_id"],
        unique=False,
    )
    op.create_index(
        "uq_laboratory_sections_tenant_code",
        "laboratory_sections",
        ["tenant_id", "code"],
        unique=True,
    )
    op.create_index(
        "uq_laboratory_sections_tenant_name",
        "laboratory_sections",
        ["tenant_id", "name"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 10. User Section Assignments Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_section_assignments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_user_section_assignments_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_section_assignments_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["laboratory_sections.id"],
            name=op.f("fk_user_section_assignments_section_id_laboratory_sections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_section_assignments_assigned_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_section_assignments")),
    )
    op.create_index(
        op.f("ix_user_section_assignments_tenant_id"),
        "user_section_assignments",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_section_assignments_membership_id"),
        "user_section_assignments",
        ["membership_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_section_assignments_section_id"),
        "user_section_assignments",
        ["section_id"],
        unique=False,
    )
    op.create_index(
        "uq_user_section_assignments_membership_section",
        "user_section_assignments",
        ["membership_id", "section_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 11. User Invitations Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_invitations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("normalized_email", sa.String(length=255), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_user_invitations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_user_invitations_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_invitations_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_user_invitations_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"],
            ["users.id"],
            name=op.f("fk_user_invitations_invited_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_invitations_token_hash")),
    )
    op.create_index(
        op.f("ix_user_invitations_tenant_id"), "user_invitations", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_invitations_laboratory_id"),
        "user_invitations",
        ["laboratory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_invitations_membership_id"),
        "user_invitations",
        ["membership_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_invitations_normalized_email"),
        "user_invitations",
        ["normalized_email"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_invitations_status"), "user_invitations", ["status"], unique=False
    )
    op.create_index(
        op.f("ix_user_invitations_expires_at"), "user_invitations", ["expires_at"], unique=False
    )
    op.create_index(
        op.f("ix_user_invitations_token_hash"), "user_invitations", ["token_hash"], unique=True
    )
    op.create_index(
        "uq_user_invitations_pending_tenant_email",
        "user_invitations",
        ["tenant_id", "normalized_email"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )

    # --------------------------------------------------------------------------
    # 12. User Sessions Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("device_info", sa.String(length=255), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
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
            name=op.f("fk_user_sessions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_sessions_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_sessions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("refresh_token_hash", name=op.f("uq_user_sessions_refresh_token_hash")),
    )
    op.create_index(
        op.f("ix_user_sessions_tenant_id"), "user_sessions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_sessions_membership_id"), "user_sessions", ["membership_id"], unique=False
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_index(
        op.f("ix_user_sessions_is_active"), "user_sessions", ["is_active"], unique=False
    )
    op.create_index(
        op.f("ix_user_sessions_expires_at"), "user_sessions", ["expires_at"], unique=False
    )
    op.create_index(
        op.f("ix_user_sessions_refresh_token_hash"),
        "user_sessions",
        ["refresh_token_hash"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 13. User Security Settings Table
    # --------------------------------------------------------------------------
    op.create_table(
        "user_security_settings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_mfa_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("mfa_secret", sa.String(length=128), nullable=True),
        sa.Column(
            "failed_login_attempts",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_user_security_settings_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_security_settings_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_security_settings")),
        sa.UniqueConstraint("membership_id", name=op.f("uq_user_security_settings_membership_id")),
    )
    op.create_index(
        op.f("ix_user_security_settings_tenant_id"),
        "user_security_settings",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_security_settings_membership_id"),
        "user_security_settings",
        ["membership_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 14. Permission Versions Table
    # --------------------------------------------------------------------------
    op.create_table(
        "permission_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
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
            name=op.f("fk_permission_versions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_permission_versions_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permission_versions")),
        sa.UniqueConstraint("membership_id", name=op.f("uq_permission_versions_membership_id")),
    )
    op.create_index(
        op.f("ix_permission_versions_tenant_id"), "permission_versions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_permission_versions_membership_id"),
        "permission_versions",
        ["membership_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 15. Laboratory Security Policy Table
    # --------------------------------------------------------------------------
    op.create_table(
        "lab_security_policies",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("laboratory_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "mfa_enforced",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "mfa_enforced_roles",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "approval_required_for_new_users",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "invitation_ttl_hours",
            sa.Integer(),
            server_default=sa.text("72"),
            nullable=False,
        ),
        sa.Column(
            "max_active_sessions_per_user",
            sa.Integer(),
            server_default=sa.text("5"),
            nullable=False,
        ),
        sa.Column(
            "session_idle_timeout_minutes",
            sa.Integer(),
            server_default=sa.text("60"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_lab_security_policies_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["laboratory_id"],
            ["laboratories.id"],
            name=op.f("fk_lab_security_policies_laboratory_id_laboratories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_lab_security_policies_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_lab_security_policies_updated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lab_security_policies")),
        sa.UniqueConstraint("tenant_id", name=op.f("uq_lab_security_policies_tenant_id")),
        sa.UniqueConstraint("laboratory_id", name=op.f("uq_lab_security_policies_laboratory_id")),
    )
    op.create_index(
        op.f("ix_lab_security_policies_tenant_id"),
        "lab_security_policies",
        ["tenant_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_lab_security_policies_laboratory_id"),
        "lab_security_policies",
        ["laboratory_id"],
        unique=True,
    )

    # --------------------------------------------------------------------------
    # 16. User Activity Logs Table (Append-Only)
    # --------------------------------------------------------------------------
    op.create_table(
        "user_activity_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_employee_id", sa.String(length=50), nullable=True),
        sa.Column("actor_name", sa.String(length=100), nullable=False),
        sa.Column("module", sa.String(length=50), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=100), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_user_activity_logs_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_user_activity_logs_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_activity_logs_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_activity_logs")),
    )
    op.create_index(
        op.f("ix_user_activity_logs_tenant_id"), "user_activity_logs", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_activity_logs_membership_id"),
        "user_activity_logs",
        ["membership_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_activity_logs_user_id"), "user_activity_logs", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_activity_logs_module"), "user_activity_logs", ["module"], unique=False
    )
    op.create_index(
        op.f("ix_user_activity_logs_action"), "user_activity_logs", ["action"], unique=False
    )
    op.create_index(
        op.f("ix_user_activity_logs_entity_type"),
        "user_activity_logs",
        ["entity_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_activity_logs_entity_id"), "user_activity_logs", ["entity_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_activity_logs_created_at"), "user_activity_logs", ["created_at"], unique=False
    )

    # --------------------------------------------------------------------------
    # 17. Access Audit Logs Table (Append-Only)
    # --------------------------------------------------------------------------
    op.create_table(
        "access_audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_name", sa.String(length=100), nullable=False),
        sa.Column("target_membership_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_user_name", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_access_audit_logs_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_access_audit_logs_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_membership_id"],
            ["user_tenant_memberships.id"],
            name=op.f("fk_access_audit_logs_target_membership_id_user_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_audit_logs")),
    )
    op.create_index(
        op.f("ix_access_audit_logs_tenant_id"), "access_audit_logs", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_access_audit_logs_actor_user_id"),
        "access_audit_logs",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_access_audit_logs_target_membership_id"),
        "access_audit_logs",
        ["target_membership_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_access_audit_logs_event_type"), "access_audit_logs", ["event_type"], unique=False
    )
    op.create_index(
        op.f("ix_access_audit_logs_created_at"), "access_audit_logs", ["created_at"], unique=False
    )

    # --------------------------------------------------------------------------
    # 18. Append-Only Triggers for Logs
    # --------------------------------------------------------------------------
    op.execute(
        """
        CREATE TRIGGER trg_user_activity_logs_append_only
        BEFORE UPDATE OR DELETE ON user_activity_logs
        FOR EACH ROW EXECUTE FUNCTION prevent_append_only_modification();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_access_audit_logs_append_only
        BEFORE UPDATE OR DELETE ON access_audit_logs
        FOR EACH ROW EXECUTE FUNCTION prevent_append_only_modification();
        """
    )

    # --------------------------------------------------------------------------
    # 19. Row-Level Security (RLS) Configuration
    # --------------------------------------------------------------------------
    tenant_isolated_tables = [
        "user_tenant_memberships",
        "employee_profiles",
        "user_roles",
        "user_permissions",
        "laboratory_sections",
        "user_section_assignments",
        "user_invitations",
        "user_sessions",
        "user_security_settings",
        "permission_versions",
        "lab_security_policies",
        "user_activity_logs",
        "access_audit_logs",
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
            );
            """
        )

    # Roles and Role Permissions have NULL tenant_id for global system templates
    for tbl in ["roles", "role_permissions"]:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {tbl}_template_and_tenant_isolation ON {tbl}
            FOR ALL
            USING (
                tenant_id IS NULL
                OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )

    # --------------------------------------------------------------------------
    # 20. Seed Platform Permissions Catalogue (Module x Action x Scope)
    # --------------------------------------------------------------------------
    modules_actions = [
        ("Dashboard", ["view", "export"]),
        ("Customers", ["view", "create", "edit", "delete", "export"]),
        ("Material Inward", ["view", "create", "edit", "delete", "approve", "export"]),
        ("Test Scheduling", ["view", "create", "edit", "delete", "approve"]),
        ("Job Cards", ["view", "create", "edit", "delete", "approve", "download", "export"]),
        ("Datasheets", ["view", "create", "edit", "delete", "approve", "download"]),
        ("Reports", ["view", "create", "edit", "delete", "approve", "download", "export"]),
        ("Quality Control", ["view", "create", "edit", "approve", "configure", "export"]),
        ("Billing", ["view", "create", "edit", "delete", "approve", "export"]),
        ("Laboratory Configuration", ["view", "edit", "configure"]),
        ("User Management", ["view", "create", "edit", "delete", "approve", "configure"]),
    ]
    scopes = ["own", "assigned_section", "all"]

    # Bulk insert system permissions
    permissions_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID),
        sa.column("module", sa.String),
        sa.column("action", sa.String),
        sa.column("scope", sa.String),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("is_active", sa.Boolean),
    )

    permission_rows = []
    # Store permission lookup for role mapping
    for mod, actions in modules_actions:
        for act in actions:
            for sc in scopes:
                code = f"{mod}:{act}:{sc}"
                name = f"{mod} - {act.capitalize()} ({sc.replace('_', ' ').capitalize()})"
                desc = f"Allows user to {act} {mod} records with {sc.replace('_', ' ')} operational boundary."
                permission_rows.append(
                    {
                        "id": uuid.uuid4(),
                        "module": mod,
                        "action": act,
                        "scope": sc,
                        "code": code,
                        "name": name,
                        "description": desc,
                        "is_active": True,
                    }
                )

    if permission_rows:
        op.bulk_insert(permissions_table, permission_rows)

    # --------------------------------------------------------------------------
    # 21. Seed 9 Default System Role Templates (tenant_id IS NULL)
    # --------------------------------------------------------------------------
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID),
        sa.column("tenant_id", postgresql.UUID),
        sa.column("name", sa.String),
        sa.column("code", sa.String),
        sa.column("description", sa.String),
        sa.column("is_system_template", sa.Boolean),
        sa.column("is_active", sa.Boolean),
        sa.column("can_approve_work", sa.Boolean),
        sa.column("can_access_sensitive", sa.Boolean),
    )

    role_templates = [
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Laboratory Director / Owner",
            "code": "LAB_DIRECTOR",
            "description": "Executive authority with full laboratory operational and financial oversight.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": True,
            "can_access_sensitive": True,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Quality Manager",
            "code": "QUALITY_MGR",
            "description": "Oversees NABL/ISO-17025 compliance, audits, test method validation and quality control.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": True,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Technical Manager",
            "code": "TECHNICAL_MGR",
            "description": "Technical authority approving test methodologies, scheduling, job cards, and equipment calibration.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": True,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Section Head",
            "code": "SECTION_HEAD",
            "description": "Supervises assigned testing sections, manages workloads, and reviews section datasheets.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": True,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Senior Testing Technician",
            "code": "SENIOR_TECH",
            "description": "Performs complex testing analyses and enters technical datasheets.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": False,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Junior Testing Technician",
            "code": "JUNIOR_TECH",
            "description": "Conducts standard laboratory testing procedures under supervision.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": False,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Sample Receiving Officer",
            "code": "SAMPLE_RECEIVER",
            "description": "Receives material specimens, logs custody, and performs sample inwarding.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": False,
            "can_access_sensitive": False,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Billing Executive",
            "code": "BILLING_EXEC",
            "description": "Manages commercial invoicing, customer payment reconciliation, and ledger entries.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": False,
            "can_access_sensitive": True,
        },
        {
            "id": uuid.uuid4(),
            "tenant_id": None,
            "name": "Laboratory Administrator",
            "code": "LAB_ADMIN",
            "description": "Full administrative governance over users, roles, sections, and laboratory settings.",
            "is_system_template": True,
            "is_active": True,
            "can_approve_work": True,
            "can_access_sensitive": True,
        },
    ]

    op.bulk_insert(roles_table, role_templates)

    # --------------------------------------------------------------------------
    # 22. Seed Role-Permission Associations for Default Templates
    # --------------------------------------------------------------------------
    # Map all permissions for LAB_DIRECTOR and LAB_ADMIN
    # Map section-level permissions for SECTION_HEAD, SENIOR_TECH, JUNIOR_TECH
    # Map sample receiving for SAMPLE_RECEIVER
    # Map billing for BILLING_EXEC
    # Map quality control for QUALITY_MGR
    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        CROSS JOIN permissions p
        WHERE r.tenant_id IS NULL AND r.code IN ('LAB_DIRECTOR', 'LAB_ADMIN');
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module IN ('Quality Control', 'Datasheets', 'Reports', 'Laboratory Configuration') AND p.scope = 'all')
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code = 'QUALITY_MGR';
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module IN ('Test Scheduling', 'Job Cards', 'Datasheets', 'Reports') AND p.scope = 'all')
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code = 'TECHNICAL_MGR';
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module IN ('Job Cards', 'Datasheets', 'Reports') AND p.scope IN ('assigned_section', 'own'))
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code = 'SECTION_HEAD';
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module IN ('Job Cards', 'Datasheets') AND p.action IN ('view', 'create', 'edit', 'download') AND p.scope IN ('assigned_section', 'own'))
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code IN ('SENIOR_TECH', 'JUNIOR_TECH');
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module IN ('Material Inward', 'Customers') AND p.scope = 'all')
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code = 'SAMPLE_RECEIVER';
        """
    )

    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON (
            (p.module = 'Billing' AND p.scope = 'all')
            OR (p.module = 'Dashboard' AND p.action = 'view')
        )
        WHERE r.tenant_id IS NULL AND r.code = 'BILLING_EXEC';
        """
    )

    # --------------------------------------------------------------------------
    # 23. Backward-Compatible Data Migration from Module 1's lab_users
    # --------------------------------------------------------------------------
    # If any lab_users exist (e.g. from existing test runs or seed scripts):
    # 1. Insert into users
    op.execute(
        """
        INSERT INTO users (id, email, normalized_email, password_hash, is_active, is_global_admin, created_at, updated_at)
        SELECT
            lu.id,
            lu.email,
            lu.normalized_email,
            lu.password_hash,
            lu.is_active,
            false,
            lu.created_at,
            lu.updated_at
        FROM lab_users lu
        ON CONFLICT (normalized_email) DO NOTHING;
        """
    )

    # 2. Insert into user_tenant_memberships
    op.execute(
        """
        INSERT INTO user_tenant_memberships (
            id, user_id, tenant_id, laboratory_id, status, is_initial_admin, permission_version, created_at, updated_at
        )
        SELECT
            lu.id,
            u.id,
            lu.tenant_id,
            lu.laboratory_id,
            CASE WHEN lu.is_active THEN 'ACTIVE' ELSE 'DEACTIVATED' END,
            lu.is_initial_admin,
            1,
            lu.created_at,
            lu.updated_at
        FROM lab_users lu
        JOIN users u ON u.normalized_email = lu.normalized_email
        ON CONFLICT (tenant_id, user_id) DO NOTHING;
        """
    )

    # 3. Insert into employee_profiles
    op.execute(
        """
        INSERT INTO employee_profiles (
            id, tenant_id, membership_id, employee_id, full_name, official_email, mobile_number, designation, department, employment_status, security_status, created_at, updated_at
        )
        SELECT
            gen_random_uuid(),
            m.tenant_id,
            m.id,
            'EMP-001',
            lu.full_name,
            lu.email,
            lu.mobile_number,
            COALESCE(lu.designation, 'Laboratory Administrator'),
            'Administration',
            'FULL_TIME',
            'HEALTHY',
            lu.created_at,
            lu.updated_at
        FROM user_tenant_memberships m
        JOIN lab_users lu ON lu.id = m.id
        ON CONFLICT (membership_id) DO NOTHING;
        """
    )

    # 4. Insert into user_security_settings
    op.execute(
        """
        INSERT INTO user_security_settings (
            id, tenant_id, membership_id, is_mfa_enabled, mfa_secret, failed_login_attempts, created_at, updated_at
        )
        SELECT
            gen_random_uuid(),
            m.tenant_id,
            m.id,
            lu.is_mfa_enabled,
            lu.mfa_secret,
            0,
            lu.created_at,
            lu.updated_at
        FROM user_tenant_memberships m
        JOIN lab_users lu ON lu.id = m.id
        ON CONFLICT (membership_id) DO NOTHING;
        """
    )

    # 5. Insert into permission_versions
    op.execute(
        """
        INSERT INTO permission_versions (
            id, tenant_id, membership_id, version, updated_at
        )
        SELECT
            gen_random_uuid(),
            m.tenant_id,
            m.id,
            1,
            m.created_at
        FROM user_tenant_memberships m
        ON CONFLICT (membership_id) DO NOTHING;
        """
    )

    # 6. Assign LAB_ADMIN role in user_roles for initial admins
    op.execute(
        """
        INSERT INTO user_roles (id, tenant_id, membership_id, role_id)
        SELECT
            gen_random_uuid(),
            m.tenant_id,
            m.id,
            r.id
        FROM user_tenant_memberships m
        CROSS JOIN roles r
        WHERE r.code = 'LAB_ADMIN' AND r.tenant_id IS NULL
        ON CONFLICT (membership_id, role_id) DO NOTHING;
        """
    )

    # 7. Seed lab_security_policies for each existing laboratory/tenant
    op.execute(
        """
        INSERT INTO lab_security_policies (
            id, tenant_id, laboratory_id, mfa_enforced, mfa_enforced_roles,
            approval_required_for_new_users, invitation_ttl_hours,
            max_active_sessions_per_user, session_idle_timeout_minutes
        )
        SELECT
            gen_random_uuid(),
            t.id,
            t.laboratory_id,
            false,
            '[]'::jsonb,
            false,
            72,
            5,
            60
        FROM tenants t
        WHERE t.laboratory_id IS NOT NULL
        ON CONFLICT (tenant_id) DO NOTHING;
        """
    )

    # 8. Seed 5 Default Sections for each existing laboratory
    default_sections = [
        (
            "Building Materials",
            "BUILDING_MATERIALS",
            "Construction and structural testing (cube, brick, cement, aggregates).",
        ),
        (
            "Soil Testing",
            "SOIL_TESTING",
            "Geotechnical analysis, compaction, core cutter, and triaxial shear testing.",
        ),
        (
            "Water Chemical",
            "WATER_CHEMICAL",
            "Potable and effluent water analytical chemical parameters.",
        ),
        (
            "Metal Chemical",
            "METAL_CHEMICAL",
            "Spectrometry, metallurgy, and elemental chemical composition.",
        ),
        ("NDT", "NDT", "Non-Destructive Testing (Ultrasonic, rebound hammer, dye penetrant)."),
    ]

    for name, code, desc in default_sections:
        op.execute(
            sa.text(
                """
                INSERT INTO laboratory_sections (
                    id, tenant_id, laboratory_id, name, code, description, is_active
                )
                SELECT
                    gen_random_uuid(),
                    t.id,
                    t.laboratory_id,
                    :name,
                    :code,
                    :desc,
                    true
                FROM tenants t
                WHERE t.laboratory_id IS NOT NULL
                ON CONFLICT (tenant_id, code) DO NOTHING;
                """
            ).bindparams(name=name, code=code, desc=desc)
        )


def downgrade() -> None:
    """Reverts Module 2 schema, triggers, and security policies in reverse dependency order."""
    # 1. Drop RLS Policies
    tenant_isolated_tables = [
        "user_tenant_memberships",
        "employee_profiles",
        "user_roles",
        "user_permissions",
        "laboratory_sections",
        "user_section_assignments",
        "user_invitations",
        "user_sessions",
        "user_security_settings",
        "permission_versions",
        "lab_security_policies",
        "user_activity_logs",
        "access_audit_logs",
    ]
    for tbl in tenant_isolated_tables:
        op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl};")

    for tbl in ["roles", "role_permissions"]:
        op.execute(f"DROP POLICY IF EXISTS {tbl}_template_and_tenant_isolation ON {tbl};")

    # 2. Drop Append-Only Triggers
    op.execute("DROP TRIGGER IF EXISTS trg_access_audit_logs_append_only ON access_audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS trg_user_activity_logs_append_only ON user_activity_logs;")

    # 3. Drop Tables in reverse topological order
    op.drop_table("access_audit_logs")
    op.drop_table("user_activity_logs")
    op.drop_table("lab_security_policies")
    op.drop_table("permission_versions")
    op.drop_table("user_security_settings")
    op.drop_table("user_sessions")
    op.drop_table("user_invitations")
    op.drop_table("user_section_assignments")
    op.drop_table("laboratory_sections")
    op.drop_table("user_permissions")
    op.drop_table("user_roles")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
    op.drop_table("employee_profiles")
    op.drop_table("user_tenant_memberships")
    op.drop_table("users")
