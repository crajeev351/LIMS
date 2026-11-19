"""SQLAlchemy domain models for Platform Administration and System Auditing."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.common.enums import ActorType


class PlatformRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Platform administrator role defining system access privileges."""

    __tablename__ = "platform_roles"

    name: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        comment="Unique role identifier (e.g. SUPER_ADMIN, SUPPORT_ADMIN)",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Human-readable description of role scope",
    )
    permissions: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
        comment="Array of granted system permission strings",
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="System protected role that cannot be deleted",
    )

    # Relationships
    admins: Mapped[list["PlatformAdmin"]] = relationship(
        "PlatformAdmin",
        back_populates="role",
        cascade="all, delete-orphan",
    )


class PlatformAdmin(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Internal company administrator account (Imperium Official)."""

    __tablename__ = "platform_admins"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("platform_roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Foreign key to platform role defining permissions",
    )
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Full legal name of administrator",
    )
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
        comment="Normalized unique administrator email",
    )
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Argon2id password hash",
    )
    mfa_secret: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="Encrypted TOTP MFA secret seed",
    )
    is_mfa_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether multi-factor authentication is active",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Account operational status",
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of last successful authentication",
    )

    # Relationships
    role: Mapped["PlatformRole"] = relationship("PlatformRole", back_populates="admins")


class AuditLog(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail capturing administrative and critical operations.

    Security Rule: Never allow UPDATE or DELETE operations on this table.
    """

    __tablename__ = "audit_logs"

    actor_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Identity category of actor (PLATFORM_ADMIN, LAB_USER, SYSTEM)",
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="UUID identifier of actor if identifiable",
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Domain action name (e.g. LABORATORY_CREATED, LICENSE_REDEEMED)",
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Resource entity type affected",
    )
    entity_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Identifier of affected entity",
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Tenant ID if operation is tenant-scoped",
    )
    laboratory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Laboratory ID if associated with a lab",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="Client IP address",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="HTTP User-Agent header",
    )
    correlation_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Distributed tracing correlation request ID",
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Structured payload containing change details or parameters",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        index=True,
        comment="Timestamp when audit entry was recorded (UTC)",
    )

    __table_args__ = (
        CheckConstraint(
            f"actor_type IN ('{ActorType.PLATFORM_ADMIN.value}', '{ActorType.LAB_USER.value}', '{ActorType.SYSTEM.value}')",
            name="ck_audit_logs_actor_type",
        ),
        Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),
        Index("ix_audit_logs_lab_created", "laboratory_id", "created_at"),
    )


class DemoBookingLead(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Prospective client inquiries requesting a live 1-on-1 walkthrough."""

    __tablename__ = "demo_booking_leads"

    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Applicant full name",
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Official work email address",
    )
    phone: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Phone / WhatsApp number",
    )
    lab_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        comment="Diagnostic laboratory / medical institution name",
    )
    role_designation: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Professional role or designation within the lab",
    )
    daily_test_volume: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Estimated daily test volume or patient scale",
    )
    preferred_date: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Preferred demo appointment date",
    )
    preferred_time_slot: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Preferred demo time slot",
    )
    specific_needs: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        comment="Specific questions, integrations, or clinical requirements",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="NEW",
        server_default=text("'NEW'"),
        nullable=False,
        index=True,
        comment="Lead status: NEW, CONTACTED, SCHEDULED, CONVERTED, ARCHIVED",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Client device IP address captured on submission",
    )
    screen_resolution: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Client display screen resolution (e.g. 1920x1080)",
    )
    device_type: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Inferred client hardware device type (Mobile Phone, Laptop, PC / Desktop)",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Client browser user agent string",
    )
