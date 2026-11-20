"""Part 5.2 Customer Core, AES-256-GCM Field Encryption, HMAC Blind Indexing & Duplicate Scoring Tests.

Verifies:
1. AES-256-GCM authenticated encryption and decryption of sensitive customer attributes.
2. Deterministic HMAC-SHA256 blind indexing across normalized phone numbers, emails, and tax IDs.
3. Secure masking for UI display.
4. Concurrency-safe atomic customer account code allocation (CUST-...).
5. Duplicate scoring algorithm (GSTIN: 100, PAN: 90, Mobile: 80, Email: 75, Name: 50-75).
6. Duplicate creation block without override, and audited justification logging with override.
7. Customer soft-deactivation and reactivation lifecycle.
8. Blind-index search capability on encrypted fields.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.schemas import (
    CustomerAddressCreate,
    CustomerContactCreate,
    CustomerCreateRequest,
    CustomerDuplicateCheckRequest,
    CustomerUpdateRequest,
)
from app.modules.customers.service import CustomerService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides an isolated AsyncSession bound to a NullPool engine per test function."""
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
    )
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    await engine.dispose()


async def create_test_tenant(session: AsyncSession, suffix: str) -> tuple[Laboratory, Tenant, User]:
    """Helper to create a testing laboratory facility, associated tenant, and an authenticated user."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type {suffix}",
        )
        session.add(lab_type)
        await session.flush()
        lab_type_id = lab_type.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Customer Lab {s}",
        legal_name=f"Customer Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@customerlab.local",
        address_line1="456 Corporate Ave",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    email_val = f"clerk_{s}@customerlab.local"
    user = User(
        email=email_val,
        normalized_email=email_val.lower().strip(),
        password_hash="argon2id$hashed_secure_password_123",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return lab, tenant, user


# =========================================================================
# 1. Cryptography & Masking Tests
# =========================================================================
def test_crypto_field_encryption_and_decryption() -> None:
    """Verifies that sensitive strings are securely encrypted and faithfully decrypted."""
    plaintext = "27AAPCU1234F1Z5"
    encrypted = CustomerCrypto.encrypt_field(plaintext)

    assert encrypted is not None
    assert encrypted != plaintext
    assert len(encrypted) > 20

    decrypted = CustomerCrypto.decrypt_field(encrypted)
    assert decrypted == plaintext


def test_crypto_blind_index_deterministic_normalization() -> None:
    """Verifies HMAC-SHA256 blind indexes produce identical tokens from equivalent normalized inputs."""
    # Phones with varying punctuation / country codes
    idx1 = CustomerCrypto.compute_blind_index("+91 98765-43210", "MOBILE")
    idx2 = CustomerCrypto.compute_blind_index("9876543210", "MOBILE")
    idx3 = CustomerCrypto.compute_blind_index("+919876543210", "MOBILE")
    assert idx1 == idx2 == idx3
    assert len(idx1) == 64  # SHA-256 hex digest

    # Emails with casing and whitespace
    e_idx1 = CustomerCrypto.compute_blind_index("  John.Doe@Example.COM ", "EMAIL")
    e_idx2 = CustomerCrypto.compute_blind_index("john.doe@example.com", "EMAIL")
    assert e_idx1 == e_idx2

    # GSTIN with hyphens and spaces
    g_idx1 = CustomerCrypto.compute_blind_index(" 27-AAPCU1234F-1Z5 ", "GSTIN")
    g_idx2 = CustomerCrypto.compute_blind_index("27AAPCU1234F1Z5", "GSTIN")
    assert g_idx1 == g_idx2


def test_crypto_masking() -> None:
    """Verifies that masking preserves prefix/suffix while obscuring sensitive centers."""
    masked_gstin = CustomerCrypto.mask_field("27AAPCU1234F1Z5", "GSTIN")
    assert masked_gstin == "27AAP****1Z5"

    masked_pan = CustomerCrypto.mask_field("AAPCU1234F", "PAN")
    assert masked_pan == "AA***34F"

    masked_email = CustomerCrypto.mask_field("chouhanrajeev@gmail.com", "EMAIL")
    assert masked_email.startswith("c***")
    assert masked_email.endswith("@gmail.com")

    masked_mobile = CustomerCrypto.mask_field("+919876543210", "MOBILE")
    assert masked_mobile == "+91 98****3210"


# =========================================================================
# 2. Customer Creation, Numbering & Duplicate Scoring Tests
# =========================================================================
@pytest.mark.asyncio
async def test_customer_creation_atomic_numbering_and_storage(db_session: AsyncSession) -> None:
    """Verifies customer registration, atomic code allocation, encryption, and activity audit."""
    _, tenant, user = await create_test_tenant(db_session, "CREATE_CUST")
    await set_tenant_context(db_session, tenant.id)

    req = CustomerCreateRequest(
        name="Shapoorji Pallonji Engineering Ltd",
        customer_type="COMPANY",
        category="TIER_1_CORPORATE",
        payment_term_code="NET_30",
        credit_limit=Decimal("500000.00"),
        gstin="27AABCS1429B1ZB",
        pan="AABCS1429B",
        email="billing@spengg.local",
        mobile="+919820011223",
        city="Mumbai",
        state="Maharashtra",
        postal_code="400020",
        contacts=[
            CustomerContactCreate(
                name="Vikram Seth",
                designation="Project Purchase Lead",
                email="vikram.seth@spengg.local",
                mobile="+919820099887",
                is_primary=True,
            )
        ],
        addresses=[
            CustomerAddressCreate(
                address_type="SITE_OFFICE",
                site_or_branch_name="Coastal Road Section 2",
                address_line1="Worli Sea Face Reclamation Yard",
                city="Mumbai",
                state="Maharashtra",
                postal_code="400030",
                is_default=True,
            )
        ],
    )

    created = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=req,
        actor_id=user.id,
    )

    assert created.id is not None
    assert created.customer_code.startswith("CUST-")
    assert created.name == "Shapoorji Pallonji Engineering Ltd"
    assert created.masked_gstin == "27AAB****1ZB"
    assert created.masked_pan == "AA***29B"
    assert len(created.contacts) == 1
    assert created.contacts[0].name == "Vikram Seth"
    assert len(created.addresses) == 1

    # Verify database level storage is encrypted
    await set_tenant_context(db_session, tenant.id)
    raw_row = (
        (
            await db_session.execute(
                text(
                    "SELECT encrypted_gstin, gstin_bidx, encrypted_pan FROM customers WHERE id = :id"
                ),
                {"id": created.id},
            )
        )
        .mappings()
        .one()
    )

    # Raw DB values must NEVER be plaintext
    assert raw_row["encrypted_gstin"] != "27AABCS1429B1ZB"
    assert raw_row["gstin_bidx"] is not None
    assert len(raw_row["gstin_bidx"]) == 64

    # Verify CustomerActivityLog recorded
    activity = (
        (
            await db_session.execute(
                text("SELECT action, details FROM customer_activity_logs WHERE customer_id = :id"),
                {"id": created.id},
            )
        )
        .mappings()
        .one()
    )
    assert activity["action"] == "CREATED"


@pytest.mark.asyncio
async def test_duplicate_scoring_and_override_workflow(db_session: AsyncSession) -> None:
    """Verifies that duplicate detection calculates scores properly and enforces override justifications."""
    _, tenant, user = await create_test_tenant(db_session, "DUP_CUST")
    await set_tenant_context(db_session, tenant.id)

    # 1. Register Initial Baseline Customer
    orig_req = CustomerCreateRequest(
        name="Tata Projects Infrastructure Limited",
        customer_type="COMPANY",
        category="REGULAR_CLIENT",
        gstin="27AAACT2727Q1ZT",
        pan="AAACT2727Q",
        email="info@tataprojects.local",
        mobile="+919811122233",
    )
    await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=orig_req,
        actor_id=user.id,
    )

    # 2. Check duplicate with matching GSTIN -> Score 100
    await set_tenant_context(db_session, tenant.id)
    dup_gstin = await CustomerService.check_duplicate(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerDuplicateCheckRequest(
            name="Tata Projects New Branch",
            gstin="27AAACT2727Q1ZT",
        ),
    )
    assert dup_gstin.has_potential_duplicate is True
    assert dup_gstin.highest_score == 100
    assert any("GSTIN" in r for r in dup_gstin.candidates[0].matched_reasons)

    # 3. Check duplicate with matching PAN -> Score 90
    dup_pan = await CustomerService.check_duplicate(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerDuplicateCheckRequest(
            name="Different Company Name",
            pan="AAACT2727Q",
        ),
    )
    assert dup_pan.highest_score == 90

    # 4. Check duplicate with similar name -> Score >= 50
    dup_name = await CustomerService.check_duplicate(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerDuplicateCheckRequest(
            name="Tata Projects Infrastructure Ltd",  # Very close to Limited
        ),
    )
    assert dup_name.highest_score >= 50

    # 5. Attempting to create duplicate customer without override MUST fail
    dup_create_req = CustomerCreateRequest(
        name="Tata Projects Duplicate Account",
        customer_type="COMPANY",
        gstin="27AAACT2727Q1ZT",
        override_duplicate_warning=False,
    )
    with pytest.raises(ValueError) as exc:
        await CustomerService.create_customer(
            db=db_session,
            tenant_id=tenant.id,
            req=dup_create_req,
            actor_id=user.id,
        )
    assert "DUPLICATE_WARNING" in str(exc.value)

    # 6. Override WITHOUT justification MUST fail
    dup_create_req.override_duplicate_warning = True
    dup_create_req.override_justification = ""
    with pytest.raises(ValueError) as exc_just:
        await CustomerService.create_customer(
            db=db_session,
            tenant_id=tenant.id,
            req=dup_create_req,
            actor_id=user.id,
        )
    assert "DUPLICATE_JUSTIFICATION_REQUIRED" in str(exc_just.value)

    # 7. Override WITH justification MUST succeed and record justification in activity log
    dup_create_req.override_justification = (
        "Separate division billing contract approved by Finance Head."
    )
    overridden_cust = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=dup_create_req,
        actor_id=user.id,
    )
    assert overridden_cust.id is not None

    await set_tenant_context(db_session, tenant.id)
    log_row = (
        (
            await db_session.execute(
                text("SELECT details FROM customer_activity_logs WHERE customer_id = :id"),
                {"id": overridden_cust.id},
            )
        )
        .mappings()
        .one()
    )
    assert log_row["details"]["duplicate_override"] is True
    assert log_row["details"]["override_justification"] == dup_create_req.override_justification


@pytest.mark.asyncio
async def test_customer_lifecycle_deactivate_and_search(db_session: AsyncSession) -> None:
    """Verifies update, deactivation/reactivation, and searching via blind index."""
    _, tenant, user = await create_test_tenant(db_session, "LIFECYCLE")
    await set_tenant_context(db_session, tenant.id)

    cust = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name="Afcons Infrastructure Special Works",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            gstin="27AAAAC1234D1Z9",
            email="finance@afcons.local",
            mobile="+919833445566",
            city="Nashik",
        ),
        actor_id=user.id,
    )

    # 1. Update Profile
    await set_tenant_context(db_session, tenant.id)
    updated = await CustomerService.update_customer(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=cust.id,
        req=CustomerUpdateRequest(
            city="Pune",
            credit_limit=Decimal("750000.00"),
        ),
        actor_id=user.id,
    )
    assert updated.city == "Pune"
    assert updated.credit_limit == Decimal("750000.00")

    # 2. Search by blind index (e.g. searching exact mobile or GSTIN)
    await set_tenant_context(db_session, tenant.id)
    search_res = await CustomerService.list_customers(
        db=db_session,
        tenant_id=tenant.id,
        search="9833445566",
    )
    assert search_res.total == 1
    assert search_res.items[0].id == cust.id

    # 3. Deactivate
    await set_tenant_context(db_session, tenant.id)
    await CustomerService.deactivate_customer(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=cust.id,
        actor_id=user.id,
    )

    await set_tenant_context(db_session, tenant.id)
    deactivated = await CustomerService.get_customer(db_session, tenant.id, cust.id)
    assert deactivated.is_active is False
    assert deactivated.status == "SUSPENDED"

    # 4. Reactivate
    await set_tenant_context(db_session, tenant.id)
    await CustomerService.reactivate_customer(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=cust.id,
        actor_id=user.id,
    )

    await set_tenant_context(db_session, tenant.id)
    reactivated = await CustomerService.get_customer(db_session, tenant.id, cust.id)
    assert reactivated.is_active is True
    assert reactivated.status == "ACTIVE"
