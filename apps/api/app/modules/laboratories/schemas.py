"""Pydantic 2 Request and Response Schemas for Laboratory & Tenant Management.

Validates:
- Laboratory corporate profile (GST, PAN, Contact, Pincode, Address).
- Primary laboratory administrator activation identity.
- Subscription terms and server-side Decimal billing calculations.
- Search, pagination, and lookup filters.
"""

import re
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.common.email import normalize_email
from app.modules.common.enums import PaymentMethod, PaymentStatus
from app.modules.licenses.schemas import LicenseSummaryResponse

# ------------------------------------------------------------------------------
# Regex Patterns for Indian Regulatory & Geographic Identifiers
# ------------------------------------------------------------------------------
# India PAN: 5 uppercase letters, 4 digits, 1 uppercase letter
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")

# India GSTIN: 2-digit state code, 10-char PAN, 1 entity code, 'Z', 1 checksum digit
GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")

# Indian Postal Code: 6 digits starting with 1-9
PINCODE_REGEX = re.compile(r"^[1-9][0-9]{5}$")

# Clean phone normalization pattern
PHONE_CLEAN_REGEX = re.compile(r"[\s\-\(\)\.]+")


def _normalize_phone(phone: str) -> str:
    """Normalizes phone numbers, stripping formatting artifacts."""
    cleaned = PHONE_CLEAN_REGEX.sub("", phone.strip())
    # Strip leading +91 or 0091 if present for Indian numbers
    if cleaned.startswith("+91"):
        cleaned = cleaned[3:]
    elif cleaned.startswith("0091"):
        cleaned = cleaned[4:]
    elif cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = cleaned[1:]
    return cleaned


def _validate_phone_number(cleaned: str) -> None:
    """Validates phone number length and structure."""
    if not (7 <= len(cleaned) <= 15 and cleaned.isdigit()):
        raise ValueError("Invalid phone number format. Must contain 7 to 15 digits.")


# ------------------------------------------------------------------------------
# Financial Calculation Model
# ------------------------------------------------------------------------------
class PricingBreakdown(BaseModel):
    """Server-side deterministic pricing breakdown computed with Decimal."""

    base_amount: Decimal
    discount_amount: Decimal
    subtotal_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    gst_rate_percent: Decimal


def compute_subscription_pricing(
    base_price_monthly: Decimal,
    duration_months: int | None,
    default_discount_percent: Decimal,
    override_base_amount: Decimal | None = None,
    override_discount_amount: Decimal | None = None,
    override_discount_percent: Decimal | None = None,
    gst_rate_percent: Decimal = Decimal("18.00"),
) -> PricingBreakdown:
    """Computes exact billing amounts strictly server-side using Decimal.

    Rules:
    - Base amount is either explicitly provided or derived from (monthly_price * months).
    - Discount is computed from percent or explicit fixed amount.
    - GST is calculated on (base_amount - discount_amount).
    - All intermediate and final figures are quantized to 2 decimal places with ROUND_HALF_UP.
    """
    two_places = Decimal("0.01")

    # 1. Base Amount
    if override_base_amount is not None:
        base_amt = override_base_amount.quantize(two_places, rounding=ROUND_HALF_UP)
    elif duration_months is not None and duration_months > 0:
        base_amt = (base_price_monthly * Decimal(duration_months)).quantize(
            two_places, rounding=ROUND_HALF_UP
        )
    else:
        base_amt = base_price_monthly.quantize(two_places, rounding=ROUND_HALF_UP)

    # 2. Discount Amount
    if override_discount_amount is not None:
        discount_amt = min(base_amt, override_discount_amount).quantize(
            two_places, rounding=ROUND_HALF_UP
        )
    elif override_discount_percent is not None:
        discount_amt = (base_amt * (override_discount_percent / Decimal("100.00"))).quantize(
            two_places, rounding=ROUND_HALF_UP
        )
    else:
        discount_amt = (base_amt * (default_discount_percent / Decimal("100.00"))).quantize(
            two_places, rounding=ROUND_HALF_UP
        )

    discount_amt = min(base_amt, discount_amt)

    # 3. Subtotal
    subtotal_amt = (base_amt - discount_amt).quantize(two_places, rounding=ROUND_HALF_UP)

    # 4. GST Tax
    tax_amt = (subtotal_amt * (gst_rate_percent / Decimal("100.00"))).quantize(
        two_places, rounding=ROUND_HALF_UP
    )

    # 5. Net Total
    total_amt = (subtotal_amt + tax_amt).quantize(two_places, rounding=ROUND_HALF_UP)

    return PricingBreakdown(
        base_amount=base_amt,
        discount_amount=discount_amt,
        subtotal_amount=subtotal_amt,
        tax_amount=tax_amt,
        total_amount=total_amt,
        gst_rate_percent=gst_rate_percent.quantize(two_places, rounding=ROUND_HALF_UP),
    )


