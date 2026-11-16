"""SQLAlchemy 2.x Domain Models for Access Control, System Permissions, and Roles."""

import uuid

from sqlalchemy import Boolean, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Permission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable System Permission Catalogue defining granular operations (Module x Action x Scope).

    Platform-governed master catalogue: tenant_id is always NULL.
    """

    __tablename__ = "permissions"

    module: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Functional LIMS module (e.g. Dashboard, Customers, Material Inward, Datasheets, Reports)",
    )
    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Action verb (view, create, edit, delete, approve, export, download, configure)",
    )
    scope: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Operational scope boundary (own, assigned_section, all)",
    )
    code: Mapped[str] = mapped_column(
        String(150),
        unique=True,
        nullable=False,
        index=True,
        comment="Canonical permission code, e.g. 'Datasheets:approve:assigned_section'",
    )
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        comment="Human-readable descriptive label",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Explanation of permission scope and privileges",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active status flag",
    )

    # Relationships
    role_permissions: Mapped[list["RolePermission"]] = relationship(
        "RolePermission",
        back_populates="permission",
        cascade="all, delete-orphan",
    )
    user_permissions: Mapped[list["UserPermission"]] = relationship(
        "UserPermission",
        back_populates="permission",
        cascade="all, delete-orphan",
    )


class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory roles and system role templates.

    - When tenant_id IS NULL: System-defined default role template (read-only blueprint).
    - When tenant_id IS NOT NULL: Tenant-owned custom or initialized role.
    """

    __tablename__ = "roles"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for system templates)",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Display name of role (e.g. 'Senior Soil Technician')",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Internal machine code (e.g. 'LAB_ADMIN', 'TECH_MGR', 'CUSTOM_ROLE_01')",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Description of organizational responsibilities",
    )
    is_system_template: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True if this is a platform default template",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active status flag. Historical roles cannot be deleted, only deactivated.",
    )
    can_approve_work: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="High-level indicator: whether role has technical sign-off/approval privileges",
    )
    can_access_sensitive: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="High-level indicator: whether role can access financial or sensitive employee records",
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who created this role",
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who last modified this role",
    )

    __table_args__ = (
        # 1. System templates have unique codes across the platform
        Index(
            "uq_roles_system_template_code",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        # 2. Tenant roles have unique names within their laboratory tenant
        Index(
            "uq_roles_tenant_name",
            "tenant_id",
            "name",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
        # 3. Tenant roles have unique codes within their laboratory tenant
        Index(
            "uq_roles_tenant_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )

    # Relationships
    role_permissions: Mapped[list["RolePermission"]] = relationship(
        "RolePermission",
        back_populates="role",
        cascade="all, delete-orphan",
    )
    user_roles: Mapped[list["UserRole"]] = relationship(
        "UserRole",
        back_populates="role",
    )


class RolePermission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Mapping between roles and granted permissions."""

    __tablename__ = "role_permissions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID if tenant-owned role (NULL for system templates)",
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Role reference",
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("permissions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Permission reference",
    )
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who granted this permission to the role",
    )

    __table_args__ = (
        Index(
            "uq_role_permissions_role_permission",
            "role_id",
            "permission_id",
            unique=True,
        ),
    )

    # Relationships
    role: Mapped["Role"] = relationship("Role", back_populates="role_permissions")
    permission: Mapped["Permission"] = relationship("Permission", back_populates="role_permissions")


class UserRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Assignment of a role to a specific laboratory tenant membership."""

    __tablename__ = "user_roles"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant membership receiving role",
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Assigned role",
    )
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who assigned the role",
    )

    __table_args__ = (
        Index(
            "uq_user_roles_membership_role",
            "membership_id",
            "role_id",
            unique=True,
        ),
    )

    # Relationships
    role: Mapped["Role"] = relationship("Role", back_populates="user_roles")


class UserPermission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user permission override grants or explicit denials."""

    __tablename__ = "user_permissions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant membership receiving override",
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("permissions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Permission reference",
    )
    is_granted: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="True = extra grant beyond role; False = explicit denial/exception",
    )
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who configured the override",
    )

    __table_args__ = (
        Index(
            "uq_user_permissions_membership_permission",
            "membership_id",
            "permission_id",
            unique=True,
        ),
    )

    # Relationships
    permission: Mapped["Permission"] = relationship("Permission", back_populates="user_permissions")
