"""SQLAlchemy domain models for Laboratories, Tenants, Contacts, and Lab Users."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.licenses.models import LicenseKey
    from app.modules.subscriptions.models import (
        Subscription,
        SubscriptionEvent,
        SubscriptionTransaction,
    )

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.common.enums import LaboratoryStatus


class LaboratoryType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Maintainable laboratory category classification (e.g. Soil, Water, Chemical)."""

    __tablename__ = "laboratory_types"

    code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        comment="Unique machine code (e.g. BUILDING_MATERIALS, SOIL_TESTING)",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        comment="Human-readable category name",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Description of testing domain",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether category is available for new laboratory onboarding",
    )

    # Relationships
    laboratories: Mapped[list["Laboratory"]] = relationship(
        "Laboratory",
        back_populates="laboratory_type",
    )


class Laboratory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Master record of an onboarded testing laboratory customer."""

    __tablename__ = "laboratories"

    lab_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_types.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Foreign key to laboratory category",
    )
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
        comment="Operating laboratory trade name",
    )
    legal_name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Official registered legal entity name",
    )
    gst_number: Mapped[str | None] = mapped_column(
        String(15),
        nullable=True,
        index=True,
        comment="Goods and Services Tax Identification Number (India GSTIN)",
    )
    pan_number: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        index=True,
        comment="Permanent Account Number (India PAN)",
    )
    contact_number: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Primary telephone / mobile contact number",
    )
    official_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Official corporate email address",
    )
    website: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Laboratory official website URL",
    )
    address_line1: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Street address line 1",
    )
    address_line2: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Street address line 2 / landmark",
    )
    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="City / municipality",
    )
    state: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="State / Province",
    )
    state_code: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="Configurable jurisdiction / GST state code",
    )
    pincode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Postal ZIP / PIN code",
    )
    country: Mapped[str] = mapped_column(
        String(100),
        default="India",
        server_default=text("'India'"),
        nullable=False,
        comment="Country of registration",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=LaboratoryStatus.PENDING_ACTIVATION.value,
        server_default=text(f"'{LaboratoryStatus.PENDING_ACTIVATION.value}'"),
        nullable=False,
        index=True,
        comment="Laboratory lifecycle status (PENDING_ACTIVATION, ACTIVE, SUSPENDED, DEACTIVATED)",
    )
    suspended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when laboratory was manually suspended by Super Admin",
    )
    suspended_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Administrative justification for suspension",
    )
    internal_notes: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        comment="Confidential internal notes visible only to Super Admin",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{LaboratoryStatus.PENDING_ACTIVATION.value}', '{LaboratoryStatus.ACTIVE.value}', '{LaboratoryStatus.SUSPENDED.value}', '{LaboratoryStatus.DEACTIVATED.value}')",
            name="ck_laboratories_status",
        ),
    )

    # Relationships
    laboratory_type: Mapped["LaboratoryType"] = relationship(
        "LaboratoryType",
        back_populates="laboratories",
    )
    tenant: Mapped["Tenant"] = relationship(
        "Tenant",
        back_populates="laboratory",
        uselist=False,
        cascade="all, delete-orphan",
    )
    contacts: Mapped[list["LabContact"]] = relationship(
        "LabContact",
        back_populates="laboratory",
    )
    users: Mapped[list["LabUser"]] = relationship(
        "LabUser",
        back_populates="laboratory",
    )
    # Subscription-related relationships for eager loading
    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription",
        back_populates="laboratory",
        foreign_keys="Subscription.laboratory_id",
    )
    license_keys: Mapped[list["LicenseKey"]] = relationship(
        "LicenseKey",
        back_populates="laboratory",
        foreign_keys="LicenseKey.laboratory_id",
    )
    subscription_transactions: Mapped[list["SubscriptionTransaction"]] = relationship(
        "SubscriptionTransaction",
        back_populates="laboratory",
        foreign_keys="SubscriptionTransaction.laboratory_id",
    )
    subscription_events: Mapped[list["SubscriptionEvent"]] = relationship(
        "SubscriptionEvent",
        back_populates="laboratory",
        foreign_keys="SubscriptionEvent.laboratory_id",
    )


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Isolated multi-tenant identity corresponding 1:1 to a laboratory customer."""

    __tablename__ = "tenants"

    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
        comment="Mandatory 1:1 foreign key binding tenant to exactly one laboratory",
    )
    slug: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        index=True,
        comment="URL-safe unique tenant slug identifier",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Tenant access enabled flag; strictly false until license activation succeeds",
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship(
        "Laboratory",
        back_populates="tenant",
    )
    contacts: Mapped[list["LabContact"]] = relationship(
        "LabContact",
        back_populates="tenant",
    )
    users: Mapped[list["LabUser"]] = relationship(
        "LabUser",
        back_populates="tenant",
    )


class LabContact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authorized administrative or technical contacts for a laboratory."""

    __tablename__ = "lab_contacts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for Row-Level Security isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Contact person full name",
    )
    designation: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Role or title (e.g. Quality Head, Director)",
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Contact email address",
    )
    phone: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Contact phone number",
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether this is the primary point of contact",
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship("Laboratory", back_populates="contacts")
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="contacts")


class LabUser(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory personnel accounts (Lab Admins, Quality Analysts, Technicians)."""

    __tablename__ = "lab_users"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for Row-Level Security isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="User full legal name",
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="User login email address",
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Normalized (lower-cased, trimmed) email for strict uniqueness guarantees",
    )
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Argon2id password hash",
    )
    mobile_number: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Mobile phone number",
    )
    designation: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Professional designation / job title",
    )
    role: Mapped[str] = mapped_column(
        String(50),
        default="LAB_ADMIN",
        server_default=text("'LAB_ADMIN'"),
        nullable=False,
        comment="Role in laboratory (LAB_ADMIN, LAB_ANALYST, QUALITY_MANAGER)",
    )
    is_initial_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        index=True,
        comment="True if this user is the initial activation identity created at license redemption",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Account active status flag",
    )
    is_mfa_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="MFA status flag",
    )
    mfa_secret: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="Encrypted TOTP MFA secret",
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of most recent successful login",
    )

    __table_args__ = (
        # 1. Unique email within the same tenant
        Index(
            "uq_lab_users_tenant_normalized_email",
            "tenant_id",
            "normalized_email",
            unique=True,
        ),
        # 2. Spec Invariant: Exactly ONE initial activation identity per laboratory
        Index(
            "uq_lab_users_initial_admin_per_lab",
            "laboratory_id",
            unique=True,
            postgresql_where=text("is_initial_admin = true"),
        ),
        # 3. Spec Invariant: Unique normalized email across all initial activation identities
        # (same email cannot activate another laboratory)
        Index(
            "uq_lab_users_initial_admin_normalized_email",
            "normalized_email",
            unique=True,
            postgresql_where=text("is_initial_admin = true"),
        ),
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship("Laboratory", back_populates="users")
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="users")
