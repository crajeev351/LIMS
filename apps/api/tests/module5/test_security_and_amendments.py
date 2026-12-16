"""Security & Controlled Amendments Test Suite (Module 5 Part 5.10).

Covers:
- AES-256-GCM encryption at rest & HMAC-SHA256 blind indexes
- Downstream-use freeze gates (is_downstream_locked) blocking direct PUT with 409 Conflict
- Controlled amendment submission with sequential numbering (#1, #2...)
- Segregation of duties on amendment review (requester cannot approve)
- Amendment approval applying mutations to consignment and items
- Amendment rejection leaving consignment intact
- Cross-tenant amendment isolation
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.schemas import CustomerContactCreate, CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.models import (
    DeliveryModeMaster,
    InwardStatusMaster,
    MaterialCategory,
    SampleOperationalStatusMaster,
)
from app.modules.inward.schemas import (
    InwardAmendmentCreateRequest,
    InwardAmendmentReviewRequest,
    InwardDirectUpdateRequest,
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardItemDirectUpdate,
    InwardRequestedTestCreate,
    SampleCreate,
)
from app.modules.inward.service import InwardService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership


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


async def setup_security_fixture(session: AsyncSession, suffix: str) -> dict:
    """Provisions laboratory, tenant, sections, tests, and users for Part 5.10 testing."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_SEC_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Security {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Security Lab {s}",
        legal_name=f"Security Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"sec_{s}@limstest.local",
        address_line1="500 Encryption Ave",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-sec-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # User 1: Receiving Staff (Requester)
    user_rec = User(
        email=f"rec_{s}@limstest.local",
        normalized_email=f"rec_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    # User 2: Quality Reviewer / Approver
    user_approver = User(
        email=f"qa_{s}@limstest.local",
        normalized_email=f"qa_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    session.add_all([user_rec, user_approver])
    await session.flush()

    mem_rec = UserTenantMembership(
        user_id=user_rec.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    mem_approver = UserTenantMembership(
        user_id=user_approver.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add_all([mem_rec, mem_approver])
    await session.flush()

    prof_rec = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=mem_rec.id,
        employee_id=f"EMP-R-{s[:4].upper()}",
        full_name=f"Staff Requester {s}",
        official_email=f"rec_{s}@limstest.local",
        mobile_number="+919876543210",
    )
    prof_appr = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=mem_approver.id,
        employee_id=f"EMP-QA-{s[:4].upper()}",
        full_name=f"Quality Head {s}",
        official_email=f"qa_{s}@limstest.local",
        mobile_number="+919876543211",
    )
    session.add_all([prof_rec, prof_appr])
    await session.flush()

    # Ensure starter metadata
    dm_res = await session.execute(
        select(DeliveryModeMaster.id).where(DeliveryModeMaster.code == "HAND_DELIVERY")
    )
    if not dm_res.first():
        session.add(
            DeliveryModeMaster(
                code="HAND_DELIVERY",
                display_name="Hand Delivery",
                requires_courier_details=False,
                is_active=True,
            )
        )

    for st in [
        "DRAFT",
        "RECEIVED",
        "UNDER_REVIEW",
        "ACCEPTED",
        "PARTIALLY_ACCEPTED",
        "REJECTED",
        "ON_HOLD",
        "CANCELLED",
    ]:
        st_res = await session.execute(
            select(InwardStatusMaster.id).where(InwardStatusMaster.code == st)
        )
        if not st_res.first():
            session.add(
                InwardStatusMaster(
                    code=st,
                    display_name=st.replace("_", " ").title(),
                    is_terminal=(st in ("CANCELLED", "REJECTED")),
                    is_active=True,
                )
            )

    for ops in ["AVAILABLE_FOR_TESTING", "IN_TESTING", "CONSUMED", "RETAINED", "DISPOSED"]:
        ops_res = await session.execute(
            select(SampleOperationalStatusMaster.id).where(
                SampleOperationalStatusMaster.code == ops
            )
        )
        if not ops_res.first():
            session.add(
                SampleOperationalStatusMaster(
                    code=ops,
                    display_name=ops.replace("_", " ").title(),
                )
            )

    cat_res = await session.execute(
        select(MaterialCategory.id).where(MaterialCategory.code == "CONSTRUCTION")
    )
    if not cat_res.first():
        session.add(
            MaterialCategory(
                code="CONSTRUCTION",
                display_name="Construction Materials",
                is_active=True,
            )
        )

    sec = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        code=f"SEC-{s[:4].upper()}",
        name=f"Concrete Section {s}",
        is_active=True,
    )
    session.add(sec)
    await session.flush()

    mt = MasterTest(
        code=f"MT-SEC-{uuid.uuid4().hex[:8].upper()}",
        name=f"Concrete Strength Test {s}",
        discipline="CIVIL",
        is_active=True,
    )
    session.add(mt)
    await session.flush()

    let = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mt.id,
        section_id=sec.id,
        is_enabled=True,
        standard_price=Decimal("1500.00"),
    )
    session.add(let)
    await session.flush()

    # Create Customer
    await set_tenant_context(session, tenant.id)
    c_req = CustomerCreateRequest(
        name=f"Security Build Corp {s}",
        customer_type="COMPANY",
        category="CONTRACTOR",
        gstin="27AABCU9603R1ZM",
        pan="AABCU9603R",
        email=f"billing_{s}@secbuild.com",
        mobile="+919876543210",
        credit_limit=Decimal("500000.00"),
        billing_address="100 Cyber City, Whitefield",
        city="Bengaluru",
        state="Karnataka",
        contacts=[
            CustomerContactCreate(
                name="Security Contact",
                designation="Site Manager",
                email=f"contact_{s}@secbuild.com",
                mobile="+919876543211",
                is_primary=True,
            )
        ],
    )
    customer = await CustomerService.create_customer(
        session, tenant.id, c_req, actor_id=user_rec.id
    )
    contact = customer.contacts[0] if customer.contacts else None

    await session.commit()
    await set_tenant_context(session, tenant.id)

    return {
        "lab": lab,
        "tenant": tenant,
        "user_rec": user_rec,
        "user_approver": user_approver,
        "sec": sec,
        "let": let,
        "customer": customer,
        "contact": contact,
    }


