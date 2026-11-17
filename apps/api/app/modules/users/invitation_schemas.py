"""Pydantic v2 validation schemas for Laboratory Employee Invitations and Onboarding Lifecycle."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import is_valid_email, normalize_email
from app.modules.common.enums import EmploymentStatus


class CreateInvitationRequest(BaseModel):
    """Payload to invite a new employee to join a laboratory facility."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(
        ...,
        min_length=5,
        max_length=255,
        description="Official email address of the prospective employee",
    )

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        if not is_valid_email(v):
            raise ValueError("Invalid email format.")
        return normalize_email(v)

    full_name: str | None = Field(
        default=None,
        max_length=150,
        description="Prospective employee's full legal name",
    )
    designation: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        description="Designation (e.g. Senior Pathologist, Analytical Chemist, QA Lead)",
    )
    role_ids: list[uuid.UUID] = Field(
        ...,
        min_length=1,
        description="Initial role IDs to assign to the user upon joining",
    )
    section_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="Operational sections/departments to assign to the employee",
    )
    reporting_manager_id: uuid.UUID | None = Field(
        default=None,
        description="Employee profile ID of the designated reporting manager",
    )
    employment_status: EmploymentStatus = Field(
        default=EmploymentStatus.FULL_TIME,
        description="Employment classification (FULL_TIME, PART_TIME, CONTRACTOR, INTERN)",
    )
    personal_message: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional welcome note or onboarding instructions from the inviting administrator",
    )
    expires_in_hours: int | None = Field(
        default=None,
        ge=1,
        le=720,
        description="Custom TTL in hours (defaults to tenant security policy or 7 days / 168 hours)",
    )


class InvitationResponse(BaseModel):
    """Detailed summary of an onboarding invitation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    membership_id: uuid.UUID
    email: str
    status: str
    role_id: uuid.UUID | None = None
    role_name: str | None = None
    expires_at: datetime
    accepted_at: datetime | None = None
    invited_by_user_id: uuid.UUID | None = None
    invited_by_name: str | None = None
    personal_message: str | None = None
    invitation_metadata: dict[str, Any] | None = None
    raw_invitation_url: str | None = None
    created_at: datetime
    updated_at: datetime


class InvitationListResponse(BaseModel):
    """Paginated collection of laboratory invitations."""

    model_config = ConfigDict(from_attributes=True)

    invitations: list[InvitationResponse]
    total: int


class InspectInvitationResponse(BaseModel):
    """Publicly inspectable metadata for an invitation link before acceptance."""

    model_config = ConfigDict(from_attributes=True)

    invitation_id: uuid.UUID
    email: str
    laboratory_name: str
    designation: str | None = None
    role_names: list[str] = Field(default_factory=list)
    section_names: list[str] = Field(default_factory=list)
    personal_message: str | None = None
    expires_at: datetime
    is_existing_user: bool
    mfa_required: bool


class AcceptInvitationRequest(BaseModel):
    """Payload to redeem an invitation and activate laboratory membership."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(
        ...,
        min_length=10,
        max_length=200,
        description="Cryptographically secure raw invitation token string",
    )
    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        description="Full legal name of the employee (required for initial user registration)",
    )
    password: str | None = Field(
        default=None,
        min_length=12,
        max_length=128,
        description="Password meeting security policy (required if new user; ignored for existing user)",
    )
    totp_code: str | None = Field(
        default=None,
        description="Verification TOTP code if MFA is required for this role or facility",
    )


class AcceptInvitationResponse(BaseModel):
    """Result of successful invitation redemption and membership onboarding."""

    model_config = ConfigDict(from_attributes=True)

    membership_id: uuid.UUID
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    email: str
    full_name: str
    status: str
    is_new_user: bool
    access_token: str | None = None
    refresh_token: str | None = None
    mfa_setup_required: bool = False
    totp_secret_uri: str | None = None
