"""Pydantic v2 Schemas for Customer Management, Contacts, Addresses, and Duplicate Detection."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


# =========================================================================
# 1. Master Data Schemas
# =========================================================================
class CustomerTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    description: str | None = None
    is_system: bool = False
    is_active: bool = True


class CustomerCategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    discount_rate_default: Decimal = Decimal("0.00")
    description: str | None = None
    is_active: bool = True


class PaymentTermResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    display_name: str
    credit_days: int = 0
    description: str | None = None
    is_active: bool = True


# =========================================================================
# 2. Contacts and Addresses Schemas
# =========================================================================
class CustomerContactCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    designation: str | None = Field(default=None, max_length=100)
    department: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    mobile: str | None = Field(default=None, max_length=30)
    telephone: str | None = Field(default=None, max_length=50)
    is_primary: bool = False
    is_billing_contact: bool = False


class CustomerContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    name: str
    designation: str | None = None
    department: str | None = None
    masked_email: str | None = None
    masked_mobile: str | None = None
    email: str | None = None  # Populated only if authorized
    mobile: str | None = None  # Populated only if authorized
    telephone: str | None = None
    is_primary: bool
    is_billing_contact: bool
    is_active: bool
    created_at: datetime


class CustomerAddressCreate(BaseModel):
    address_type: str = Field(default="BILLING", max_length=50)
    site_or_branch_name: str | None = Field(default=None, max_length=150)
    address_line1: str = Field(min_length=3, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    state_code: str | None = Field(default=None, max_length=10)
    postal_code: str = Field(min_length=3, max_length=20)
    country: str = Field(default="India", max_length=100)
    gstin: str | None = Field(default=None, max_length=30)
    is_default: bool = False


class CustomerAddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    address_type: str
    site_or_branch_name: str | None = None
    address_line1: str
    address_line2: str | None = None
    city: str
    state: str
    state_code: str | None = None
    postal_code: str
    country: str
    masked_gstin: str | None = None
    gstin: str | None = None  # Populated only if authorized
    is_default: bool
    is_active: bool
    created_at: datetime


# =========================================================================
# 3. Customer Create, Update & Detail Schemas
# =========================================================================
class CustomerCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255, description="Company / Client Name")
    organization_name: str | None = Field(
        default=None, max_length=255, description="Optional Organization / Entity Name"
    )
    billing_name: str | None = Field(default=None, max_length=255)
    customer_type: str = Field(default="COMPANY", max_length=50)
    category: str = Field(default="REGULAR_CLIENT", max_length=50)
    payment_term_code: str | None = Field(default="NET_30", max_length=50)
    credit_limit: Decimal = Field(default=Decimal("0.00"), ge=0)
    credit_period_days_override: int | None = Field(default=None, ge=0, le=3650)
    credit_hold_status: str = Field(default="ACTIVE", max_length=30)
    currency: str = Field(default="INR", max_length=10)

    # Sensitive values (Plaintext in request, encrypted at rest)
    gstin: str | None = Field(default=None, max_length=30)
    pan: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    mobile: str | None = Field(default=None, max_length=30)

    # Addresses and Contacts
    billing_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    state_code: str | None = Field(default=None, max_length=10)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str = Field(default="India", max_length=100)
    website: str | None = Field(default=None, max_length=255)

    contacts: list[CustomerContactCreate] = Field(default_factory=list)
    addresses: list[CustomerAddressCreate] = Field(default_factory=list)

    # Duplicate resolution controls
    override_duplicate_warning: bool = False
    override_justification: str | None = None


class CustomerUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    organization_name: str | None = Field(default=None, max_length=255)
    billing_name: str | None = Field(default=None, max_length=255)
    customer_type: str | None = Field(default=None, max_length=50)
    category: str | None = Field(default=None, max_length=50)
    payment_term_code: str | None = Field(default=None, max_length=50)
    credit_limit: Decimal | None = Field(default=None, ge=0)
    credit_period_days_override: int | None = Field(default=None, ge=0, le=3650)
    credit_hold_status: str | None = Field(default=None, max_length=30)
    currency: str | None = Field(default=None, max_length=10)

    gstin: str | None = Field(default=None, max_length=30)
    pan: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    mobile: str | None = Field(default=None, max_length=30)

    billing_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    state_code: str | None = Field(default=None, max_length=10)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, max_length=100)
    website: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=30)


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_code: str
    name: str
    organization_name: str | None = None
    billing_name: str | None = None
    customer_type: str
    category: str
    payment_term_id: uuid.UUID | None = None
    payment_term_code: str | None = None
    credit_limit: Decimal
    credit_period_days_override: int | None = None
    credit_hold_status: str = "ACTIVE"
    currency: str
    billing_address: str | None = None
    city: str | None = None
    state: str | None = None
    state_code: str | None = None
    postal_code: str | None = None
    country: str
    website: str | None = None
    status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    # Masked fields (Always safe to render)
    masked_gstin: str | None = None
    masked_pan: str | None = None
    masked_email: str | None = None
    masked_mobile: str | None = None

    # Plaintext sensitive fields (Only populated if user has customers:view_sensitive)
    gstin: str | None = None
    pan: str | None = None
    email: str | None = None
    mobile: str | None = None

    contacts: list[CustomerContactResponse] = Field(default_factory=list)
    addresses: list[CustomerAddressResponse] = Field(default_factory=list)


class CustomerListItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_code: str
    name: str
    organization_name: str | None = None
    customer_type: str
    category: str
    city: str | None = None
    state: str | None = None
    status: str
    is_active: bool
    masked_gstin: str | None = None
    masked_email: str | None = None
    masked_mobile: str | None = None
    portal_access_status: str = "NOT_INVITED"
    portal_account_email: str | None = None
    created_at: datetime


class CustomerListResponse(BaseModel):
    items: list[CustomerListItemResponse]
    total: int
    limit: int
    offset: int


# =========================================================================
# 4. Duplicate Check Request & Response
# =========================================================================
class CustomerDuplicateCheckRequest(BaseModel):
    name: str
    gstin: str | None = None
    pan: str | None = None
    email: str | None = None
    mobile: str | None = None


class CustomerDuplicateCandidate(BaseModel):
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    match_score: int
    matched_reasons: list[str]


class CustomerDuplicateCheckResponse(BaseModel):
    has_potential_duplicate: bool
    highest_score: int
    candidates: list[CustomerDuplicateCandidate] = Field(default_factory=list)


# =========================================================================
# 5. Activity Log & Notes Schemas
# =========================================================================
class CustomerNoteCreate(BaseModel):
    note_text: str = Field(min_length=1, max_length=2000)
    is_pinned: bool = False


class CustomerNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    note_text: str
    author_id: uuid.UUID | None = None
    is_pinned: bool
    created_at: datetime


class CustomerActivityLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    actor_id: uuid.UUID | None = None
    action: str
    details: dict
    ip_address: str | None = None
    created_at: datetime


# =========================================================================
# 6. Customer Document Schemas
# =========================================================================
class CustomerDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    document_name: str
    document_type: str
    file_key: str
    file_size_bytes: int
    mime_type: str
    checksum_sha256: str | None = None
    uploaded_by_id: uuid.UUID | None = None
    created_at: datetime


class CustomerDocumentDownloadResponse(BaseModel):
    document_id: uuid.UUID
    document_name: str
    download_url: str
    mime_type: str
    expires_in_seconds: int = 900


# =========================================================================
# 7. Customer Merge Schemas
# =========================================================================
class CustomerMergeRequest(BaseModel):
    source_customer_id: uuid.UUID
    survivor_customer_id: uuid.UUID
    merge_contacts: bool = True
    merge_addresses: bool = True
    reason: str = Field(min_length=10, max_length=2000)


class CustomerMergeResponse(BaseModel):
    survivor_customer: CustomerResponse
    merged_customer_code: str
    contacts_transferred: int
    addresses_transferred: int
    merged_at: datetime


# =========================================================================
# 8. Customer Import & Export Schemas
# =========================================================================
class CustomerImportRowError(BaseModel):
    row_number: int
    column: str
    error_message: str


class CustomerImportDuplicateWarning(BaseModel):
    row_number: int
    customer_name: str
    match_score: int
    existing_customer_code: str
    existing_customer_name: str


class CustomerImportDryRunResponse(BaseModel):
    total_rows: int
    valid_rows: int
    error_rows: int
    errors: list[CustomerImportRowError] = Field(default_factory=list)
    duplicate_warnings: list[CustomerImportDuplicateWarning] = Field(default_factory=list)
    preview_data: list[dict] = Field(default_factory=list)


class CustomerImportCommitRequest(BaseModel):
    rows: list[CustomerCreateRequest]
    override_all_duplicates: bool = False
    override_justification: str | None = None


class CustomerImportCommitResponse(BaseModel):
    created_count: int
    customer_codes: list[str] = Field(default_factory=list)
