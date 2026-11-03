"""Pydantic v2 Schemas for Controlled Laboratory Administrator Identity Recovery."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import normalize_email


class IdentityRecoveryInitiateRequest(BaseModel):
    """Payload to initiate controlled identity recovery for a laboratory administrator."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    new_email: str = Field(
        ...,
        description="Verified new email address for the laboratory administrator",
    )
    reason: str = Field(
        ...,
        min_length=10,
        max_length=500,
        description="Auditable business justification for replacing registered identity",
    )
    confirmation_password: str | None = Field(
        default=None,
        description="Initiating Super Admin password for secondary confirmation",
    )
    confirmation_mfa_code: str | None = Field(
        default=None,
        min_length=6,
        max_length=8,
        description="Initiating Super Admin TOTP MFA code for secondary confirmation",
    )

    @field_validator("new_email")
    @classmethod
    def validate_normalized_email(cls, v: str) -> str:
        return normalize_email(v)


class IdentityRecoveryInitiateResponse(BaseModel):
    """Response confirming issuance of identity verification challenge."""

    message: str
    laboratory_id: uuid.UUID
    new_email: str
    expires_in_seconds: int


class IdentityRecoveryCompleteRequest(BaseModel):
    """Payload to complete identity recovery with OTP and mandatory second-person authorization."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    otp_code: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
        description="6-digit verification code delivered to the new email address",
    )
    second_person_admin_email: str = Field(
        ...,
        description="Email of a distinct, active Super Admin providing secondary authorization",
    )
    second_person_password: str = Field(
        ...,
        min_length=1,
        description="Password credential of the second-person authorizing Super Admin",
    )
    confirmation_password: str | None = Field(
        default=None,
        description="Initiating Super Admin password for secondary confirmation",
    )
    confirmation_mfa_code: str | None = Field(
        default=None,
        min_length=6,
        max_length=8,
        description="Initiating Super Admin TOTP MFA code for secondary confirmation",
    )

    @field_validator("second_person_admin_email")
    @classmethod
    def validate_second_person_email(cls, v: str) -> str:
        return normalize_email(v)


class IdentityRecoveryCompleteResponse(BaseModel):
    """Response confirming successful identity transfer and credential invalidation."""

    message: str
    laboratory_id: uuid.UUID
    previous_email: str
    new_email: str
    completed_at: datetime
