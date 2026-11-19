"""Pydantic v2 validation schemas for Sessions, Security Policy, Access Audit, and Activity Logs."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class UserSessionResponse(BaseModel):
    """Detailed metadata for an active or historical employee device session."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    membership_id: uuid.UUID
    user_id: uuid.UUID
    ip_address: str | None = None
    user_agent: str | None = None
    device_info: str | None = None
    is_active: bool
    is_current: bool = False
    last_activity_at: datetime
    expires_at: datetime
    created_at: datetime


class SessionListResponse(BaseModel):
    """Paginated collection of employee device sessions."""

    model_config = ConfigDict(from_attributes=True)

    sessions: list[UserSessionResponse]
    total: int


class RevokeSessionsRequest(BaseModel):
    """Payload to revoke active employee sessions."""

    model_config = ConfigDict(extra="ignore")

    keep_current: bool = Field(
        default=False,
        description="If true, leaves the requesting actor's current session active",
    )
    keep_current_session: bool | None = Field(
        default=None,
        description="Alias for keep_current",
    )

    def resolve_keep_current(self) -> bool:
        if self.keep_current_session is not None:
            return self.keep_current_session
        return self.keep_current


class RevokeSessionsResponse(BaseModel):
    """Result summary of session revocation."""

    model_config = ConfigDict(from_attributes=True)

    revoked_count: int
    message: str


class SecurityPolicyResponse(BaseModel):
    """Laboratory security and governance policy configuration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = None
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    mfa_enforced: bool = False
    mfa_enforced_roles: list[str] = Field(default_factory=lambda: ["LAB_ADMIN"])
    approval_required_for_new_users: bool = True
    invitation_ttl_hours: int = 24
    max_active_sessions_per_user: int = 5
    session_idle_timeout_minutes: int = 0
    updated_at: datetime | None = None


class UpdateSecurityPolicyRequest(BaseModel):
    """Payload to update laboratory security and governance policy."""

    model_config = ConfigDict(extra="forbid")

    mfa_enforced: bool | None = Field(
        default=None,
        description="Enforce mandatory two-factor authentication for all employees",
    )
    mfa_enforced_roles: list[str] | None = Field(
        default=None,
        description="Array of role codes requiring mandatory MFA",
    )
    approval_required_for_new_users: bool | None = Field(
        default=None,
        description="Require administrator approval before invited employees become ACTIVE",
    )
    invitation_ttl_hours: int | None = Field(
        default=None,
        ge=1,
        le=720,
        description="Token lifetime in hours for employee invitations (1 to 720 hours / 30 days)",
    )
    max_active_sessions_per_user: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="Maximum concurrent active browser sessions per employee",
    )
    session_idle_timeout_minutes: int | None = Field(
        default=None,
        ge=0,
        le=1440,
        description="Inactivity timeout in minutes before requiring re-authentication (0 = never)",
    )


class AccessAuditLogResponse(BaseModel):
    """Immutable audit record tracking administrative and security modifications."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    actor_name: str
    target_membership_id: uuid.UUID | None = None
    target_user_name: str
    event_type: str
    details: dict[str, Any] | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    created_at: datetime


class AccessAuditLogListResponse(BaseModel):
    """Paginated collection of access audit events."""

    model_config = ConfigDict(from_attributes=True)

    logs: list[AccessAuditLogResponse]
    total: int
    page: int
    limit: int


class UserActivityLogResponse(BaseModel):
    """Operational event record tracking user actions across LIMS modules."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    membership_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    actor_name: str
    actor_employee_id: str | None = None
    module: str
    action: str
    entity_type: str
    entity_id: str
    details: dict[str, Any] | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    created_at: datetime


class UserActivityLogListResponse(BaseModel):
    """Paginated collection of operational user activity entries."""

    model_config = ConfigDict(from_attributes=True)

    logs: list[UserActivityLogResponse]
    total: int
    page: int
    limit: int
