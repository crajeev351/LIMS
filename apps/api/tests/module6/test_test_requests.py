"""Part L6.2 Test Request Management Tests.

Verifies:
1. Automatic and on-demand Test Request creation from accepted inward consignments.
2. Idempotent creation (duplicate calls return existing request).
3. Blocking of test request generation for unaccepted inward consignments.
4. Technical verification flow (section allocation, method feasibility, sample suitability).
5. Confirmation workflow: all items confirmed -> CONFIRMED; subset confirmed -> PARTIALLY_CONFIRMED.
6. Hold and Rejection workflows requiring active Reason Catalogue references.
7. Controlled amendment tracking preserving immutable snapshots (ISO 17025 Cl 7.1).
8. Multi-tenant RLS isolation.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
)
from app.modules.customers.models import Customer
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import (
    ReasonCatalogue,
    SchedulingAuditLog,
)
from app.modules.scheduling.test_request_schemas import (
    TestRequestAmendRequest,
    TestRequestConfirmRequest,
    TestRequestHoldRequest,
    TestRequestRejectRequest,
    TestRequestVerifyItemPayload,
    TestRequestVerifyRequest,
)
from app.modules.scheduling.test_request_service import TestRequestService
from app.modules.users.models import LaboratorySection, User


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


async def setup_test_facility(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, LaboratorySection, LaboratoryEnabledTest]:
    """Sets up tenant, lab, section, master test, and enabled test."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}", name=f"Type {suffix}"
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    user = User(
        email=f"user_{s}@facility.local",
        normalized_email=f"user_{s}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Section {s}",
        code=f"SEC_{s[:6].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    master_test = MasterTest(
        tenant_id=tenant.id,
        code=f"MT_{s[:8].upper()}",
        name=f"Compressive Strength {s}",
        discipline="CIVIL",
        is_active=True,
        version=1,
    )
    session.add(master_test)
    await session.flush()

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test.id,
        section_id=section.id,
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.flush()

    return lab, tenant, user, section, enabled_test


async def setup_inward_consignment(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    enabled_test_id: uuid.UUID,
    status: str = "ACCEPTED",
    sample_count: int = 2,
) -> tuple[InwardEntry, list[Sample], list[InwardRequestedTest]]:
    """Helper to provision customer, inward entry, items, samples, and requested tests."""
    s = uuid.uuid4().hex[:6]
    cust = Customer(
        tenant_id=tenant_id,
        customer_code=f"CUST_{s}",
        name=f"Client {s}",
    )
    session.add(cust)
    await session.flush()

    inward = InwardEntry(
        tenant_id=tenant_id,
        inward_number=f"INW_{s}",
        customer_id=cust.id,
        received_by_id=user_id,
        status=status,
    )
    session.add(inward)
    await session.flush()

    inward_item = InwardItem(
        tenant_id=tenant_id,
        inward_entry_id=inward.id,
        item_index=1,
        sample_name=f"Concrete Cubes {s}",
        quantity=Decimal("2.000"),
    )
    session.add(inward_item)
    await session.flush()

    samples = []
    req_tests = []
    for idx in range(1, sample_count + 1):
        sample = Sample(
            tenant_id=tenant_id,
            inward_entry_id=inward.id,
            inward_item_id=inward_item.id,
            sample_number=f"SMP_{s}_{idx}",
            sample_sub_index=idx,
            is_acceptance_approved=(status == "ACCEPTED"),
        )
        session.add(sample)
        await session.flush()
        samples.append(sample)

        rt = InwardRequestedTest(
            tenant_id=tenant_id,
            sample_id=sample.id,
            lab_test_id=enabled_test_id,
            status="PENDING_SCHEDULING",
            quoted_price=Decimal("1500.00"),
        )
        session.add(rt)
        await session.flush()
        req_tests.append(rt)

    await session.commit()
    await set_tenant_context(session, tenant_id)
    return inward, samples, req_tests


@pytest.mark.asyncio
async def test_create_test_request_from_accepted_inward(db_session: AsyncSession) -> None:
    """Verifies that an accepted inward consignment automatically generates a TestRequest."""
    _, tenant, user, section, enabled_test = await setup_test_facility(db_session, "create_req")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, samples, req_tests = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=2
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )

    assert test_request is not None
    assert test_request.inward_entry_id == inward.id
    assert test_request.status == "PENDING"
    assert len(test_request.items) == 2
    assert test_request.request_number.startswith("REQ/")

    for it in test_request.items:
        assert it.lab_test_id == enabled_test.id
        assert it.confirmed_section_id == section.id
        assert it.is_confirmed is False
        assert it.is_sample_suitable is True


