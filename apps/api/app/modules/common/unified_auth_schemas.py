"""Pydantic v2 schemas for Unified Gateway Authentication."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class UnifiedLoginRequest(BaseModel):
    """Payload for single unified login form."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(
        ..., max_length=255, description="Registered administrative or laboratory email"
    )
    password: str = Field(..., min_length=1, max_length=128, description="User password")

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class UnifiedLoginResponse(BaseModel):
    """Response returned by unified gateway authentication."""

    portal: Literal["super-admin", "lab", "customer"] = Field(
        ..., description="Resolved portal destination for the authenticated credentials"
    )
    mfa_required: bool = Field(
        default=False, description="Whether an MFA TOTP challenge step is required"
    )
    mfa_enrolled: bool = Field(
        default=True, description="Whether administrator has completed MFA enrollment"
    )
    mfa_token: str | None = Field(
        default=None, description="Temporary challenge token to submit with TOTP code"
    )
    access_token: str | None = Field(
        default=None, description="Direct JWT access token (for lab users)"
    )
    refresh_token: str | None = Field(
        default=None, description="Opaque refresh token string (for lab users)"
    )
    token_type: str = Field(default="Bearer", description="HTTP authorization scheme")
    expires_in: int = Field(default=900, description="Access token lifespan in seconds")
    user: dict[str, Any] | None = Field(
        default=None, description="Authenticated user identity summary"
    )
    laboratory_status: str | None = Field(
        default=None, description="Laboratory lifecycle status (ACTIVE, SUSPENDED, etc.)"
    )
    subscription_status: str | None = Field(
        default=None, description="Subscription status (ACTIVE, EXPIRED, etc.)"
    )
    is_active: bool | None = Field(
        default=None, description="Dual-state active flag for laboratory workspaces"
    )
    message: str | None = Field(default=None, description="User-facing status or guidance message")
