"""Pydantic v2 Schemas for Customer Portal Invitations, Activation, and Client Workspace."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.email import is_valid_email, normalize_email


# =========================================================================
# 1. Lab Admin Portal Access Management Schemas
# =========================================================================
class CustomerPortalInviteRequest(BaseModel):
    """Payload dispatched by Lab Admin to send a secure login/password-setup link to a customer."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    contact_name: str | None = Field(default=None, max_length=255)
    personal_message: str | None = Field(default=None, max_length=1000)
    expires_in_hours: int = Field(default=72, ge=1, le=720)
    invitation_type: Literal["ONBOARDING", "PASSWORD_RESET"] = Field(default="ONBOARDING")

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, v: str) -> str:
        if not is_valid_email(v):
            raise ValueError("Please provide a valid email address.")
        return normalize_email(v)


class CustomerPortalStatusUpdateRequest(BaseModel):
    """Optional justification when suspending, reactivating, or revoking customer portal login."""

    reason: str | None = Field(default=None, max_length=500)


class CustomerPortalInvitationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    invitation_type: str
    status: str
    expires_at: datetime
    accepted_at: datetime | None = None
    personal_message: str | None = None
    created_at: datetime


class CustomerPortalAccountSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    email: str
    contact_name: str
    status: str
    is_active: bool
    activated_at: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    latest_invitation: CustomerPortalInvitationSummary | None = None


class CustomerPortalAccessStateResponse(BaseModel):
    """Full portal access overview shown to Lab Admin inside Customer Directory."""

    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    suggested_email: str | None = None
    suggested_contact_name: str | None = None
    accounts: list[CustomerPortalAccountSummary] = Field(default_factory=list)


class CustomerPortalInviteResponse(BaseModel):
    """Returned to Lab Admin upon dispatching a customer login setup link."""

    invitation_id: uuid.UUID
    portal_account_id: uuid.UUID
    customer_id: uuid.UUID
    email: str
    contact_name: str
    invitation_type: str
    status: str
    expires_at: datetime
    activation_url: str
    email_sent: bool
    email_error: str | None = None


# =========================================================================
# 2. Public Onboarding & Password Setup Schemas
# =========================================================================
class InspectCustomerInviteResponse(BaseModel):
    invitation_id: uuid.UUID
    email: str
    contact_name: str
    customer_name: str
    customer_code: str
    laboratory_name: str
    invitation_type: str
    personal_message: str | None = None
    expires_at: datetime


class AcceptCustomerInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=10, max_length=500)
    contact_name: str | None = Field(default=None, max_length=255)
    password: str = Field(..., min_length=12, max_length=128)


# =========================================================================
# 3. Customer Portal Authentication & Workspace Schemas
# =========================================================================
class CustomerPortalLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, v: str) -> str:
        return normalize_email(v)


class CustomerPortalRefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class CustomerPortalLogoutRequest(BaseModel):
    refresh_token: str | None = None


class CustomerPortalUserIdentity(BaseModel):
    id: uuid.UUID
    email: str
    contact_name: str
    role: str = "CUSTOMER"
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    organization_name: str | None = None
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    laboratory_name: str


class CustomerTokenResponse(BaseModel):
    portal: Literal["customer"] = "customer"
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"  # noqa: S105
    expires_in: int = 900
    user: CustomerPortalUserIdentity


class CustomerConsignmentTestItem(BaseModel):
    test_record_id: uuid.UUID | None = None
    test_id_number: str | None = None
    test_name: str
    sample_number: str
    status: str


class CustomerConsignmentSummary(BaseModel):
    inward_id: uuid.UUID
    inward_number: str
    received_date: datetime
    status: str
    delivery_mode: str
    customer_ref_number: str | None = None
    total_items_count: int
    total_samples_count: int
    materials_summary: str
    tests: list[CustomerConsignmentTestItem] = Field(default_factory=list)


class CustomerPortalMetrics(BaseModel):
    total_consignments: int = 0
    total_samples: int = 0
    tests_in_progress: int = 0
    tests_completed: int = 0


class CustomerPortalOverviewResponse(BaseModel):
    user: CustomerPortalUserIdentity
    metrics: CustomerPortalMetrics
    consignments: list[CustomerConsignmentSummary] = Field(default_factory=list)
