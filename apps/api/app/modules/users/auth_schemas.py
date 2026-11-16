"""Pydantic v2 schemas for Unified Multi-Tenant User Authentication and Session Management."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class UserLoginRequest(BaseModel):
    """Payload for user credentials login."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., max_length=255, description="Registered corporate or laboratory email")
    password: str = Field(..., min_length=1, max_length=128, description="Security password")
    membership_id: uuid.UUID | None = Field(
        default=None,
        description="Optional target laboratory membership ID if known",
    )

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class MembershipSummary(BaseModel):
    """Summary of a user's membership in a laboratory facility."""

    membership_id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str
    facility_slug: str
    role_name: str
    role_code: str
    designation: str | None = None
    department: str | None = None
    employee_id: str
    full_name: str
    status: str
    is_initial_admin: bool
    permission_version: int


class UserTokenResponse(BaseModel):
    """JWT Access and Refresh token package for an authenticated laboratory session."""

    access_token: str
    refresh_token: str
    token_type: str = "Bearer"  # noqa: S105
    expires_in: int = Field(default=900, description="Access token lifespan in seconds")
    membership: MembershipSummary


class MembershipSelectionResponse(BaseModel):
    """Returned when a user belongs to multiple facilities and must select a tenant."""

    requires_membership_selection: bool = True
    user_id: uuid.UUID
    email: str
    selection_token: str = Field(
        ...,
        description="Short-lived token authorizing membership selection without re-entering password",
    )
    memberships: list[MembershipSummary]


class SelectMembershipRequest(BaseModel):
    """Payload for completing multi-tenant login after selecting a laboratory facility."""

    model_config = ConfigDict(str_strip_whitespace=True)

    user_id: uuid.UUID
    membership_id: uuid.UUID
    selection_token: str


class SwitchMembershipRequest(BaseModel):
    """Payload for switching active laboratory workspace in an existing session."""

    model_config = ConfigDict(str_strip_whitespace=True)

    target_membership_id: uuid.UUID


class UserRefreshTokenRequest(BaseModel):
    """Payload for refreshing access token using an opaque refresh token."""

    model_config = ConfigDict(str_strip_whitespace=True)

    refresh_token: str = Field(..., min_length=1, description="Opaque refresh token")


class UserProfileResponse(BaseModel):
    """Detailed authenticated employee identity and active membership state."""

    user_id: uuid.UUID
    email: str
    membership: MembershipSummary
    roles: list[str] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class LogoutResponse(BaseModel):
    """Acknowledgement of terminated user session."""

    message: str = "Session successfully terminated."
