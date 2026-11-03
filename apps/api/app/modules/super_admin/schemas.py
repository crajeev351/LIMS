"""Pydantic schemas for Super Admin authentication and session management."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class SuperAdminLoginRequest(BaseModel):
    """Credentials submitted for initial Super Admin authentication step."""

    email: str = Field(
        ..., min_length=3, max_length=255, description="Platform administrator email address"
    )
    password: str = Field(..., min_length=1, max_length=128, description="Plaintext password")

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, v: str) -> str:
        """Validates format and canonicalizes to lowercase trimmed address."""
        return normalize_email(v)


class LoginResponse(BaseModel):
    """Response returned upon successful email and password validation requiring MFA."""

    mfa_required: bool = True
    mfa_enrolled: bool = Field(
        ..., description="Whether the administrator has already enrolled in MFA"
    )
    mfa_token: str = Field(..., description="Short-lived scoped challenge token for MFA completion")
    message: str


class MfaEnrollRequest(BaseModel):
    """Optional payload when enrolling MFA (token can also be passed via Authorization header)."""

    mfa_token: str | None = Field(default=None, description="MFA enrollment scope token")


class MfaEnrollResponse(BaseModel):
    """Provisioning secret and backup codes returned during mandatory initial MFA enrollment."""

    secret: str = Field(..., description="Base32 TOTP secret key for authenticator apps")
    provisioning_uri: str = Field(..., description="otpauth:// URI for QR code rendering")
    recovery_codes: list[str] = Field(..., description="10 single-use formatted recovery codes")
    message: str = (
        "Scan QR code or enter secret into authenticator, then call /mfa/verify to activate."
    )


class MfaVerifyRequest(BaseModel):
    """Submission of TOTP verification code or backup recovery code."""

    mfa_token: str = Field(..., description="Short-lived MFA challenge or enrollment token")
    code: str = Field(
        ..., min_length=6, max_length=32, description="6-digit TOTP code or recovery code"
    )


class AdminProfileResponse(BaseModel):
    """Safe public representation of authenticated Super Admin identity."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    permissions: list[str] = Field(default_factory=list)


class AuthSuccessResponse(BaseModel):
    """Authenticated response containing portal-scoped access and refresh tokens."""

    access_token: str = Field(..., description="Signed JWT with imperium:super-admin audience")
    token_type: str = "Bearer"  # noqa: S105
    expires_in: int = Field(..., description="Access token expiration window in seconds")
    refresh_token: str = Field(..., description="Opaque 512-bit refresh token")
    admin: AdminProfileResponse


class RefreshTokenRequest(BaseModel):
    """Opaque refresh token payload submitted for family rotation."""

    refresh_token: str = Field(..., min_length=32, description="Active opaque refresh token")


class LogoutRequest(BaseModel):
    """Optional payload for logout; active session can also be identified from Bearer token."""

    refresh_token: str | None = Field(
        default=None, description="Optional refresh token to revoke explicitly"
    )


class SessionItem(BaseModel):
    """Metadata representing an active or recent administrative session."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    ip_address: str | None = None
    user_agent: str | None = None
    is_current: bool = False


class SessionListResponse(BaseModel):
    """List of active administrative sessions for the current administrator."""

    sessions: list[SessionItem]
    total: int


class MessageResponse(BaseModel):
    """Standard operation acknowledgement message."""

    message: str
