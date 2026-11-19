"""Pydantic v2 validation schemas for Laboratory Employee Records and User Management."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.common.enums import EmploymentStatus


class UserRoleSummary(BaseModel):
    """Concise representation of a role assigned to an employee."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str


class UserSectionSummary(BaseModel):
    """Concise representation of a testing section assigned to an employee."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str


class ManagerSummary(BaseModel):
    """Brief profile information for designated reporting manager."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    full_name: str
    designation: str | None = None


class DirectReportSummary(BaseModel):
    """Brief profile information for a direct subordinate."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    full_name: str
    designation: str | None = None
    email: str | None = None


class UserSummaryResponse(BaseModel):
    """Summary record for employee directory and data table views."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID  # EmployeeProfile.id
    membership_id: uuid.UUID
    user_id: uuid.UUID
    employee_id: str
    full_name: str
    email: str
    designation: str | None = None
    department: str | None = None
    status: str
    employment_status: str
    roles: list[UserRoleSummary] = Field(default_factory=list)
    sections: list[UserSectionSummary] = Field(default_factory=list)
    reporting_manager: ManagerSummary | None = None
    security_status: str = "HEALTHY"
    last_login_at: datetime | None = None
    created_at: datetime


class UserListResponse(BaseModel):
    """Paginated collection of laboratory employees."""

    model_config = ConfigDict(from_attributes=True)

    users: list[UserSummaryResponse]
    total: int
    page: int
    limit: int


class UserDetailResponse(BaseModel):
    """Comprehensive employee profile with hierarchy, assignments, and audit metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID  # EmployeeProfile.id
    membership_id: uuid.UUID
    user_id: uuid.UUID
    employee_id: str
    full_name: str
    email: str
    mobile_number: str
    designation: str | None = None
    department: str | None = None
    joining_date: datetime | None = None
    employment_status: str
    status: str
    is_initial_admin: bool = False
    permission_version: int = 1
    roles: list[UserRoleSummary] = Field(default_factory=list)
    sections: list[UserSectionSummary] = Field(default_factory=list)
    reporting_manager: ManagerSummary | None = None
    direct_reports: list[DirectReportSummary] = Field(default_factory=list)
    profile_photo_url: str | None = None
    security_status: str = "HEALTHY"
    active_session_count: int = 0
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class UpdateUserRequest(BaseModel):
    """Payload to modify an employee's profile, hierarchy, and assigned capabilities."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        description="Full legal name of employee",
    )
    designation: str | None = Field(
        default=None,
        max_length=100,
        description="Professional title or designation",
    )
    department: str | None = Field(
        default=None,
        max_length=100,
        description="Department name",
    )
    mobile_number: str | None = Field(
        default=None,
        max_length=20,
        description="Contact telephone number",
    )
    employment_status: EmploymentStatus | None = Field(
        default=None,
        description="Employment classification",
    )
    reporting_manager_id: uuid.UUID | None = Field(
        default=None,
        description="ID of designated manager profile (pass null to unassign)",
    )
    clear_reporting_manager: bool = Field(
        default=False,
        description="Explicit flag to remove assigned reporting manager",
    )
    role_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Complete list of role IDs to associate with this employee",
    )
    section_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Complete list of section IDs to associate with this employee",
    )


class UserStatusChangeRequest(BaseModel):
    """Payload to change employee account status (suspension or deactivation)."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        default="Administrative status change by Lab Admin",
        min_length=3,
        max_length=500,
        description="Auditable justification for the operational status change",
    )


class UserStatusResponse(BaseModel):
    """Result of user status transition."""

    model_config = ConfigDict(from_attributes=True)

    membership_id: uuid.UUID
    user_id: uuid.UUID
    status: str
    previous_status: str
    message: str