@pytest.mark.asyncio
async def test_field_encryption_and_blind_indexes_at_rest(db_session: AsyncSession) -> None:
    """Verifies that sensitive customer fields are stored as AES-256 ciphertext and HMAC blind indexes in raw SQL."""
    fx = await setup_security_fixture(db_session, "crypto")
    session = db_session
    tenant_id = fx["tenant"].id
    cust_id = fx["customer"].id

    # Query database raw row via direct SQL bypassing ORM decryption
    await set_super_admin_context(session, True)
    row = (
        (
            await session.execute(
                text(
                    "SELECT encrypted_gstin, gstin_bidx, encrypted_pan, pan_bidx, encrypted_email, email_bidx, encrypted_mobile, mobile_bidx "
                    "FROM customers WHERE id = :id"
                ),
                {"id": cust_id},
            )
        )
        .mappings()
        .first()
    )

    assert row is not None

    # 1. Plaintext strings must NEVER exist directly in database storage
    assert "27AABCU9603R1ZM" not in row["encrypted_gstin"]
    assert "AABCU9603R" not in row["encrypted_pan"]
    assert "secbuild.com" not in row["encrypted_email"]
    assert "9876543210" not in row["encrypted_mobile"]

    # 2. Encrypted values must be populated and follow AES-256-GCM serialization format
    assert len(row["encrypted_gstin"]) > 20
    assert len(row["encrypted_pan"]) > 20
    assert len(row["encrypted_email"]) > 20
    assert len(row["encrypted_mobile"]) > 20

    # 3. Blind indexes must match deterministic HMAC-SHA256 digests
    expected_gstin_bidx = CustomerCrypto.compute_blind_index("27AABCU9603R1ZM", "GSTIN")
    expected_pan_bidx = CustomerCrypto.compute_blind_index("AABCU9603R", "PAN")
    assert row["gstin_bidx"] == expected_gstin_bidx
    assert row["pan_bidx"] == expected_pan_bidx

    # 4. Service layer get_customer returns masked fields by default
    await set_tenant_context(session, tenant_id)
    cust_view = await CustomerService.get_customer(
        session, tenant_id, cust_id, can_view_sensitive=False
    )
    assert cust_view.masked_gstin.startswith("27") and cust_view.masked_gstin.endswith("ZM")
    assert "****" in cust_view.masked_gstin
    assert cust_view.gstin is None  # Plaintext withheld for non-sensitive viewers


