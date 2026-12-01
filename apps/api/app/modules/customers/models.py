"""SQLAlchemy 2.x Domain Models for Customer Management, CRM, Addresses, Documents, and Merging."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CustomerTypeMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Customer Types (Individual, Corporate, Government, etc.)."""

    __tablename__ = "customer_types"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for system defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique identifier code e.g. INDIVIDUAL, COMPANY, GOVERNMENT",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Localized UI display label",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_customer_types_tenant_code", "tenant_id", "code", unique=True),)


class CustomerCategoryMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Customer Categories and Contract Tiers."""

    __tablename__ = "customer_categories"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for system defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Category code e.g. TIER_1_CORPORATE, REGULAR_CLIENT",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Display name",
    )
    discount_rate_default: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Default discount percentage for this tier",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_customer_categories_tenant_code", "tenant_id", "code", unique=True),
    )


class PaymentTermMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Commercial Payment Terms."""

    __tablename__ = "payment_terms"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Term code e.g. ADVANCE, NET_15, NET_30",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    credit_days: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        comment="Allowed payment window in days",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_payment_terms_tenant_code", "tenant_id", "code", unique=True),)


class Customer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer Organization / Commercial Account Domain Entity."""

    __tablename__ = "customers"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    customer_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Sequential customer account identifier (e.g. CUST-2026-0001)",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Company or individual legal/trade name",
    )
    organization_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
        comment="Optional commercial corporate / organization name",
    )
    customer_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_types.id", ondelete="SET NULL"),
        nullable=True,
    )
    customer_type: Mapped[str] = mapped_column(
        String(50),
        default="COMPANY",
        server_default=text("'COMPANY'"),
        comment="Snapshot code of customer type",
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    category: Mapped[str] = mapped_column(
        String(50),
        default="REGULAR_CLIENT",
        server_default=text("'REGULAR_CLIENT'"),
        comment="Snapshot code of customer category",
    )
    payment_term_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payment_terms.id", ondelete="SET NULL"),
        nullable=True,
    )
    billing_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Official legal billing name shown on quotations and invoices",
    )
    credit_period_days_override: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Optional customer-specific credit period days overriding default payment term",
    )
    credit_hold_status: Mapped[str] = mapped_column(
        String(30),
        default="ACTIVE",
        server_default=text("'ACTIVE'"),
        nullable=False,
        comment="Billing credit account status: ACTIVE, WARN, RESTRICTED, ON_HOLD",
    )
    credit_limit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Maximum outstanding invoice credit limit",
    )
    currency: Mapped[str] = mapped_column(
        String(10),
        default="INR",
        server_default=text("'INR'"),
    )

    # Sensitive encrypted attributes & HMAC blind indexes
    encrypted_gstin: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="AES-256-GCM encrypted Tax/GST Identification Number",
    )
    gstin_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="HMAC-SHA256 blind index for exact GSTIN match",
    )
    encrypted_pan: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="AES-256-GCM encrypted PAN card number",
    )
    pan_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="HMAC-SHA256 blind index for exact PAN match",
    )
    encrypted_email: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="AES-256-GCM encrypted official billing email",
    )
    email_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="HMAC-SHA256 blind index for email lookups",
    )
    encrypted_mobile: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="AES-256-GCM encrypted primary phone/mobile",
    )
    mobile_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="HMAC-SHA256 blind index for phone lookups",
    )

    billing_address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    city: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
    )
    state: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    state_code: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="Jurisdiction / GST state code for place of supply",
    )
    postal_code: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )
    country: Mapped[str] = mapped_column(
        String(100),
        default="India",
        server_default=text("'India'"),
    )
    website: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="ACTIVE",
        server_default=text("'ACTIVE'"),
        comment="Lifecycle status: ACTIVE, ON_HOLD, SUSPENDED, MERGED_INACTIVE",
    )
    merged_into_customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        comment="Survivor customer pointer if merged",
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        comment="Active flag; soft-deactivation blocks new inward creations",
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    contacts: Mapped[list["CustomerContact"]] = relationship(
        "CustomerContact",
        back_populates="customer",
        cascade="all, delete-orphan",
    )
    addresses: Mapped[list["CustomerAddress"]] = relationship(
        "CustomerAddress",
        back_populates="customer",
        cascade="all, delete-orphan",
    )
    documents: Mapped[list["CustomerDocument"]] = relationship(
        "CustomerDocument",
        back_populates="customer",
        cascade="all, delete-orphan",
    )
    notes: Mapped[list["CustomerNote"]] = relationship(
        "CustomerNote",
        back_populates="customer",
        cascade="all, delete-orphan",
    )
    portal_accounts: Mapped[list["CustomerPortalAccount"]] = relationship(
        "CustomerPortalAccount",
        back_populates="customer",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_customers_tenant_code", "tenant_id", "customer_code", unique=True),
        Index("ix_customers_tenant_status", "tenant_id", "status"),
        Index("ix_customers_tenant_name", "tenant_id", "name"),
    )


class CustomerContact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer Authorized Representatives and Billing Contacts."""

    __tablename__ = "customer_contacts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    designation: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    department: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    encrypted_email: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    email_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    encrypted_mobile: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    mobile_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    telephone: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_billing_contact: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="contacts")


