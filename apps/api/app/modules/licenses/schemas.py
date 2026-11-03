"""Pydantic 2 Schemas for License Issuance, Lifecycle Management, and Lookups."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class IssueLicenseRequest(BaseModel):
    """Payload for issuing a single-use license activation key."""

    display_raw_key: bool = Field(
        default=False,
        description="Optionally display raw key once in response if authorized and server-enabled.",
    )
    send_email: bool = Field(
        default=True,
        description="Whether to queue activation email to the laboratory's registered administrator email.",
    )
    custom_expires_at: datetime | None = Field(
        default=None,
        description="Optional activation deadline override.",
    )


class ResendActivationRequest(BaseModel):
    """Payload for resending activation instructions (revokes old unredeemed key and issues fresh key)."""

    display_raw_key: bool = Field(
        default=False,
        description="Optionally display raw key once in response if authorized and server-enabled.",
    )
    reason: str | None = Field(
        default=None,
        max_length=255,
        description="Administrative justification for resending activation key.",
    )


class RevokeLicenseRequest(BaseModel):
    """Payload for administrative revocation of an unredeemed license key."""

    confirm: bool = Field(
        ...,
        description="Must be explicitly True to confirm revocation of the key.",
    )
    reason: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Required reason for revoking the license key.",
    )


class IssueLicenseResponse(BaseModel):
    """Response containing license issuance status and metadata."""

    license_id: uuid.UUID
    laboratory_id: uuid.UUID
    tenant_id: uuid.UUID
    subscription_id: uuid.UUID
    registered_email: str
    status: str
    issued_at: datetime
    expires_at: datetime
    raw_key: str | None = Field(
        default=None,
        description="Plaintext 16-digit key (only returned once if explicitly allowed and requested; never retrievable again).",
    )
    formatted_key: str | None = Field(
        default=None,
        description="Formatted key (XXXX XXXX XXXX XXXX) if raw_key display is permitted.",
    )
    email_queued: bool
    message: str


class LicenseSummaryResponse(BaseModel):
    """Public summary metadata for an issued license key (strictly zero-knowledge verifier)."""

    id: uuid.UUID
    laboratory_id: uuid.UUID
    tenant_id: uuid.UUID
    subscription_id: uuid.UUID
    registered_email: str
    status: str
    issued_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LicenseListResponse(BaseModel):
    """Paginated list of licenses."""

    items: list[LicenseSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
