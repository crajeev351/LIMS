"""Pydantic v2 schemas for Laboratory Authentication, Session Management, and Gating."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class LabLoginRequest(BaseModel):
    """Credentials payload for laboratory user authentication."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., max_length=255, description="Registered laboratory user login email")
    password: str = Field(..., min_length=1, max_length=128, description="User password")

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class LabUserSummary(BaseModel):
    """Public summary representation of an authenticated laboratory user."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="User unique identifier")
    email: str = Field(..., description="User login email")
    full_name: str = Field(..., description="Full legal name")
    role: str = Field(
        ..., description="User role code (e.g. LAB_ADMIN, TECHNICAL_MGR, JUNIOR_TECH)"
    )
    role_name: str | None = Field(None, description="Human-readable role title")
    designation: str | None = Field(None, description="Job title / designation")
    mobile_number: str | None = Field(None, description="Mobile contact number")
    tenant_id: uuid.UUID = Field(..., description="Tenant ID bound to user")
    laboratory_id: uuid.UUID = Field(..., description="Parent laboratory ID")
    is_initial_admin: bool = Field(
        False, description="Whether user was the initial activation admin"
    )
    permissions: list[str] = Field(
        default_factory=list,
        description="Effective flattened permissions in 'module:action' format",
    )


class LabLoginResponse(BaseModel):
    """Response payload returned upon laboratory authentication."""

    access_token: str | None = Field(
        None, description="JWT access token (aud: imperium:lab). None if MFA required"
    )
    refresh_token: str | None = Field(
        None, description="Opaque refresh token string. None if MFA required"
    )
    token_type: str = Field(default="Bearer", description="HTTP authorization scheme")
    expires_in: int = Field(default=900, description="Access token lifespan in seconds")
    user: LabUserSummary = Field(..., description="Authenticated user summary")
    laboratory_status: str = Field(
        ..., description="Laboratory lifecycle status (ACTIVE, SUSPENDED, etc.)"
    )
    subscription_status: str = Field(..., description="Subscription status (ACTIVE, EXPIRED, etc.)")
    is_active: bool = Field(
        ...,
        description="Dual-state active flag: True strictly if both lab and subscription are ACTIVE",
    )
    mfa_required: bool = Field(
        default=False, description="Whether an MFA TOTP challenge must be solved"
    )
    mfa_challenge_token: str | None = Field(
        None, description="Temporary single-use token to submit with TOTP code"
    )


class LabRefreshTokenRequest(BaseModel):
    """Payload to refresh an expired access token using an unrevoked refresh token."""

    model_config = ConfigDict(str_strip_whitespace=True)

    refresh_token: str = Field(..., min_length=32, description="Opaque refresh token")


class LabRefreshTokenResponse(BaseModel):
    """Refreshed token pair with rotated refresh token."""

    access_token: str = Field(..., description="Newly issued JWT access token")
    refresh_token: str = Field(..., description="Newly rotated single-use refresh token")
    token_type: str = Field(default="Bearer", description="HTTP authorization scheme")
    expires_in: int = Field(..., description="Access token lifespan in seconds")


class LabLogoutRequest(BaseModel):
    """Optional payload for logout specifying a refresh token to revoke."""

    model_config = ConfigDict(str_strip_whitespace=True)

    refresh_token: str | None = Field(None, description="Refresh token to revoke explicitly")


class LabLogoutResponse(BaseModel):
    """Confirmation of successful session termination."""

    message: str = Field(
        default="Successfully logged out.",
        description="Logout confirmation message",
    )


class LabForgotPasswordRequest(BaseModel):
    """Request payload to initiate a password reset verification flow."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., max_length=255, description="Registered account email address")

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class LabForgotPasswordResponse(BaseModel):
    """Generic anti-enumeration response for password reset requests."""

    message: str = Field(
        default="If the email is registered, password reset instructions have been sent.",
        description="Generic user-facing status message",
    )


class LabResetPasswordRequest(BaseModel):
    """Payload submitting OTP and establishing a new account password."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., max_length=255, description="Account email address")
    otp_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        description="6-digit verification code sent via email",
    )
    new_password: str = Field(
        ...,
        min_length=12,
        max_length=128,
        description="New password meeting platform strength criteria",
    )

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class LabResetPasswordResponse(BaseModel):
    """Confirmation of password update."""

    message: str = Field(
        default="Password reset successfully. You may now log in with your new password.",
        description="Confirmation message",
    )


class LabMfaVerifyRequest(BaseModel):
    """Payload to complete an MFA challenge for lab login."""

    model_config = ConfigDict(str_strip_whitespace=True)

    mfa_challenge_token: str = Field(
        ..., description="Temporary challenge token issued during initial login"
    )
    totp_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        description="6-digit TOTP authenticator code",
    )


class LabLaboratorySummary(BaseModel):
    """Laboratory profile metadata for the authenticated tenant context."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Laboratory UUID")
    name: str = Field(..., description="Laboratory trade name")
    legal_name: str = Field(..., description="Official entity legal name")
    official_email: str = Field(..., description="Official laboratory email")
    status: str = Field(..., description="Laboratory lifecycle status")
    city: str = Field(..., description="City")
    state: str = Field(..., description="State")
    pincode: str = Field(..., description="Postal code")
    country: str = Field(..., description="Country")


class LabTenantSummary(BaseModel):
    """Tenant isolation metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Tenant UUID")
    slug: str = Field(..., description="Tenant unique slug")
    is_active: bool = Field(..., description="Tenant activation status flag")


class LabSubscriptionSummary(BaseModel):
    """Subscription validity details for the authenticated tenant."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(None, description="Active subscription UUID")
    status: str = Field(..., description="Subscription lifecycle state")
    plan_name: str | None = Field(None, description="Subscribed plan name")
    start_date: datetime | None = Field(None, description="Start date (UTC)")
    end_date: datetime | None = Field(None, description="End date (UTC)")
    is_active: bool = Field(..., description="Whether subscription is currently active")


class LabMeResponse(BaseModel):
    """Protected placeholder response proving successful tenant gating and RLS."""

    user: LabUserSummary = Field(..., description="Authenticated user profile")
    laboratory: LabLaboratorySummary = Field(..., description="Laboratory organization profile")
    tenant: LabTenantSummary = Field(..., description="Tenant boundary metadata")
    subscription: LabSubscriptionSummary = Field(..., description="Subscription status details")
