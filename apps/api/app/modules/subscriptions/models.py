"""SQLAlchemy domain models for Plans, Duration Options, Subscriptions, Transactions, and Events."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.laboratories.models import Laboratory, Tenant

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, MoneyColumn, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.common.enums import (
    ActorType,
    PaymentMethod,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)


class SubscriptionPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Available SaaS tier definitions offering distinct feature packages."""

    __tablename__ = "subscription_plans"

    code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        comment="Unique machine code (e.g. STARTER, PROFESSIONAL, ENTERPRISE)",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        comment="Human-readable tier title",
    )
    description: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Summary of plan capabilities and limits",
    )
    base_price_monthly: Mapped[Decimal] = MoneyColumn(
        comment="Monthly catalog baseline price in local currency (exclusive of tax)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether plan can be selected for new onboarding or renewals",
    )
    features: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
        comment="Feature flag entitlement tags enabled by this plan",
    )

    # Relationships
    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription",
        back_populates="plan",
    )


class SubscriptionDurationOption(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable duration options (1, 3, 6, 12, 24 months, custom).

    Maintained dynamically by Super Admin rather than permanently hardcoded.
    """

    __tablename__ = "subscription_duration_options"

    code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        comment="Option code (e.g. MONTH_1, MONTH_3, MONTH_6, MONTH_12, MONTH_24, CUSTOM)",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        comment="Label display (e.g. '12 Months (Annual)')",
    )
    months: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Duration in months (NULL for custom duration)",
    )
    discount_percentage: Mapped[Decimal] = mapped_column(
        Numeric(precision=5, scale=2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
        nullable=False,
        comment="Standard discount percentage applied for this billing commitment",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active availability flag",
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Display sorting priority in Super Admin dropdowns",
    )

    # Relationships
    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription",
        back_populates="duration_option",
    )


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Subscription lifecycle state governing laboratory operational access.

    Invariant Rule: Payments live ONLY in subscription_transactions, never as columns here.
    """

    __tablename__ = "subscriptions"

    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Subscribing laboratory entity",
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Subscribing tenant context reference",
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Subscribed service tier",
    )
    duration_option_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscription_duration_options.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Billing duration option",
    )
    custom_duration_days: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Custom duration in days if duration option is custom",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=SubscriptionStatus.PENDING.value,
        server_default=text(f"'{SubscriptionStatus.PENDING.value}'"),
        nullable=False,
        index=True,
        comment="Subscription lifecycle state (PENDING, ACTIVE, EXPIRED, CANCELLED, SUSPENDED)",
    )
    start_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Effective subscription activation start date (UTC)",
    )
    end_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
        comment="Subscription validity expiration date (UTC)",
    )
    activation_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Cutoff timestamp for single-use activation key redemption",
    )
    is_trial: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Flag indicating zero-cost demonstration or trial period",
    )
    auto_renew: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Whether subscription is flagged for automated renewal processing",
    )
    internal_notes: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        comment="Confidential administrative notes",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{SubscriptionStatus.PENDING.value}', '{SubscriptionStatus.ACTIVE.value}', '{SubscriptionStatus.EXPIRED.value}', '{SubscriptionStatus.CANCELLED.value}', '{SubscriptionStatus.SUSPENDED.value}')",
            name="ck_subscriptions_status",
        ),
        Index("ix_subscriptions_lab_status", "laboratory_id", "status"),
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship(
        "Laboratory",
        foreign_keys=[laboratory_id],
        back_populates="subscriptions",
    )
    tenant: Mapped["Tenant"] = relationship(
        "Tenant",
        foreign_keys=[tenant_id],
    )
    plan: Mapped["SubscriptionPlan"] = relationship(
        "SubscriptionPlan", back_populates="subscriptions"
    )
    duration_option: Mapped["SubscriptionDurationOption"] = relationship(
        "SubscriptionDurationOption", back_populates="subscriptions"
    )
    transactions: Mapped[list["SubscriptionTransaction"]] = relationship(
        "SubscriptionTransaction",
        back_populates="subscription",
    )
    events: Mapped[list["SubscriptionEvent"]] = relationship(
        "SubscriptionEvent",
        back_populates="subscription",
    )


class SubscriptionTransaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Financial ledger tracking subscription payments, renewals, partial payments, and refunds."""

    __tablename__ = "subscription_transactions"

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscriptions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Associated subscription commitment",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Associated laboratory",
    )
    transaction_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Transaction category (INITIAL_PAYMENT, RENEWAL, PARTIAL_PAYMENT, REFUND, ADJUSTMENT)",
    )
    amount: Mapped[Decimal] = MoneyColumn(
        comment="Base transaction amount before taxes and discounts",
    )
    tax_amount: Mapped[Decimal] = MoneyColumn(
        comment="Applicable tax amount (GST / VAT)",
    )
    discount_amount: Mapped[Decimal] = MoneyColumn(
        comment="Discount deducted from amount",
    )
    total_amount: Mapped[Decimal] = MoneyColumn(
        comment="Net settled total amount (amount + tax - discount)",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        default="INR",
        server_default=text("'INR'"),
        nullable=False,
        comment="Three-letter ISO currency code",
    )
    payment_status: Mapped[str] = mapped_column(
        String(30),
        default=PaymentStatus.PENDING.value,
        server_default=text(f"'{PaymentStatus.PENDING.value}'"),
        nullable=False,
        index=True,
        comment="Settlement status (PENDING, PAID, PARTIALLY_PAID, FAILED, REFUNDED)",
    )
    payment_method: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="Payment method (BANK_TRANSFER, UPI, CREDIT_CARD, CHEQUE, CASH, GATEWAY)",
    )
    payment_reference: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="External reference number (bank UTR, cheque number, gateway payment ID)",
    )
    payment_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when payment was realized and verified",
    )
    recorded_by_admin_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("platform_admins.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Super Admin who verified and entered transaction record",
    )
    notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Audit remarks or accounting notes",
    )

    __table_args__ = (
        CheckConstraint(
            f"transaction_type IN ('{TransactionType.INITIAL_PAYMENT.value}', '{TransactionType.RENEWAL.value}', '{TransactionType.PARTIAL_PAYMENT.value}', '{TransactionType.REFUND.value}', '{TransactionType.ADJUSTMENT.value}')",
            name="ck_sub_trans_type",
        ),
        CheckConstraint(
            f"payment_status IN ('{PaymentStatus.PENDING.value}', '{PaymentStatus.PAID.value}', '{PaymentStatus.PARTIALLY_PAID.value}', '{PaymentStatus.FAILED.value}', '{PaymentStatus.REFUNDED.value}')",
            name="ck_sub_trans_payment_status",
        ),
        CheckConstraint(
            f"payment_method IS NULL OR payment_method IN ('{PaymentMethod.BANK_TRANSFER.value}', '{PaymentMethod.UPI.value}', '{PaymentMethod.CREDIT_CARD.value}', '{PaymentMethod.CHEQUE.value}', '{PaymentMethod.CASH.value}', '{PaymentMethod.GATEWAY.value}')",
            name="ck_sub_trans_payment_method",
        ),
        # Unique payment reference where reference is supplied
        Index(
            "uq_sub_trans_reference",
            "payment_reference",
            unique=True,
            postgresql_where=text("payment_reference IS NOT NULL"),
        ),
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship(
        "Laboratory",
        foreign_keys=[laboratory_id],
        back_populates="subscription_transactions",
    )
    subscription: Mapped["Subscription"] = relationship(
        "Subscription", back_populates="transactions"
    )


class SubscriptionEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only chronological audit log of subscription lifecycle transitions."""

    __tablename__ = "subscription_events"

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscriptions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target subscription",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target laboratory",
    )
    event_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
        comment="Event category (CREATED, ACTIVATED, RENEWED, EXPIRED, SUSPENDED, REACTIVATED, CANCELLED)",
    )
    previous_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="Status prior to event occurrence",
    )
    new_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Resulting subscription status",
    )
    effective_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Date and time when transition takes effect",
    )
    actor_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Actor identity category (PLATFORM_ADMIN, SYSTEM, LAB_USER)",
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="Identifier of actor initiating transition",
    )
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
        comment="Contextual parameters associated with transition",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Event insertion timestamp (UTC)",
    )

    __table_args__ = (
        CheckConstraint(
            f"event_type IN ('{SubscriptionEventType.CREATED.value}', '{SubscriptionEventType.ACTIVATED.value}', '{SubscriptionEventType.RENEWED.value}', '{SubscriptionEventType.EXPIRED.value}', '{SubscriptionEventType.SUSPENDED.value}', '{SubscriptionEventType.REACTIVATED.value}', '{SubscriptionEventType.CANCELLED.value}')",
            name="ck_sub_events_type",
        ),
        CheckConstraint(
            f"actor_type IN ('{ActorType.PLATFORM_ADMIN.value}', '{ActorType.SYSTEM.value}', '{ActorType.LAB_USER.value}')",
            name="ck_sub_events_actor_type",
        ),
    )

    # Relationships
    subscription: Mapped["Subscription"] = relationship("Subscription", back_populates="events")
    laboratory: Mapped["Laboratory"] = relationship(
        "Laboratory",
        foreign_keys=[laboratory_id],
        back_populates="subscription_events",
    )