@pytest.mark.asyncio
async def test_create_test_request_idempotency(db_session: AsyncSession) -> None:
    """Verifies that multiple calls for the same inward return the existing TestRequest."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "idempotent")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=1
    )

    req1 = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )
    req2 = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )

    assert req1.id == req2.id
    assert req1.request_number == req2.request_number


@pytest.mark.asyncio
async def test_create_test_request_unaccepted_inward_blocked(db_session: AsyncSession) -> None:
    """Verifies that consignments not accepted cannot be converted to test requests."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "unaccepted")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="UNDER_REVIEW", sample_count=1
    )

    with pytest.raises(ValidationError) as exc_info:
        await TestRequestService.create_from_inward(
            db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
        )
    assert "Only accepted consignments" in str(exc_info.value)


@pytest.mark.asyncio
async def test_verify_test_request_workflow(db_session: AsyncSession) -> None:
    """Verifies technical verification transitions request to UNDER_REVIEW and updates suitability."""
    _, tenant, user, section, enabled_test = await setup_test_facility(db_session, "verify_req")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, samples, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=2
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )
    item1 = test_request.items[0]

    verify_payload = TestRequestVerifyRequest(
        items=[
            TestRequestVerifyItemPayload(
                item_id=item1.id,
                confirmed_section_id=section.id,
                is_sample_suitable=True,
                quantity_confirmed=Decimal("1.50"),
            )
        ],
        verification_notes="Verified visual integrity and dimensions",
    )

    resp = await TestRequestService.verify_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=verify_payload,
        user_id=user_id,
    )

    assert resp.status == "UNDER_REVIEW"
    assert resp.verification_notes == "Verified visual integrity and dimensions"

    target_item = next(it for it in resp.items if it.id == item1.id)
    assert target_item.quantity_confirmed == Decimal("1.50")
    assert target_item.is_sample_suitable is True


@pytest.mark.asyncio
async def test_confirm_test_request_all_items(db_session: AsyncSession) -> None:
    """Verifies confirming all suitable items transitions request to CONFIRMED."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "confirm_all")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=2
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )

    # First verify
    verify_payload = TestRequestVerifyRequest(items=[])
    await TestRequestService.verify_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=verify_payload,
        user_id=user_id,
    )

    # Confirm all
    confirm_payload = TestRequestConfirmRequest(confirmation_notes="All items verified suitable")
    resp = await TestRequestService.confirm_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=confirm_payload,
        user_id=user_id,
    )

    assert resp.status == "CONFIRMED"
    assert resp.verified_by_user_id == user_id
    assert resp.verified_at is not None
    assert all(it.is_confirmed for it in resp.items)


@pytest.mark.asyncio
async def test_confirm_test_request_partial_items(db_session: AsyncSession) -> None:
    """Verifies confirming a subset of items transitions request to PARTIALLY_CONFIRMED."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "confirm_part")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=2
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )
    item1 = test_request.items[0]

    # Verify first
    await TestRequestService.verify_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=TestRequestVerifyRequest(items=[]),
        user_id=user_id,
    )

    # Confirm item1 only
    confirm_payload = TestRequestConfirmRequest(item_ids_to_confirm=[item1.id])
    resp = await TestRequestService.confirm_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=confirm_payload,
        user_id=user_id,
    )

    assert resp.status == "PARTIALLY_CONFIRMED"
    confirmed_items = [it for it in resp.items if it.is_confirmed]
    assert len(confirmed_items) == 1
    assert confirmed_items[0].id == item1.id