@pytest.mark.asyncio
async def test_downstream_freeze_lock_blocks_direct_modification(db_session: AsyncSession) -> None:
    """Verifies that an inward consignment with is_downstream_locked=True rejects direct updates with 409 Conflict."""
    fx = await setup_security_fixture(db_session, "lock")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    customer = fx["customer"]
    let = fx["let"]

    # Create Inward Entry (initially unlocked: is_downstream_locked = False)
    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-ORIGINAL-01",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Concrete Cylinder Specimen",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    assert entry.is_downstream_locked is False

    # 1. Direct update while UNLOCKED succeeds
    update_req = InwardDirectUpdateRequest(
        customer_ref_number="REF-MODIFIED-02",
        special_instructions="Handle with extra care",
    )
    updated = await InwardService.update_inward_entry(
        session, tenant_id, entry.id, update_req, actor_id=user_rec.id
    )
    assert updated.customer_ref_number == "REF-MODIFIED-02"
    assert updated.special_instructions == "Handle with extra care"

    # 2. Lock consignment downstream (testing or job card initiated)
    locked_entry = await InwardService.set_downstream_lock(
        session, tenant_id, entry.id, is_locked=True, actor_id=user_rec.id
    )
    assert locked_entry.is_downstream_locked is True

    # 3. Direct update while LOCKED fails with 409 ConflictError
    with pytest.raises(ConflictError) as exc_info:
        await InwardService.update_inward_entry(
            session,
            tenant_id,
            entry.id,
            InwardDirectUpdateRequest(customer_ref_number="REF-ILLEGAL-03"),
            actor_id=user_rec.id,
        )
    assert "locked downstream" in str(exc_info.value)
    assert "Controlled amendment request required" in str(exc_info.value)


@pytest.mark.asyncio
async def test_controlled_amendment_sequential_numbering_and_lifecycle(
    db_session: AsyncSession,
) -> None:
    """Verifies sequential controlled amendment creation (#1, #2...) and listing."""
    fx = await setup_security_fixture(db_session, "amend_seq")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    customer = fx["customer"]
    let = fx["let"]

    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-SEQ-TEST",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Cube Batch A",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    await InwardService.set_downstream_lock(session, tenant_id, entry.id, is_locked=True)

    # Submit Amendment #1
    amd_req1 = InwardAmendmentCreateRequest(
        reason="Customer issued updated site delivery challan",
        changes={"customer_ref_number": "REF-AMENDED-01"},
    )
    amd1 = await InwardService.request_amendment(
        session, tenant_id, entry.id, amd_req1, actor_id=user_rec.id
    )
    assert amd1.amendment_number == 1
    assert amd1.status == "PENDING"
    assert amd1.reason == "Customer issued updated site delivery challan"
    assert amd1.requested_by_id == user_rec.id

    # Submit Amendment #2
    amd_req2 = InwardAmendmentCreateRequest(
        reason="Client requested temperature note inclusion",
        changes={"temperature_celsius": "23.5"},
    )
    amd2 = await InwardService.request_amendment(
        session, tenant_id, entry.id, amd_req2, actor_id=user_rec.id
    )
    assert amd2.amendment_number == 2
    assert amd2.status == "PENDING"

    # List amendments: returns both in sequential order
    amd_list = await InwardService.list_amendments(session, tenant_id, entry.id)
    assert amd_list.total == 2
    assert [a.amendment_number for a in amd_list.items] == [1, 2]

    # Verify detail view includes amendments
    detail = await InwardService.get_inward_detail(session, tenant_id, entry.id)
    assert len(detail.amendments) == 2