class CustomerAddress(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-Site / Billing / Delivery Addresses for Customer Accounts."""

    __tablename__ = "customer_addresses"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    address_type: Mapped[str] = mapped_column(
        String(50),
        default="BILLING",
        server_default=text("'BILLING'"),
        comment="BILLING, SHIPPING, SITE_OFFICE, HEAD_OFFICE",
    )
    site_or_branch_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Site/Project Name e.g. 'Metro Corridor Phase 2'",
    )
    address_line1: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    address_line2: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    state: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    state_code: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="Branch / shipping GST state code",
    )
    postal_code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    country: Mapped[str] = mapped_column(
        String(100),
        default="India",
        server_default=text("'India'"),
    )
    encrypted_gstin: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Branch-specific GSTIN if multi-state",
    )
    gstin_bidx: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="addresses")


class CustomerDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer KYC, Compliance, and Commercial Documents stored in S3."""

    __tablename__ = "customer_documents"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(
        String(50),
        default="OTHER",
        server_default=text("'OTHER'"),
        comment="GST_CERT, PAN_CARD, NDA, PURCHASE_ORDER, CONTRACT, OTHER",
    )
    file_key: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="S3 object key",
    )
    file_size_bytes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    checksum_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="documents")


class CustomerNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Internal Staff Notes, Relationship Logs, and Special Instructions."""

    __tablename__ = "customer_notes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    note_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_pinned: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="notes")


class CustomerMergeHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit Trail and Snapshot for Controlled Customer Merges."""

    __tablename__ = "customer_merge_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        comment="The customer deactivated/merged away",
    )
    survivor_customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        comment="The customer retained",
    )
    merged_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    snapshot_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        comment="Complete serialized state of source customer prior to merge",
    )


class CustomerActivityLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit Activity Trail for Customer Profile Modifications and Justifications."""

    __tablename__ = "customer_activity_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="CREATED, UPDATED, DEACTIVATED, REACTIVATED, OVERRIDE_DUPLICATE, SENSITIVE_VIEWED",
    )
    details: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )


class CustomerPortalAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """External Customer Portal login account strictly isolated from internal lab staff."""

    __tablename__ = "customer_portal_accounts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    contact_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Argon2id hash; random cryptographic placeholder until customer activates account",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="INVITED",
        server_default=text("'INVITED'"),
        nullable=False,
        index=True,
        comment="Lifecycle status: INVITED, ACTIVE, SUSPENDED, REVOKED",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="portal_accounts")
    invitations: Mapped[list["CustomerPortalInvitation"]] = relationship(
        "CustomerPortalInvitation",
        back_populates="portal_account",
        cascade="all, delete-orphan",
        order_by="CustomerPortalInvitation.created_at.desc()",
    )
    sessions: Mapped[list["CustomerPortalSession"]] = relationship(
        "CustomerPortalSession",
        back_populates="portal_account",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('INVITED', 'ACTIVE', 'SUSPENDED', 'REVOKED')",
            name="ck_customer_portal_accounts_status",
        ),
        Index(
            "uq_customer_portal_tenant_email",
            "tenant_id",
            "normalized_email",
            unique=True,
        ),
        Index("ix_customer_portal_tenant_customer", "tenant_id", "customer_id"),
    )


class CustomerPortalInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use cryptographic onboarding / password-setup invitation link for a customer."""

    __tablename__ = "customer_portal_invitations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    portal_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_portal_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    invitation_type: Mapped[str] = mapped_column(
        String(30),
        default="ONBOARDING",
        server_default=text("'ONBOARDING'"),
        nullable=False,
        comment="ONBOARDING or PASSWORD_RESET",
    )
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="SHA-256 hex digest of single-use cryptographic setup token",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        server_default=text("'PENDING'"),
        nullable=False,
        index=True,
        comment="PENDING, ACCEPTED, REVOKED, EXPIRED",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    personal_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    portal_account: Mapped["CustomerPortalAccount"] = relationship(
        "CustomerPortalAccount", back_populates="invitations"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'ACCEPTED', 'REVOKED', 'EXPIRED')",
            name="ck_customer_portal_invitations_status",
        ),
        CheckConstraint(
            "invitation_type IN ('ONBOARDING', 'PASSWORD_RESET')",
            name="ck_customer_portal_invitations_type",
        ),
    )


class CustomerPortalSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Refresh session tracking with SHA-256 rotation for Customer Portal logins."""

    __tablename__ = "customer_portal_sessions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    portal_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_portal_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    refresh_token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
    )
    is_revoked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    client_ip: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    portal_account: Mapped["CustomerPortalAccount"] = relationship(
        "CustomerPortalAccount", back_populates="sessions"
    )
