"""Business modules domain models and exports for Alembic and application runtime."""

from app.modules.access_control.models import (
    Permission,
    Role,
    RolePermission,
    UserPermission,
    UserRole,
)
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    MeasurementUnit,
    TestMethod,
    TestPricingRule,
    TestStandard,
)
from app.modules.common.enums import (
    AccessAuditEventType,
    ActorType,
    EmailLogStatus,
    EmploymentStatus,
    InvitationStatus,
    LaboratoryStatus,
    LicenseStatus,
    MembershipStatus,
    OtpPurpose,
    PaymentMethod,
    PaymentStatus,
    PermissionScope,
    SecurityStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
    UserType,
)
from app.modules.configuration.models import (
    DatasheetTemplate,
    LaboratoryOperationalSettings,
    NumberingSequence,
    ReportTemplate,
)
from app.modules.equipment.models import (
    Instrument,
    InstrumentCalibration,
    InstrumentMaintenanceLog,
)
from app.modules.formulas.models import (
    CalculationFormula,
    FormulaVersion,
)
from app.modules.laboratories.models import (
    LabContact,
    Laboratory,
    LaboratoryType,
    LabUser,
    Tenant,
)
from app.modules.licenses.models import (
    ActivationAttempt,
    EmailLog,
    LicenseKey,
    OtpChallenge,
    RefreshSession,
)
from app.modules.platform.models import (
    AuditLog,
    PlatformAdmin,
    PlatformRole,
)
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    LabSecurityPolicy,
    PermissionVersion,
    User,
    UserActivityLog,
    UserInvitation,
    UserSectionAssignment,
    UserSecuritySettings,
    UserSession,
    UserTenantMembership,
)

__all__ = [
    # Enums
    "AccessAuditEventType",
    "ActorType",
    "EmailLogStatus",
    "EmploymentStatus",
    "InvitationStatus",
    "LaboratoryStatus",
    "LicenseStatus",
    "MembershipStatus",
    "OtpPurpose",
    "PaymentMethod",
    "PaymentStatus",
    "PermissionScope",
    "SecurityStatus",
    "SubscriptionEventType",
    "SubscriptionStatus",
    "TransactionType",
    "UserType",
    # Platform
    "AuditLog",
    "PlatformAdmin",
    "PlatformRole",
    # Laboratories
    "LabContact",
    "LabUser",
    "Laboratory",
    "LaboratoryType",
    "Tenant",
    # Subscriptions
    "Subscription",
    "SubscriptionDurationOption",
    "SubscriptionEvent",
    "SubscriptionPlan",
    "SubscriptionTransaction",
    # Licenses
    "ActivationAttempt",
    "EmailLog",
    "LicenseKey",
    "OtpChallenge",
    "RefreshSession",
    # Access Control (Module 2)
    "Permission",
    "Role",
    "RolePermission",
    "UserRole",
    "UserPermission",
    # Users & Identity (Module 2)
    "User",
    "UserTenantMembership",
    "EmployeeProfile",
    "LaboratorySection",
    "UserSectionAssignment",
    "UserInvitation",
    "UserSession",
    "UserSecuritySettings",
    "LabSecurityPolicy",
    "PermissionVersion",
    "UserActivityLog",
    "AccessAuditLog",
    # Catalogues (Module 3)
    "MeasurementUnit",
    "TestStandard",
    "TestMethod",
    "MasterTest",
    "LaboratoryEnabledTest",
    "TestPricingRule",
    # Formulas (Module 3)
    "CalculationFormula",
    "FormulaVersion",
    # Equipment (Module 3)
    "Instrument",
    "InstrumentCalibration",
    "InstrumentMaintenanceLog",
    # Configuration & Templates (Module 3)
    "DatasheetTemplate",
    "ReportTemplate",
    "NumberingSequence",
    "LaboratoryOperationalSettings",
]