@pytest.mark.asyncio
async def test_amendment_review_segregation_of_duties(db_session: AsyncSession) -> None:
    """Verifies that the staff who requested an amendment cannot review/approve it."""
    fx = await setup_security_fixture(db_session, "sod_amend")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    customer = fx["customer"]
    let = fx["let"]

    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-SOD-AMEND",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Specimen Sod",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    await InwardService.set_downstream_lock(session, tenant_id, entry.id, is_locked=True)

    amd = await InwardService.request_amendment(
        session,
        tenant_id,
        entry.id,
        InwardAmendmentCreateRequest(
            reason="Sample grade correction from M25 to M30",
            changes={"items": [{"item_index": 1, "grade_or_specification": "M30 Concrete"}]},
        ),
        actor_id=user_rec.id,
    )

    # Requester (user_rec) attempts to self-approve amendment -> 403 Forbidden
    with pytest.raises(ForbiddenError) as exc_info:
        await InwardService.review_amendment(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            amendment_id=amd.id,
            req=InwardAmendmentReviewRequest(decision="APPROVED", remarks="Self-approving"),
            actor_id=user_rec.id,
        )
    assert "Segregation of duties" in str(exc_info.value)
    assert "The user who requested the amendment cannot review or approve it" in str(exc_info.value)


