"""Pydantic v2 Schemas for Platform User and Role Management."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.email import normalize_email
from app.core.security.password import validate_password_strength


class PlatformRoleResponse(BaseModel):
    """Platform administrator role profile."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    # `code` mirrors `name` for frontend compatibility (PlatformRoleItem.code).
    code: str = ""
    description: str | None = None
    permissions: list[str]
    is_system: bool
    created_at: datetime

    @model_validator(mode="after")
    def populate_code(self) -> "PlatformRoleResponse":
        """Populate code from name when not explicitly set."""
        if not self.code:
            self.code = self.name
        return self


class PlatformUserCreateRequest(BaseModel):
    """Payload to create or invite a new platform administrator."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    full_name: str = Field(..., min_length=2, max_length=100, description="Full name")
    email: str = Field(..., description="Administrator email address")
    role_id: uuid.UUID = Field(..., description="Foreign key referencing platform_roles")
    phone: str | None = Field(
        default=None,
        description="Optional administrator contact number.",
    )
    password: str | None = Field(
        default=None,
        description="Initial password satisfying policy; if omitted, a secure temporary password is generated.",
    )

    @field_validator("email")
    @classmethod
    def validate_normalized_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("password")
    @classmethod
    def validate_password_strength_policy(cls, v: str | None) -> str | None:
        if v is not None:
            res = validate_password_strength(v)
            if not res.is_valid:
                raise ValueError(res.error_message or "Password does not satisfy security policy.")
        return v


class PlatformUserUpdateRequest(BaseModel):
    """Payload to update an existing platform administrator."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    full_name: str | None = Field(None, min_length=2, max_length=100)
    role_id: uuid.UUID | None = None
    is_active: bool | None = None


class PlatformUserResponse(BaseModel):
    """Public details of a platform administrator account."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    role_id: uuid.UUID
    role_name: str | None = None
    # `role` is an alias for role_name, included for frontend compatibility.
    role: str | None = None
    is_mfa_enabled: bool
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PlatformUserListResponse(BaseModel):
    """Paginated list response of platform administrators."""

    items: list[PlatformUserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