@pytest.mark.asyncio
async def test_put_on_hold_with_reason_catalogue(db_session: AsyncSession) -> None:
    """Verifies placing request on hold requires reason catalogue code."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "hold_req")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=1
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )

    # Begin verification first (PENDING -> UNDER_REVIEW)
    await TestRequestService.verify_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=TestRequestVerifyRequest(items=[]),
        user_id=user_id,
    )

    # Fetch hold reason from catalogue
    reason = (
        await db_session.execute(
            select(ReasonCatalogue).where(ReasonCatalogue.category == "TEST_HOLD").limit(1)
        )
    ).scalar_one()

    hold_payload = TestRequestHoldRequest(
        hold_reason_id=reason.id,
        hold_remarks="Waiting for customer clarification on curing age",
    )
    resp = await TestRequestService.put_on_hold(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=hold_payload,
        user_id=user_id,
    )

    assert resp.status == "ON_HOLD"
    assert resp.hold_reason_id == reason.id
    assert resp.hold_remarks == "Waiting for customer clarification on curing age"


@pytest.mark.asyncio
async def test_reject_test_request_with_reason_catalogue(db_session: AsyncSession) -> None:
    """Verifies rejecting request requires reason catalogue code."""
    _, tenant, user, _, enabled_test = await setup_test_facility(db_session, "reject_req")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, _, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=1
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )

    # Begin verification (PENDING -> UNDER_REVIEW)
    await TestRequestService.verify_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=TestRequestVerifyRequest(items=[]),
        user_id=user_id,
    )

    reason = (
        await db_session.execute(
            select(ReasonCatalogue).where(ReasonCatalogue.category == "TEST_CANCELLATION").limit(1)
        )
    ).scalar_one()

    reject_payload = TestRequestRejectRequest(
        rejection_reason_id=reason.id,
        rejection_remarks="Sample quantity insufficient for multi-point testing",
    )
    resp = await TestRequestService.reject_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=reject_payload,
        user_id=user_id,
    )

    assert resp.status == "REJECTED"
    assert resp.rejection_reason_id == reason.id
    assert resp.rejection_remarks == "Sample quantity insufficient for multi-point testing"


@pytest.mark.asyncio
async def test_amend_test_request_with_audit_trail(db_session: AsyncSession) -> None:
    """Verifies that amending confirmed test request preserves audit history (ISO 17025 Cl 7.1)."""
    _, tenant, user, section, enabled_test = await setup_test_facility(db_session, "amend_req")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    inward, samples, _ = await setup_inward_consignment(
        db_session, tenant_id, user_id, enabled_test.id, status="ACCEPTED", sample_count=2
    )

    test_request = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_id, inward_id=inward.id, created_by_id=user_id
    )
    item_to_remove = test_request.items[1]

    reason = (
        await db_session.execute(
            select(ReasonCatalogue).where(ReasonCatalogue.category == "DEVIATION").limit(1)
        )
    ).scalar_one()

    amend_payload = TestRequestAmendRequest(
        amendment_reason_id=reason.id,
        amendment_remarks="Client requested removal of second specimen test line",
        client_confirmation=True,
        client_contact_name="Mr. Sharma",
        revised_required_date=date(2026, 12, 1),
        item_ids_to_remove=[item_to_remove.id],
    )

    resp = await TestRequestService.amend_test_request(
        db_session,
        tenant_id=tenant_id,
        request_id=test_request.id,
        payload=amend_payload,
        user_id=user_id,
    )

    assert resp.amendment_count == 1
    assert resp.required_completion_date == date(2026, 12, 1)
    assert len(resp.items) == 1
    assert resp.items[0].id != item_to_remove.id

    # Verify audit log recorded previous and new snapshots
    audit_stmt = select(SchedulingAuditLog).where(
        SchedulingAuditLog.entity_id == test_request.id,
        SchedulingAuditLog.action == "AMENDED",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None
    assert audit.before_state is not None
    assert audit.after_state is not None
    assert audit.after_state["amendment_reason_id"] == str(reason.id)
    assert audit.after_state["client_confirmation"] is True


@pytest.mark.asyncio
async def test_multi_tenant_isolation_test_requests(db_session: AsyncSession) -> None:
    """Verifies that Tenant B cannot access or mutate Tenant A's test request."""
    _, tenant_a, user_a, _, test_a = await setup_test_facility(db_session, "tenant_a_req")
    _, tenant_b, user_b, _, test_b = await setup_test_facility(db_session, "tenant_b_req")

    tenant_a_id = tenant_a.id
    tenant_b_id = tenant_b.id

    # Tenant A creates request
    await set_tenant_context(db_session, tenant_a_id)
    inward_a, _, _ = await setup_inward_consignment(
        db_session, tenant_a_id, user_a.id, test_a.id, status="ACCEPTED", sample_count=1
    )
    req_a = await TestRequestService.create_from_inward(
        db_session, tenant_id=tenant_a_id, inward_id=inward_a.id, created_by_id=user_a.id
    )

    # Switch to Tenant B -> access should fail with NotFoundError
    await set_tenant_context(db_session, tenant_b_id)
    with pytest.raises(NotFoundError):
        await TestRequestService.get_test_request(
            db_session, tenant_id=tenant_b_id, request_id=req_a.id
        )
