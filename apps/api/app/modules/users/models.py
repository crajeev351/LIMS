"""SQLAlchemy 2.x Domain Models for Global Users, Tenant Memberships, Profiles, and Employee Governance."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.access_control.models import Role

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.common.enums import (
    EmploymentStatus,
    InvitationStatus,
    MembershipStatus,
    SecurityStatus,
)


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Global User Identity (Human Actor).

    Security Invariant: Identity exists independently of tenant memberships.
    The same human identity can hold memberships in multiple laboratories.
    """

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Primary login email address",
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
        comment="Canonical lower-cased and trimmed email for strict single identity",
    )
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Argon2id password hash",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Global account operational status",
    )
    is_global_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True if user has global platform oversight privileges",
    )

    # Relationships
    memberships: Mapped[list["UserTenantMembership"]] = relationship(
        "UserTenantMembership",
        back_populates="user",
        foreign_keys="[UserTenantMembership.user_id]",
    )


class UserTenantMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-to-Laboratory Tenant Membership Association.

    Controls tenant-specific authorization, status, and permissions.
    """

    __tablename__ = "user_tenant_memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Global user identity reference",
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Associated laboratory facility",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=MembershipStatus.INVITED.value,
        server_default=text(f"'{MembershipStatus.INVITED.value}'"),
        nullable=False,
        index=True,
        comment="Membership state (INVITED, PENDING_VERIFICATION, PENDING_APPROVAL, ACTIVE, SUSPENDED, DEACTIVATED, INVITATION_EXPIRED)",
    )
    is_initial_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        index=True,
        comment="Spec Invariant: Exactly one initial admin per laboratory",
    )
    permission_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Monotonically incremented on any role/permission change to invalidate stale JWTs",
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who invited or created this membership",
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who last modified this membership",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{MembershipStatus.INVITED.value}', '{MembershipStatus.PENDING_VERIFICATION.value}', '{MembershipStatus.PENDING_APPROVAL.value}', '{MembershipStatus.ACTIVE.value}', '{MembershipStatus.SUSPENDED.value}', '{MembershipStatus.DEACTIVATED.value}', '{MembershipStatus.INVITATION_EXPIRED.value}')",
            name="ck_user_tenant_memberships_status",
        ),
        # 1. Unique membership per user within a tenant
        Index(
            "uq_memberships_tenant_user",
            "tenant_id",
            "user_id",
            unique=True,
        ),
        # 2. Spec Invariant: Exactly ONE initial activation admin per laboratory
        Index(
            "uq_memberships_initial_admin_per_lab",
            "laboratory_id",
            unique=True,
            postgresql_where=text("is_initial_admin = true"),
        ),
        # 3. Spec Invariant: Unique initial admin across laboratories
        Index(
            "uq_memberships_initial_admin_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_initial_admin = true"),
        ),
    )

    # Relationships
    user: Mapped["User"] = relationship(
        "User",
        back_populates="memberships",
        foreign_keys=[user_id],
    )
    profile: Mapped["EmployeeProfile"] = relationship(
        "EmployeeProfile",
        back_populates="membership",
        uselist=False,
        cascade="all, delete-orphan",
    )
    security_settings: Mapped["UserSecuritySettings"] = relationship(
        "UserSecuritySettings",
        back_populates="membership",
        uselist=False,
        cascade="all, delete-orphan",
    )
    permission_version_record: Mapped["PermissionVersion | None"] = relationship(
        "PermissionVersion",
        back_populates="membership",
        uselist=False,
        cascade="all, delete-orphan",
    )
    section_assignments: Mapped[list["UserSectionAssignment"]] = relationship(
        "UserSectionAssignment",
        back_populates="membership",
        cascade="all, delete-orphan",
    )


class EmployeeProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory Employee Operational and HR Record.

    Stores employee ID, department, contact info, and reporting hierarchy.
    """

    __tablename__ = "employee_profiles"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="1:1 mapping to tenant membership",
    )
    employee_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique employee ID code within laboratory (e.g. EMP-001)",
    )
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Employee full legal name",
    )
    official_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Laboratory official contact email address",
    )
    mobile_number: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Employee contact telephone number",
    )
    designation: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Professional designation (e.g. 'Senior Pathologist', 'Technician')",
    )
    department: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Department name",
    )
    joining_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Official joining date",
    )
    employment_status: Mapped[str] = mapped_column(
        String(30),
        default=EmploymentStatus.FULL_TIME.value,
        server_default=text(f"'{EmploymentStatus.FULL_TIME.value}'"),
        nullable=False,
        comment="Employment type (FULL_TIME, PART_TIME, CONTRACTOR, INTERN)",
    )
    reporting_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("employee_profiles.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Self-referencing foreign key to reporting manager profile",
    )
    profile_photo_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Optional S3/MinIO presigned photo reference",
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of most recent authentication",
    )
    security_status: Mapped[str] = mapped_column(
        String(30),
        default=SecurityStatus.HEALTHY.value,
        server_default=text(f"'{SecurityStatus.HEALTHY.value}'"),
        nullable=False,
        comment="Security classification (HEALTHY, SUSPICIOUS, LOCKED)",
    )

    __table_args__ = (
        # 1. Unique Employee ID per tenant
        Index(
            "uq_employee_profiles_tenant_employee_id",
            "tenant_id",
            "employee_id",
            unique=True,
        ),
        # 2. Unique official email per tenant
        Index(
            "uq_employee_profiles_tenant_official_email",
            "tenant_id",
            "official_email",
            unique=True,
        ),
    )

    # Relationships
    membership: Mapped["UserTenantMembership"] = relationship(
        "UserTenantMembership",
        back_populates="profile",
    )
    reporting_manager: Mapped["EmployeeProfile | None"] = relationship(
        "EmployeeProfile",
        remote_side="[EmployeeProfile.id]",
        back_populates="direct_reports",
    )
    direct_reports: Mapped[list["EmployeeProfile"]] = relationship(
        "EmployeeProfile",
        back_populates="reporting_manager",
    )