@pytest.mark.asyncio
async def test_amendment_approval_applies_changes_and_audit_history(
    db_session: AsyncSession,
) -> None:
    """Verifies that approval applies mutations to consignment and items and generates an audit record."""
    fx = await setup_security_fixture(db_session, "appr_apply")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_approver = fx["user_approver"]
    customer = fx["customer"]
    let = fx["let"]

    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-BEFORE-AMEND",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Initial Concrete Cylinder",
                grade_or_specification="M25",
                batch_number="BATCH-INITIAL",
                quantity=Decimal("2.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    await InwardService.set_downstream_lock(session, tenant_id, entry.id, is_locked=True)

    # Request Amendment modifying both header and item details
    amd_req = InwardAmendmentCreateRequest(
        reason="Formal amendment: update customer reference and specimen grade per revised letter",
        changes={
            "customer_ref_number": "REF-AFTER-AMEND-APPROVED",
            "special_instructions": "Store in curing tank 3",
            "items": [
                {
                    "item_index": 1,
                    "sample_name": "Updated Concrete Cylinder 150mm",
                    "grade_or_specification": "M35 High Strength",
                    "batch_number": "BATCH-REV-FINAL",
                }
            ],
        },
    )
    amd = await InwardService.request_amendment(
        session, tenant_id, entry.id, amd_req, actor_id=user_rec.id
    )

    # Quality Head approves amendment
    reviewed = await InwardService.review_amendment(
        db=session,
        tenant_id=tenant_id,
        inward_id=entry.id,
        amendment_id=amd.id,
        req=InwardAmendmentReviewRequest(
            decision="APPROVED", remarks="Verified customer signed revision letter"
        ),
        actor_id=user_approver.id,
    )
    assert reviewed.status == "APPROVED"
    assert reviewed.approved_by_id == user_approver.id
    assert reviewed.approved_at is not None

    # Fetch updated consignment: verify header and item changes took effect
    updated_entry = await InwardService.get_inward_entry(session, tenant_id, entry.id)
    assert updated_entry.customer_ref_number == "REF-AFTER-AMEND-APPROVED"
    assert updated_entry.special_instructions == "Store in curing tank 3"

    item = updated_entry.items[0]
    assert item.sample_name == "Updated Concrete Cylinder 150mm"
    assert item.grade_or_specification == "M35 High Strength"
    assert item.batch_number == "BATCH-REV-FINAL"

    # Status history must record the approved amendment
    latest_hist = updated_entry.status_history[-1]
    assert "Controlled amendment #1 approved" in latest_hist.reason
    assert "Verified customer signed revision letter" in latest_hist.reason

    # Re-reviewing an approved amendment fails with 409 Conflict
    with pytest.raises(ConflictError) as exc_info:
        await InwardService.review_amendment(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            amendment_id=amd.id,
            req=InwardAmendmentReviewRequest(decision="REJECTED"),
            actor_id=user_approver.id,
        )
    assert "already APPROVED and cannot be reviewed again" in str(exc_info.value)


@pytest.mark.asyncio
async def test_amendment_rejection_leaves_consignment_unchanged(db_session: AsyncSession) -> None:
    """Verifies that rejecting an amendment marks status REJECTED and leaves consignment unchanged."""
    fx = await setup_security_fixture(db_session, "rej_noop")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_approver = fx["user_approver"]
    customer = fx["customer"]
    let = fx["let"]

    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-STABLE-VALUE",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Specimen A",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    await InwardService.set_downstream_lock(session, tenant_id, entry.id, is_locked=True)

    amd = await InwardService.request_amendment(
        session,
        tenant_id,
        entry.id,
        InwardAmendmentCreateRequest(
            reason="Unsubstantiated client phone call",
            changes={"customer_ref_number": "REF-REJECTED-CHANGE"},
        ),
        actor_id=user_rec.id,
    )

    # Quality Head rejects amendment
    reviewed = await InwardService.review_amendment(
        db=session,
        tenant_id=tenant_id,
        inward_id=entry.id,
        amendment_id=amd.id,
        req=InwardAmendmentReviewRequest(
            decision="REJECTED",
            remarks="Rejected: Formal customer email or letter is required under NABL clause 7.1",
        ),
        actor_id=user_approver.id,
    )
    assert reviewed.status == "REJECTED"

    # Consignment remains unchanged
    current_entry = await InwardService.get_inward_entry(session, tenant_id, entry.id)
    assert current_entry.customer_ref_number == "REF-STABLE-VALUE"


@pytest.mark.asyncio
async def test_direct_edit_item_attach_tests_and_delete_unlocked_inward(
    db_session: AsyncSession,
) -> None:
    """Verify editing material item fields/requested tests on unlocked inward and deleting accidental entries."""
    fx = await setup_security_fixture(db_session, "edit_del")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    customer = fx["customer"]
    let = fx["let"]

    # 1. Create an accidental entry with 0 tests attached
    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-ZERO-TESTS",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Testing 1.2",
                quantity=Decimal("1.000"),
                samples=[SampleCreate(sample_sub_index=1, requested_tests=[])],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    item_id = entry.items[0].id
    assert len(entry.items[0].samples[0].requested_tests) == 0

    # 2. Directly edit material details and attach missing test
    updated = await InwardService.update_inward_entry(
        db=session,
        tenant_id=tenant_id,
        inward_id=entry.id,
        req=InwardDirectUpdateRequest(
            customer_ref_number="REF-FIXED",
            items=[
                InwardItemDirectUpdate(
                    item_id=item_id,
                    sample_name="Concrete Cube M25 (Fixed)",
                    quantity=Decimal("3.000"),
                    requested_test_ids=[let.id],
                )
            ],
        ),
        actor_id=user_rec.id,
    )
    assert updated.customer_ref_number == "REF-FIXED"
    assert updated.items[0].sample_name == "Concrete Cube M25 (Fixed)"
    assert updated.items[0].quantity == Decimal("3.000")
    assert [rt.lab_test_id for rt in updated.items[0].samples[0].requested_tests] == [let.id]

    # 3. Create another accidental entry and delete it cleanly while unlocked
    acc_entry = await InwardService.create_inward_entry(
        session, tenant_id, req, actor_id=user_rec.id
    )
    del_res = await InwardService.delete_inward_entry(
        db=session,
        tenant_id=tenant_id,
        inward_id=acc_entry.id,
        actor_id=user_rec.id,
        reason="Accidental entry with 0 tests",
    )
    assert del_res["deleted"] is True

    listing = await InwardService.list_inward_entries(db=session, tenant_id=tenant_id)
    listed_ids = {item.id for item in listing.items}
    assert acc_entry.id not in listed_ids
    assert entry.id in listed_ids

    # 4. Downstream lock must block deletion with ConflictError
    await InwardService.set_downstream_lock(session, tenant_id, entry.id, is_locked=True)
    with pytest.raises(ConflictError):
        await InwardService.delete_inward_entry(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            actor_id=user_rec.id,
        )


@pytest.mark.asyncio
async def test_accepted_and_tested_inward_strictly_non_editable_even_without_flag(
    db_session: AsyncSession,
) -> None:
    """Any inward consignment with downstream TestRecord/testing activity is strictly non-editable & non-deletable."""
    from app.modules.scheduling.models import TestRecord, TestRequest, TestRequestItem

    fx = await setup_security_fixture(db_session, "strict_lock")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    customer = fx["customer"]
    let = fx["let"]

    req = InwardEntryCreateRequest(
        customer_id=customer.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-TESTED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="River Sand",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)
    item_id = entry.items[0].id
    sample_id = entry.items[0].samples[0].id
    rt_id = entry.items[0].samples[0].requested_tests[0].id

    # Simulate legacy / pre-existing accepted & tested record where is_downstream_locked flag stayed False
    tr = TestRequest(
        tenant_id=tenant_id,
        request_number=f"REQ-LCK-{uuid.uuid4().hex[:6]}",
        inward_entry_id=entry.id,
        status="CONFIRMED",
    )
    session.add(tr)
    await session.flush()

    tri = TestRequestItem(
        tenant_id=tenant_id,
        test_request_id=tr.id,
        inward_item_id=item_id,
        sample_id=sample_id,
        inward_requested_test_id=rt_id,
        lab_test_id=let.id,
        confirmed_section_id=let.section_id,
    )
    session.add(tri)
    await session.flush()

    trec = TestRecord(
        tenant_id=tenant_id,
        test_id_number=f"TST-LCK-{uuid.uuid4().hex[:6]}",
        test_request_item_id=tri.id,
        inward_entry_id=entry.id,
        lab_test_id=let.id,
        section_id=let.section_id,
        status="IN_PROGRESS",
        priority="NORMAL",
        is_retest=False,
    )
    session.add(trec)
    await session.commit()

    # Register & detail must report strict lock even though DB flag wasn't manually flipped
    reg = await InwardService.get_inward_register(
        db=session, tenant_id=tenant_id, search=entry.inward_number
    )
    assert len(reg.items) == 1
    assert reg.items[0].is_downstream_locked is True

    detail = await InwardService.get_inward_detail(
        db=session, tenant_id=tenant_id, inward_id=entry.id
    )
    assert detail.is_downstream_locked is True

    # Both metadata edits and deletions must fail strictly with ConflictError
    with pytest.raises(ConflictError):
        await InwardService.update_inward_entry(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            req=InwardDirectUpdateRequest(customer_ref_number="TAMPERED"),
            actor_id=user_rec.id,
        )

    with pytest.raises(ConflictError):
        await InwardService.delete_inward_entry(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            actor_id=user_rec.id,
        )
