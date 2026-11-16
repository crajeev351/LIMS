"""Access Control Enums: Modules, Actions, Scopes, and Capability Flags."""

from enum import StrEnum


class PermissionScope(StrEnum):
    """Operational authorization boundary for permission grants."""

    OWN = "own"
    ASSIGNED = "assigned"
    SECTION = "section"
    ALL = "all"


class PermissionAction(StrEnum):
    """Action verbs supported across LIMS functional modules."""

    VIEW = "view"
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"
    APPROVE = "approve"
    EXPORT = "export"
    DOWNLOAD = "download"
    CONFIGURE = "configure"


class PermissionModule(StrEnum):
    """Canonical functional modules of the Imperium LIMS platform."""

    DASHBOARD = "Dashboard"
    CUSTOMERS = "Customers"
    MATERIAL_INWARD = "Material Inward"
    TEST_SCHEDULING = "Test Scheduling"
    JOB_CARDS = "Job Cards"
    DATASHEETS = "Datasheets"
    REPORTS = "Reports"
    BILLING = "Billing"
    PAYMENTS = "Payments"
    USER_MANAGEMENT = "User Management"
    SETTINGS = "Settings"
    MASTER_DATA = "Master Data"
    EQUIPMENT = "Equipment"
    SECTIONS = "Sections"


# Numeric order for scope comparison (higher number = broader access)
SCOPE_RANK: dict[str, int] = {
    PermissionScope.OWN.value: 1,
    PermissionScope.ASSIGNED.value: 2,
    PermissionScope.SECTION.value: 3,
    "assigned_section": 3,
    PermissionScope.ALL.value: 4,
}
