"""Pydantic schemas for the single-use laboratory activation workflow."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class ValidateLicenseRequest(BaseModel):
    """Initial validation request submitting registered email and 16-digit license key."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., max_length=255, description="Registered administrator email address")
    license_key: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="16-digit license activation key (with or without formatting spaces)",
    )

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, v: str) -> str:
        return normalize_email(v)


class ValidateLicenseResponse(BaseModel):
    """Successful license validation response issuing a short-lived activation session token."""

    activation_token: str = Field(
        ..., description="Short-lived, single-use activation session token"
    )
    laboratory_name: str = Field(..., description="Identified laboratory name")
    registered_email: str = Field(..., description="Canonical registered administrator email")
    expires_in_seconds: int = Field(default=900, description="Session validity duration in seconds")
    message: str = Field(
        default="License key validated successfully. Please proceed with email verification.",
        description="Status message",
    )


class SendOtpRequest(BaseModel):
    """Request to dispatch a one-time verification code to the registered email."""

    model_config = ConfigDict(str_strip_whitespace=True)

    activation_token: str = Field(..., description="Active activation session token")


class SendOtpResponse(BaseModel):
    """Response confirming dispatch of verification code."""

    challenge_id: str = Field(..., description="Identifier of the issued OTP challenge")
    expires_in_seconds: int = Field(default=600, description="Code validity duration in seconds")
    message: str = Field(
        default="Verification code has been sent to your registered email address.",
        description="Delivery confirmation status",
    )


class VerifyOtpRequest(BaseModel):
    """Request to verify the 6-digit OTP code."""

    model_config = ConfigDict(str_strip_whitespace=True)

    activation_token: str = Field(..., description="Active activation session token")
    otp_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        description="6-digit verification code sent to registered email",
    )


class VerifyOtpResponse(BaseModel):
    """Response confirming successful verification of email ownership."""

    verified: bool = Field(default=True, description="Verification success flag")
    message: str = Field(
        default="Email ownership verified successfully. You may now establish your password.",
        description="Confirmation message",
    )


class CompleteActivationRequest(BaseModel):
    """Final activation request establishing credentials and redeeming the license."""

    model_config = ConfigDict(str_strip_whitespace=True)

    activation_token: str = Field(
        ..., description="Active activation session token with verified OTP"
    )
    password: str = Field(
        ...,
        min_length=12,
        max_length=128,
        description="Strong password meeting complexity policy",
    )
    confirm_password: str = Field(
        ...,
        min_length=12,
        max_length=128,
        description="Matching confirmation password",
    )
    full_name: str | None = Field(
        default=None,
        max_length=100,
        description="Optional administrator display name; defaults to onboarding contact name",
    )
    mobile_number: str | None = Field(
        default=None,
        max_length=20,
        description="Optional contact mobile number",
    )


class CompleteActivationResponse(BaseModel):
    """Successful activation response confirming tenant initialization and license redemption."""

    message: str = Field(
        default="Laboratory activation completed successfully.",
        description="Success confirmation message",
    )
    laboratory_id: str = Field(..., description="Activated laboratory UUID")
    lab_user_id: str = Field(..., description="Created primary administrator user UUID")
    redirect_url: str = Field(
        default="/lab/login",
        description="Suggested laboratory login URL",
    )
