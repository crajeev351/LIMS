"""SQLAlchemy domain models for License Keys, Activation Attempts, OTP Challenges, Sessions, and Email Logs."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.laboratories.models import Laboratory

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.common.enums import (
    ActivationOutcome,
    EmailLogStatus,
    LicenseStatus,
    OtpPurpose,
    UserType,
)


class LicenseKey(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use activation credential binding a laboratory to its registered administrator email.

    Security Rules:
    1. The raw 16-digit numeric key is NEVER stored in plaintext. Only key_hash (HMAC-SHA256) is persisted.
    2. Exactly ONE redemption is permitted. Once status becomes REDEEMED, it is permanently immutable.
    3. The key hash is globally unique across all issued and historical keys.
    """

    __tablename__ = "license_keys"

    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Laboratory entity to be activated",
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant identity to be enabled upon activation",
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscriptions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Subscription commitment associated with this license",
    )
    registered_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Email address authorized to redeem this license key",
    )
    normalized_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Lower-cased and trimmed registered email for canonical verification",
    )
    key_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="Cryptographic HMAC-SHA256 verifier hash of the 16-digit activation key",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=LicenseStatus.GENERATED.value,
        server_default=text(f"'{LicenseStatus.GENERATED.value}'"),
        nullable=False,
        index=True,
        comment="Lifecycle status (GENERATED, SENT, REDEEMED, EXPIRED, REVOKED)",
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Timestamp of key issuance",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Cutoff timestamp after which key can no longer be redeemed",
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of successful activation redemption (UTC)",
    )
    redeemed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("lab_users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Lab Admin user account created upon redemption",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{LicenseStatus.GENERATED.value}', '{LicenseStatus.SENT.value}', '{LicenseStatus.REDEEMED.value}', '{LicenseStatus.EXPIRED.value}', '{LicenseStatus.REVOKED.value}')",
            name="ck_license_keys_status",
        ),
        # Partial unique index ensuring only one active/pending key per laboratory at a time
        Index(
            "uq_license_keys_active_per_lab",
            "laboratory_id",
            unique=True,
            postgresql_where=text("status IN ('GENERATED', 'SENT')"),
        ),
    )

    # Relationships
    laboratory: Mapped["Laboratory"] = relationship(
        "Laboratory",
        foreign_keys=[laboratory_id],
        back_populates="license_keys",
    )


class ActivationAttempt(UUIDPrimaryKeyMixin, Base):
    """Audit log recording all license key validation and redemption attempts for security monitoring."""

    __tablename__ = "activation_attempts"

    license_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("license_keys.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="License key record if matched",
    )
    laboratory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Laboratory record if identified",
    )
    submitted_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Email string entered by client on activation form",
    )
    submitted_key_prefix: Mapped[str | None] = mapped_column(
        String(4),
        nullable=True,
        comment="First 4 digits of submitted key for operational diagnostics; NEVER store full key",
    )
    ip_address: Mapped[str] = mapped_column(
        String(45),
        nullable=False,
        index=True,
        comment="Client IP address submitting request",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Client User-Agent header",
    )
    outcome: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
        comment="Result outcome (SUCCESS, INVALID_KEY, INVALID_EMAIL, EXPIRED, ALREADY_REDEEMED, REVOKED, RATE_LIMITED)",
    )
    failure_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Diagnostic detail describing why attempt failed",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Timestamp of attempt (UTC)",
    )

    __table_args__ = (
        CheckConstraint(
            f"outcome IN ('{ActivationOutcome.SUCCESS.value}', '{ActivationOutcome.INVALID_KEY.value}', '{ActivationOutcome.INVALID_EMAIL.value}', '{ActivationOutcome.EXPIRED.value}', '{ActivationOutcome.ALREADY_REDEEMED.value}', '{ActivationOutcome.REVOKED.value}', '{ActivationOutcome.RATE_LIMITED.value}')",
            name="ck_activation_attempts_outcome",
        ),
    )


class OtpChallenge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Short-lived one-time verification challenges for email verification and password resets."""

    __tablename__ = "otp_challenges"

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Normalized recipient email address",
    )
    otp_code_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Argon2id or secure HMAC hash of the 6-digit OTP code",
    )
    purpose: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Challenge intent (LAB_ACTIVATION, PASSWORD_RESET, MFA_LOGIN)",
    )
    reference_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Associated reference UUID (e.g. license_id or user_id)",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Expiration timestamp (typically 10-15 minutes after issuance)",
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when challenge was successfully redeemed",
    )
    attempts_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Number of incorrect code attempts",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
        nullable=False,
        comment="Maximum allowed submission failures before invalidation",
    )

    __table_args__ = (
        CheckConstraint(
            f"purpose IN ('{OtpPurpose.LAB_ACTIVATION.value}', '{OtpPurpose.PASSWORD_RESET.value}', '{OtpPurpose.MFA_LOGIN.value}')",
            name="ck_otp_challenges_purpose",
        ),
    )


class RefreshSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """JWT refresh token session tracker facilitating explicit revocation and token family rotation."""

    __tablename__ = "refresh_sessions"

    user_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Actor type (PLATFORM_ADMIN, LAB_USER)",
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
        comment="Foreign ID referencing platform_admins or lab_users",
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Tenant ID if lab user session (NULL for platform admins)",
    )
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="SHA-256 hash of opaque refresh token string",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Expiration timestamp of session",
    )
    is_revoked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        index=True,
        comment="Revocation flag",
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        comment="IP address associated with login",
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="User agent associated with login",
    )

    __table_args__ = (
        CheckConstraint(
            f"user_type IN ('{UserType.PLATFORM_ADMIN.value}', '{UserType.LAB_USER.value}')",
            name="ck_refresh_sessions_user_type",
        ),
    )


class EmailLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Comprehensive delivery log tracking automated platform email communications."""

    __tablename__ = "email_logs"

    recipient_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Recipient email address",
    )
    template_name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Template identifier (e.g. LAB_ACTIVATION, WELCOME, RENEWAL_REMINDER)",
    )
    subject: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Rendered email subject header",
    )
    laboratory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Associated laboratory if applicable",
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Associated tenant if applicable",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=EmailLogStatus.QUEUED.value,
        server_default=text(f"'{EmailLogStatus.QUEUED.value}'"),
        nullable=False,
        index=True,
        comment="Delivery status (QUEUED, SENT, FAILED, BOUNCED)",
    )
    provider_message_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="SMTP / Email provider message transmission ID",
    )
    error_message: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        comment="Error description if delivery failed",
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when message was accepted by upstream relay",
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
        comment="Number of retry attempts",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{EmailLogStatus.QUEUED.value}', '{EmailLogStatus.SENT.value}', '{EmailLogStatus.FAILED.value}', '{EmailLogStatus.BOUNCED.value}')",
            name="ck_email_logs_status",
        ),
    )
