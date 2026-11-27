"""Domain enumerations for Module 1 (Super Admin, Onboarding & Licensing)."""

import enum


class LaboratoryStatus(enum.StrEnum):
    """Lifecycle statuses for a testing laboratory entity."""

    PENDING_ACTIVATION = "PENDING_ACTIVATION"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DEACTIVATED = "DEACTIVATED"


class SubscriptionStatus(enum.StrEnum):
    """Lifecycle statuses for a tenant subscription."""

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    SUSPENDED = "SUSPENDED"


class LicenseStatus(enum.StrEnum):
    """Single-use activation license lifecycle statuses."""

    GENERATED = "GENERATED"
    SENT = "SENT"
    REDEEMED = "REDEEMED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class TransactionType(enum.StrEnum):
    """Subscription financial transaction categories."""

    INITIAL_PAYMENT = "INITIAL_PAYMENT"
    RENEWAL = "RENEWAL"
    PARTIAL_PAYMENT = "PARTIAL_PAYMENT"
    REFUND = "REFUND"
    ADJUSTMENT = "ADJUSTMENT"


class PaymentStatus(enum.StrEnum):
    """Settlement status of a payment transaction."""

    PENDING = "PENDING"
    PAID = "PAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class PaymentMethod(enum.StrEnum):
    """Supported payment channels for SaaS subscriptions."""

    BANK_TRANSFER = "BANK_TRANSFER"
    UPI = "UPI"
    CREDIT_CARD = "CREDIT_CARD"
    CHEQUE = "CHEQUE"
    CASH = "CASH"
    GATEWAY = "GATEWAY"


class SubscriptionEventType(enum.StrEnum):
    """Lifecycle event types tracked in append-only subscription history."""

    CREATED = "CREATED"
    ACTIVATED = "ACTIVATED"
    RENEWED = "RENEWED"
    EXPIRED = "EXPIRED"
    SUSPENDED = "SUSPENDED"
    REACTIVATED = "REACTIVATED"
    CANCELLED = "CANCELLED"


class ActivationOutcome(enum.StrEnum):
    """Audit outcomes for laboratory license activation attempts."""

    SUCCESS = "SUCCESS"
    INVALID_KEY = "INVALID_KEY"
    INVALID_EMAIL = "INVALID_EMAIL"
    EXPIRED = "EXPIRED"
    ALREADY_REDEEMED = "ALREADY_REDEEMED"
    REVOKED = "REVOKED"
    RATE_LIMITED = "RATE_LIMITED"


class EmailLogStatus(enum.StrEnum):
    """Delivery status for automated platform emails."""

    QUEUED = "QUEUED"
    SENT = "SENT"
    FAILED = "FAILED"
    BOUNCED = "BOUNCED"


class ActorType(enum.StrEnum):
    """Actor identity category for audit trails and events."""

    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    LAB_USER = "LAB_USER"
    CUSTOMER_USER = "CUSTOMER_USER"
    SYSTEM = "SYSTEM"


class OtpPurpose(enum.StrEnum):
    """Purposes for one-time verification challenge codes."""

    LAB_ACTIVATION = "LAB_ACTIVATION"
    PASSWORD_RESET = "PASSWORD_RESET"  # noqa: S105
    MFA_LOGIN = "MFA_LOGIN"


class UserType(enum.StrEnum):
    """Category of authenticating user."""

    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    LAB_USER = "LAB_USER"
    CUSTOMER_USER = "CUSTOMER_USER"


class CustomerPortalAccountStatus(enum.StrEnum):
    """Lifecycle statuses for a customer portal login account."""

    INVITED = "INVITED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


class MembershipStatus(enum.StrEnum):
    """Lifecycle statuses for a user's membership in a laboratory tenant."""

    INVITED = "INVITED"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DEACTIVATED = "DEACTIVATED"
    INVITATION_EXPIRED = "INVITATION_EXPIRED"


class InvitationStatus(enum.StrEnum):
    """Statuses for employee onboarding invitations."""

    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class EmploymentStatus(enum.StrEnum):
    """Employment relationship classifications."""

    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACTOR = "CONTRACTOR"
    INTERN = "INTERN"


class SecurityStatus(enum.StrEnum):
    """Risk/security classification for employee accounts."""

    HEALTHY = "HEALTHY"
    SUSPICIOUS = "SUSPICIOUS"
    LOCKED = "LOCKED"


class PermissionScope(enum.StrEnum):
    """Authorization operational scopes."""

    OWN = "own"
    ASSIGNED_SECTION = "assigned_section"
    ALL = "all"


class AccessAuditEventType(enum.StrEnum):
    """Event types for append-only access and permission audit trail."""

    ROLE_ASSIGNED = "ROLE_ASSIGNED"
    ROLE_REVOKED = "ROLE_REVOKED"
    PERMISSION_GRANTED = "PERMISSION_GRANTED"
    PERMISSION_REVOKED = "PERMISSION_REVOKED"
    USER_SUSPENDED = "USER_SUSPENDED"
    USER_ACTIVATED = "USER_ACTIVATED"
    USER_DEACTIVATED = "USER_DEACTIVATED"
    SECURITY_POLICY_CHANGED = "SECURITY_POLICY_CHANGED"
    SESSION_REVOKED = "SESSION_REVOKED"