# ------------------------------------------------------------------------------
# Request Schemas
# ------------------------------------------------------------------------------
class LaboratoryCreateRequest(BaseModel):
    """Payload for onboarding a new laboratory customer (Spec sections 3.1–3.3)."""

    # Section 3.1 Laboratory Information
    name: str = Field(
        ..., min_length=2, max_length=150, description="Operating laboratory trade name"
    )
    legal_name: str = Field(
        ..., min_length=2, max_length=200, description="Official registered entity name"
    )
    lab_type_id: uuid.UUID = Field(..., description="Foreign key to laboratory category")
    gst_number: str | None = Field(None, description="India GSTIN (15 characters)")
    pan_number: str | None = Field(None, description="India PAN (10 characters)")
    contact_number: str = Field(..., description="Primary laboratory telephone/mobile contact")
    official_email: str = Field(..., description="Official corporate email address")
    website: str | None = Field(None, max_length=255, description="Laboratory official website URL")
    address_line1: str = Field(
        ..., min_length=3, max_length=255, description="Street address line 1"
    )
    address_line2: str | None = Field(
        None, max_length=255, description="Street address line 2 / landmark"
    )
    city: str = Field(..., min_length=2, max_length=100, description="City / municipality")
    state: str = Field(..., min_length=2, max_length=100, description="State / Province")
    pincode: str = Field(..., description="Postal PIN code")
    country: str = Field(default="India", max_length=100, description="Country of registration")

    # Section 3.2 Primary Lab Admin Details
    admin_name: str = Field(
        ..., min_length=2, max_length=100, description="Primary administrator full legal name"
    )
    admin_designation: str | None = Field(
        None, max_length=100, description="Designation or job title"
    )
    admin_email: str = Field(..., description="Registered activation email for initial admin")
    admin_phone: str = Field(..., description="Primary administrator mobile number")

    # Section 3.3 Subscription and License Details
    plan_id: uuid.UUID = Field(..., description="Selected SaaS subscription plan")
    duration_option_id: uuid.UUID = Field(..., description="Billing commitment duration option")
    custom_duration_days: int | None = Field(
        None, ge=1, le=3650, description="Custom duration in days"
    )
    base_amount: Decimal | None = Field(
        None, ge=Decimal("0.00"), description="Optional base price override"
    )
    discount_amount: Decimal | None = Field(
        None, ge=Decimal("0.00"), description="Optional fixed discount amount"
    )
    discount_percent: Decimal | None = Field(
        None, ge=Decimal("0.00"), le=Decimal("100.00"), description="Optional discount percent"
    )
    gst_rate_percent: Decimal = Field(
        default=Decimal("18.00"),
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        description="GST rate percentage",
    )
    payment_status: PaymentStatus = Field(
        default=PaymentStatus.PENDING, description="Initial payment settlement status"
    )
    payment_method: PaymentMethod | None = Field(None, description="Payment channel")
    payment_reference: str | None = Field(
        None, max_length=100, description="External transaction reference (UTR/cheque)"
    )
    payment_date: datetime | None = Field(None, description="Payment realization timestamp")
    activation_deadline: datetime | None = Field(
        None, description="Activation key redemption cutoff timestamp"
    )
    internal_notes: str | None = Field(
        None, max_length=1000, description="Confidential Super Admin notes"
    )

    @field_validator("name", "legal_name", "city", "state", "admin_name", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("official_email", "admin_email")
    @classmethod
    def validate_and_normalize_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("contact_number", "admin_phone")
    @classmethod
    def validate_and_clean_phone(cls, v: str) -> str:
        cleaned = _normalize_phone(v)
        _validate_phone_number(cleaned)
        return cleaned

    @field_validator("gst_number")
    @classmethod
    def validate_gst(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = v.strip().upper()
        if not GSTIN_REGEX.match(cleaned):
            raise ValueError(
                "Invalid GSTIN format. Expected 15 alphanumeric characters (e.g. 29ABCDE1234F1Z5)."
            )
        return cleaned

    @field_validator("pan_number")
    @classmethod
    def validate_pan(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = v.strip().upper()
        if not PAN_REGEX.match(cleaned):
            raise ValueError(
                "Invalid PAN format. Expected 10 alphanumeric characters (e.g. ABCDE1234F)."
            )
        return cleaned

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, v: str) -> str:
        cleaned = v.strip()
        if not PINCODE_REGEX.match(cleaned):
            raise ValueError("Invalid Indian pincode format. Expected 6 digits (e.g. 560001).")
        return cleaned

    @model_validator(mode="after")
    def correlate_pan_and_gst(self) -> "LaboratoryCreateRequest":
        """Infers PAN from GSTIN if PAN was omitted."""
        if self.gst_number and not self.pan_number:
            self.pan_number = self.gst_number[2:12]
        return self


class LaboratoryUpdateRequest(BaseModel):
    """Payload for updating an existing laboratory profile (PATCH)."""

    name: str | None = Field(None, min_length=2, max_length=150)
    legal_name: str | None = Field(None, min_length=2, max_length=200)
    lab_type_id: uuid.UUID | None = None
    gst_number: str | None = None
    pan_number: str | None = None
    contact_number: str | None = None
    official_email: str | None = None
    website: str | None = None
    address_line1: str | None = Field(None, min_length=3, max_length=255)
    address_line2: str | None = Field(None, max_length=255)
    city: str | None = Field(None, min_length=2, max_length=100)
    state: str | None = Field(None, min_length=2, max_length=100)
    pincode: str | None = None
    country: str | None = Field(None, max_length=100)
    internal_notes: str | None = Field(None, max_length=1000)

    # Primary Contact fields update
    admin_name: str | None = Field(None, min_length=2, max_length=100)
    admin_designation: str | None = Field(None, max_length=100)
    admin_phone: str | None = None

    @field_validator("name", "legal_name", "city", "state", "admin_name", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("official_email")
    @classmethod
    def validate_official_email(cls, v: str | None) -> str | None:
        return normalize_email(v) if v else None

    @field_validator("contact_number", "admin_phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = _normalize_phone(v)
        _validate_phone_number(cleaned)
        return cleaned

    @field_validator("gst_number")
    @classmethod
    def validate_gst(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = v.strip().upper()
        if not GSTIN_REGEX.match(cleaned):
            raise ValueError("Invalid GSTIN format.")
        return cleaned

    @field_validator("pan_number")
    @classmethod
    def validate_pan(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = v.strip().upper()
        if not PAN_REGEX.match(cleaned):
            raise ValueError("Invalid PAN format.")
        return cleaned

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, v: str | None) -> str | None:
        if not v:
            return None
        cleaned = v.strip()
        if not PINCODE_REGEX.match(cleaned):
            raise ValueError("Invalid Indian pincode format.")
        return cleaned


class LaboratoryTypeCreateRequest(BaseModel):
    """Payload for creating a new laboratory classification category."""

    code: str = Field(
        ..., min_length=2, max_length=50, description="Machine code (e.g. MOLECULAR_GENETICS)"
    )
    name: str = Field(..., min_length=2, max_length=100, description="Display name")
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)

    @field_validator("code")
    @classmethod
    def sanitize_code(cls, v: str) -> str:
        return re.sub(r"[^A-Z0-9_]+", "", v.strip().upper())


# ------------------------------------------------------------------------------
# Response Schemas
# ------------------------------------------------------------------------------
class LaboratoryTypeResponse(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TenantResponse(BaseModel):
    id: uuid.UUID
    slug: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LabContactResponse(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str
    designation: str | None
    is_primary: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SubscriptionSummaryResponse(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str | None = None
    plan_code: str | None = None
    duration_option_id: uuid.UUID
    duration_name: str | None = None
    custom_duration_days: int | None = None
    status: str
    start_date: datetime | None = None
    end_date: datetime | None = None
    activation_deadline: datetime
    is_trial: bool
    internal_notes: str | None = None

    model_config = ConfigDict(from_attributes=True)


class TransactionSummaryResponse(BaseModel):
    id: uuid.UUID
    transaction_type: str
    amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: str
    payment_status: str
    payment_method: str | None = None
    payment_reference: str | None = None
    payment_date: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LaboratoryEventResponse(BaseModel):
    """Lifecycle and audit event recorded for this laboratory facility."""

    id: uuid.UUID
    event_type: str
    description: str | None = None
    actor_id: uuid.UUID | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LaboratoryResponse(BaseModel):
    """Standard laboratory response schema."""

    id: uuid.UUID
    name: str
    legal_name: str
    lab_type_id: uuid.UUID
    lab_type: LaboratoryTypeResponse | None = None
    gst_number: str | None = None
    pan_number: str | None = None
    contact_number: str
    official_email: str
    website: str | None = None
    address_line1: str
    address_line2: str | None = None
    city: str
    state: str
    pincode: str
    country: str
    status: str
    suspended_at: datetime | None = None
    suspended_reason: str | None = None
    internal_notes: str | None = None
    tenant: TenantResponse | None = None
    primary_contact: LabContactResponse | None = None
    subscription: SubscriptionSummaryResponse | None = None
    latest_transaction: TransactionSummaryResponse | None = None
    licenses: list[LicenseSummaryResponse] = Field(default_factory=list)
    transactions: list[TransactionSummaryResponse] = Field(default_factory=list)
    events: list[LaboratoryEventResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LaboratoryListResponse(BaseModel):
    """Paginated laboratory response list."""

    items: list[LaboratoryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SubscriptionPlanResponse(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    base_price_monthly: Decimal
    features: list[str]
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class SubscriptionDurationOptionResponse(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    months: int | None
    discount_percentage: Decimal
    sort_order: int
    is_active: bool

    @computed_field
    @property
    def duration_months(self) -> int | None:
        """Compatibility alias for duration_months."""
        return self.months

    @computed_field
    @property
    def discount_percent(self) -> str:
        """Compatibility alias for discount_percent."""
        return str(self.discount_percentage)

    model_config = ConfigDict(from_attributes=True)


class LocationLookupsResponse(BaseModel):
    countries: list[str]
    indian_states: list[str]


class LaboratorySuspendRequest(BaseModel):
    """Payload to suspend a laboratory with mandatory reason and additional confirmation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Administrative reason for suspension",
    )
    confirmation_password: str | None = Field(
        default=None,
        description="Administrator password for confirmation",
    )
    confirmation_mfa_code: str | None = Field(
        default=None,
        min_length=6,
        max_length=8,
        description="6-digit TOTP MFA code for confirmation",
    )


class LaboratoryReactivateRequest(BaseModel):
    """Payload to reactivate a suspended laboratory with additional confirmation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(
        default="Administrative reinstatement",
        min_length=3,
        max_length=500,
        description="Administrative justification for reinstatement",
    )
    confirmation_password: str | None = Field(
        default=None,
        description="Administrator password for confirmation",
    )
    confirmation_mfa_code: str | None = Field(
        default=None,
        min_length=6,
        max_length=8,
        description="6-digit TOTP MFA code for confirmation",
    )