class LaboratorySection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Operational Testing Section / Department within a Laboratory (e.g. Soil Testing)."""

    __tablename__ = "laboratory_sections"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Section display name (e.g. 'Building Materials', 'Soil Testing')",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Section unique machine code (e.g. 'BUILDING_MATERIALS', 'SOIL_TESTING')",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Detailed description of testing scope",
    )
    section_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("employee_profiles.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Assigned Section Manager",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational status. Sections are deactivated, never deleted.",
    )
    access_rules: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        server_default=text("'{}'::jsonb"),
        comment="Structured section access rules configuration",
    )
    operational_settings: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        server_default=text("'{}'::jsonb"),
        comment="Section-specific operational settings (e.g. environment, environmental logs)",
    )
    numbering_prefix: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Custom numbering prefix for samples and worksheets in this section",
    )
    default_test_ids: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        server_default=text("'[]'::jsonb"),
        comment="Default master test IDs mapped to this section",
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who created this section",
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Actor who last modified this section",
    )

    __table_args__ = (
        Index(
            "uq_laboratory_sections_tenant_code",
            "tenant_id",
            "code",
            unique=True,
        ),
        Index(
            "uq_laboratory_sections_tenant_name",
            "tenant_id",
            "name",
            unique=True,
        ),
    )

    # Relationships
    assignments: Mapped[list["UserSectionAssignment"]] = relationship(
        "UserSectionAssignment",
        back_populates="section",
        cascade="all, delete-orphan",
    )


class UserSectionAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-Section Mapping linking employees to one or more laboratory testing sections."""

    __tablename__ = "user_section_assignments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target employee membership",
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Assigned laboratory section",
    )
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who assigned the section",
    )

    __table_args__ = (
        Index(
            "uq_user_section_assignments_membership_section",
            "membership_id",
            "section_id",
            unique=True,
        ),
    )

    # Relationships
    membership: Mapped["UserTenantMembership"] = relationship(
        "UserTenantMembership",
        back_populates="section_assignments",
    )
    section: Mapped["LaboratorySection"] = relationship(
        "LaboratorySection",
        back_populates="assignments",
    )


class UserInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cryptographically Secure Single-Use Onboarding Invitation."""

    __tablename__ = "user_invitations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Pending tenant membership associated with this invite",
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Target recipient email address",
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Normalized recipient email",
    )
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="SHA-256 hash of single-use invitation token. Raw token is never stored.",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=InvitationStatus.PENDING.value,
        server_default=text(f"'{InvitationStatus.PENDING.value}'"),
        nullable=False,
        index=True,
        comment="Invitation status (PENDING, ACCEPTED, REVOKED, EXPIRED)",
    )
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Initial role to assign upon invitation acceptance",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Cutoff timestamp for invitation validity (typically 72 hours)",
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when invitation was successfully redeemed",
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who dispatched the invitation",
    )
    personal_message: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        comment="Optional personal welcome note from inviting administrator",
    )
    invitation_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
        server_default=text("'{}'::jsonb"),
        comment="Additional invitation metadata, e.g. designated section IDs",
    )

    __table_args__ = (
        # Partial unique index ensuring only one pending invitation per email per tenant
        Index(
            "uq_user_invitations_pending_tenant_email",
            "tenant_id",
            "normalized_email",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    # Relationships
    membership: Mapped["UserTenantMembership"] = relationship(
        "UserTenantMembership",
        foreign_keys=[membership_id],
    )
    role: Mapped["Role | None"] = relationship(
        "Role",
        foreign_keys=[role_id],
    )
    invited_by: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[invited_by_user_id],
    )


class UserSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Active and Historical Employee Browser / Device Sessions."""

    __tablename__ = "user_sessions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant membership associated with session",
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Global user account",
    )
    refresh_token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="SHA-256 digest of opaque refresh token",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="Client IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Client User-Agent string",
    )
    device_info: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Parsed client hardware and browser info (e.g. Chrome on Windows)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        index=True,
        comment="Session validity status",
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Timestamp of latest request in session",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Absolute cutoff expiry timestamp",
    )


class UserSecuritySettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-Membership Security Credentials, Lockout Counters, and MFA State."""

    __tablename__ = "user_security_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="1:1 mapping to membership",
    )
    is_mfa_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether multi-factor authentication is active",
    )
    mfa_secret: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="AES-256-GCM encrypted TOTP secret seed",
    )
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Consecutive failed authentication attempts counter",
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Lockout expiration timestamp if account is temporarily locked",
    )
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of last password change",
    )

    # Relationships
    membership: Mapped["UserTenantMembership"] = relationship(
        "UserTenantMembership",
        back_populates="security_settings",
    )


class PermissionVersion(UUIDPrimaryKeyMixin, Base):
    """Per-Membership Atomic Permission Version Counter.

    Incremented monotonically on any role change, permission grant/revocation,
    or status change (suspension/activation). Used for O(1) synchronous cache
    invalidation and stale JWT rejection.
    """

    __tablename__ = "permission_versions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="Associated membership",
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Monotonically incremented counter",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Timestamp when version was last bumped",
    )

    # Relationships
    membership: Mapped["UserTenantMembership"] = relationship(
        "UserTenantMembership",
        back_populates="permission_version_record",
    )


class LabSecurityPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory Tenant-Wide Security and Access Governance Policy."""

    __tablename__ = "lab_security_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="Tenant ID (1 policy per tenant)",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    mfa_enforced: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Enforce MFA across all employees",
    )
    mfa_enforced_roles: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
        comment="Array of role codes requiring mandatory MFA",
    )
    approval_required_for_new_users: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Requires Lab Admin manual approval before new employees become ACTIVE",
    )
    invitation_ttl_hours: Mapped[int] = mapped_column(
        Integer,
        default=72,
        server_default=text("72"),
        nullable=False,
        comment="Invitation token validity lifetime in hours",
    )
    max_active_sessions_per_user: Mapped[int] = mapped_column(
        Integer,
        default=5,
        server_default=text("5"),
        nullable=False,
        comment="Maximum concurrent active sessions per employee account",
    )
    session_idle_timeout_minutes: Mapped[int] = mapped_column(
        Integer,
        default=60,
        server_default=text("60"),
        nullable=False,
        comment="Inactivity timeout in minutes",
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who created the policy",
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Administrator who last updated the policy",
    )


class UserActivityLog(UUIDPrimaryKeyMixin, Base):
    """Append-Only User Operational Activity History."""

    __tablename__ = "user_activity_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    membership_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Actor membership reference",
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Global user ID reference",
    )
    actor_employee_id: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Snapshot of employee ID at time of event",
    )
    actor_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Snapshot of actor name at time of event",
    )
    module: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="LIMS subsystem (e.g. Customers, Job Cards, Datasheets)",
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Operational verb (e.g. USER_LOGIN, SAMPLE_INWARD, TEST_COMPLETED)",
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Target resource category",
    )
    entity_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Target resource identifier",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="Client IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Client User-Agent",
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Event parameters and sanitized payload metadata",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        index=True,
        comment="Timestamp when activity was logged (UTC)",
    )


class AccessAuditLog(UUIDPrimaryKeyMixin, Base):
    """Append-Only Access Control and Permission Audit History."""

    __tablename__ = "access_audit_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="User ID of administrative actor making change",
    )
    actor_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Snapshot of actor name",
    )
    target_membership_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_tenant_memberships.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Target membership receiving role/permission modification",
    )
    target_user_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Snapshot of affected user name",
    )
    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Category of access modification (e.g. ROLE_ASSIGNED, PERMISSION_REVOKED)",
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Change details (e.g. added permissions, previous role, justification)",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="Client IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Client User-Agent",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        index=True,
        comment="Timestamp of access audit entry (UTC)",
    )
