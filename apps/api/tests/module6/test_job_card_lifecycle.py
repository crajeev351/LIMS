"""Part L6.6 Job Card Generation & Lifecycle Integration Tests.

Verifies:
1. Individual mode job card generation (one card per test schedule).
2. Technician-wise grouping mode (grouped by section and technician).
3. Section-wise grouping mode (grouped by section).
4. Idempotency enforcement preventing duplicate generation on repeated runs.
5. Job card acknowledgment and synchronization with underlying TestAssignment.
6. Job card cancellation with mandatory ReasonCatalogue validation and item cascade.
7. Printable payload generation with sample, standard, method, and instrument traceability.
8. Reprint tracking (reprint_count increments and history audit logging).
9. Daily Celery batch processor generation.
10. Multi-tenant RLS isolation.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    TestMethod,
    TestStandard,
)
from app.modules.customers.models import Customer
from app.modules.equipment.models import Instrument
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.job_card_schemas import (
    JobCardCancelRequest,
    JobCardGenerateRequest,
)
from app.modules.scheduling.job_card_service import JobCardService
from app.modules.scheduling.models import (
    ReasonCatalogue,
    SchedulingSettings,
    TestAssignment,
    TestRecord,
    TestRequest,
    TestRequestItem,
    TestSchedule,
)
from app.modules.scheduling.test_request_schemas import (
    TestRequestConfirmRequest,
    TestRequestVerifyItemPayload,
    TestRequestVerifyRequest,
)
from app.modules.scheduling.test_request_service import TestRequestService
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserSectionAssignment,
    UserTenantMembership,
)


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


async def setup_job_card_facility(
    session: AsyncSession,
    suffix: str,
) -> tuple[
    Tenant,
    User,
    User,
    User,
    LaboratorySection,
    Instrument,
    ReasonCatalogue,
    TestRecord,
    TestRecord,
]:
    """Sets up a complete test fixture with active section, instrument, two technicians, and two verified test records."""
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

    rand = uuid.uuid4().hex[:8].upper()
    s = f"{suffix}_{rand}"

    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"JobCard Facility {s}",
        legal_name=f"JobCard Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"jc_{s.lower()}@facility.local",
        address_line1="123 JobCard Ave",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        country="India",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"jc-tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # Admin User
    admin_user = User(
        email=f"admin_{s.lower()}@facility.local",
        normalized_email=f"admin_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    admin_mem = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
    )
    session.add(admin_mem)

    # Technician 1
    tech1 = User(
        email=f"tech1_{s.lower()}@facility.local",
        normalized_email=f"tech1_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(tech1)
    await session.flush()

    tech1_mem = UserTenantMembership(
        user_id=tech1.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(tech1_mem)
    await session.flush()
    tech1_prof = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=tech1_mem.id,
        employee_id=f"E1_{rand[:4]}",
        full_name="Rajesh Sharma",
        official_email=tech1.email,
        mobile_number="+919876543210",
    )
    session.add(tech1_prof)

    # Technician 2
    tech2 = User(
        email=f"tech2_{s.lower()}@facility.local",
        normalized_email=f"tech2_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(tech2)
    await session.flush()

    tech2_mem = UserTenantMembership(
        user_id=tech2.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(tech2_mem)
    await session.flush()
    tech2_prof = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=tech2_mem.id,
        employee_id=f"E2_{rand[:4]}",
        full_name="Amit Patel",
        official_email=tech2.email,
        mobile_number="+919876543211",
    )
    session.add(tech2_prof)

    # Section
    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Chemical Section {s}",
        code=f"CHM_{rand[:4]}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=tech1_mem.id,
            section_id=section.id,
        )
    )
    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=tech2_mem.id,
            section_id=section.id,
        )
    )

    sched_settings = SchedulingSettings(
        tenant_id=tenant.id,
        daily_job_card_grouping_mode="INDIVIDUAL",
        enforce_technician_competencies=False,
    )
    session.add(sched_settings)

    instrument = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        section_id=section.id,
        instrument_id=f"SPECTRO_{rand[:4]}",
        name=f"Spectrophotometer {s}",
        status="AVAILABLE",
        is_active=True,
        current_calibration_due=date.today() + timedelta(days=90),
    )
    session.add(instrument)

    cancel_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"JC_CANCEL_{rand[:4]}",
        title="Sample Quality Failure",
        category="JOB_CARD_CANCELLATION",
        is_active=True,
        requires_explanation=True,
    )
    session.add(cancel_reason)

    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"ASTM_{rand}",
        name=f"Standard Method {s}",
        organization="ASTM",
        year="2023",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"MET_{rand}",
        name=f"Analytical Method {s}",
    )
    session.add(method)
    await session.flush()

    master_test = MasterTest(
        code=f"TEST_{rand}",
        name=f"Assay Test {s}",
        discipline="CHEMICAL",
        version=1,
        standard_id=standard.id,
        method_id=method.id,
        is_active=True,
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

    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST_{rand}",
        name=f"Client Corp {s}",
        customer_type="COMPANY",
        category="COMMERCIAL",
        is_active=True,
    )
    session.add(customer)
    await session.flush()

    inward = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW_{rand}",
        customer_id=customer.id,
        received_by_id=admin_user.id,
        status="ACCEPTED",
    )
    session.add(inward)
    await session.flush()

    inward_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        item_index=1,
        sample_name="Chemical Solution Specimen",
        quantity=Decimal("2.00"),
    )
    session.add(inward_item)
    await session.flush()

    smp1 = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        inward_item_id=inward_item.id,
        sample_number=f"SMP-{s[:6]}-01",
        sample_sub_index=1,
        is_acceptance_approved=True,
    )
    session.add(smp1)
    await session.flush()

    smp2 = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        inward_item_id=inward_item.id,
        sample_number=f"SMP-{s[:6]}-02",
        sample_sub_index=2,
        is_acceptance_approved=True,
    )
    session.add(smp2)
    await session.flush()

    req_t1 = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=smp1.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
    )
    req_t2 = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=smp2.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
    )
    session.add_all([req_t1, req_t2])
    await session.flush()
    await session.commit()

    # Generate TestRequest and verify/confirm
    await set_tenant_context(session, tenant.id)
    test_req = await TestRequestService.create_from_inward(
        db=session,
        tenant_id=tenant.id,
        inward_id=inward.id,
        created_by_id=admin_user.id,
    )

    t_stmt = (
        select(TestRequest)
        .where(TestRequest.id == test_req.id)
        .options(selectinload(TestRequest.items))
    )
    loaded_req = (await session.execute(t_stmt)).scalars().first()
    v_items = [
        TestRequestVerifyItemPayload(
            item_id=it.id,
            verified_section_id=section.id,
            verified_test_id=enabled_test.id,
            assigned_department="CHEMICAL",
            is_subcontracted=False,
            requires_witness=False,
            item_notes="Verified ok",
        )
        for it in loaded_req.items
    ]
    await TestRequestService.verify_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestVerifyRequest(
            verifier_remarks="All items verified",
            items=v_items,
        ),
        user_id=admin_user.id,
    )
    await TestRequestService.confirm_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestConfirmRequest(remarks="Confirmed for test records"),
        user_id=admin_user.id,
    )

    # Set tenant context and create TestRecords tied to the confirmed request items
    await set_tenant_context(session, tenant.id)
    items_rows = (
        (
            await session.execute(
                select(TestRequestItem)
                .where(TestRequestItem.tenant_id == tenant.id)
                .order_by(TestRequestItem.created_at)
            )
        )
        .scalars()
        .all()
    )

    rec1 = TestRecord(
        tenant_id=tenant.id,
        section_id=section.id,
        test_id_number=f"TR-{rand[:4]}-01",
        status="SCHEDULED",
        test_request_item_id=items_rows[0].id,
        inward_entry_id=inward.id,
        lab_test_id=enabled_test.id,
        pinned_method_id=method.id,
        pinned_standard_id=standard.id,
    )
    rec2 = TestRecord(
        tenant_id=tenant.id,
        section_id=section.id,
        test_id_number=f"TR-{rand[:4]}-02",
        status="SCHEDULED",
        test_request_item_id=items_rows[1].id,
        inward_entry_id=inward.id,
        lab_test_id=enabled_test.id,
        pinned_method_id=method.id,
        pinned_standard_id=standard.id,
    )
    session.add_all([rec1, rec2])
    await session.commit()

    return (
        tenant,
        admin_user,
        tech1,
        tech2,
        section,
        instrument,
        cancel_reason,
        rec1,
        rec2,
    )


async def create_schedule(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    test_record: TestRecord,
    section_id: uuid.UUID,
    technician_id: uuid.UUID,
    equipment_id: uuid.UUID,
    scheduled_date: date,
    start_time: str,
    end_time: str,
) -> tuple[TestSchedule, TestAssignment]:
    """Helper to create scheduled test and assignment."""
    await set_tenant_context(session, tenant_id)
    sched = TestSchedule(
        tenant_id=tenant_id,
        test_record_id=test_record.id,
        section_id=section_id,
        assigned_technician_id=technician_id,
        assigned_equipment_id=equipment_id,
        scheduled_date=scheduled_date,
        start_time=start_time,
        end_time=end_time,
        expected_duration_minutes=120,
        planned_completion_date=scheduled_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    session.add(sched)
    await session.flush()

    assign = TestAssignment(
        tenant_id=tenant_id,
        test_schedule_id=sched.id,
        test_record_id=test_record.id,
        technician_id=technician_id,
        section_id=section_id,
        assigned_by_user_id=technician_id,
        status="ASSIGNED",
    )
    session.add(assign)
    await session.flush()
    return sched, assign


# =============================================================================
# Test 1: Individual Job Card Generation
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_generation_individual_mode(db_session: AsyncSession) -> None:
    """Individual grouping mode creates a distinct job card per scheduled test."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "ind")

    target_date = date.today() + timedelta(days=2)
    s1, _ = await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    s2, _ = await create_schedule(
        db_session,
        tenant.id,
        rec2,
        section.id,
        tech2.id,
        eq.id,
        target_date,
        "11:30",
        "13:30",
    )
    await db_session.commit()

    # Generate with INDIVIDUAL mode
    res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )

    assert res.total_generated == 2
    assert res.grouping_mode == "INDIVIDUAL"
    assert len(res.job_cards) == 2
    for card in res.job_cards:
        assert card.status == "ASSIGNED"
        assert len(card.items) == 1
        assert card.job_card_number is not None


# =============================================================================
# Test 2: Technician-Wise Grouping Mode
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_generation_technician_wise_mode(
    db_session: AsyncSession,
) -> None:
    """Technician-wise grouping mode combines tests assigned to the same technician."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "tech")

    target_date = date.today() + timedelta(days=3)
    # Assign both tests to tech1
    s1, _ = await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    s2, _ = await create_schedule(
        db_session,
        tenant.id,
        rec2,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "11:30",
        "13:30",
    )
    await db_session.commit()

    res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="TECHNICIAN_WISE",
        ),
        user_id=admin.id,
    )

    # Since both are assigned to tech1, exactly 1 job card is generated containing both items
    assert res.total_generated == 1
    assert res.grouping_mode == "TECHNICIAN_WISE"
    card = res.job_cards[0]
    assert card.technician_id == tech1.id
    assert len(card.items) == 2
    assert {it.test_record_id for it in card.items} == {rec1.id, rec2.id}


# =============================================================================
# Test 3: Section-Wise Grouping Mode
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_generation_section_wise_mode(
    db_session: AsyncSession,
) -> None:
    """Section-wise grouping mode combines tests in the section into one job card."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "sec")

    target_date = date.today() + timedelta(days=4)
    # Assign tests to different technicians in the same section
    s1, _ = await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    s2, _ = await create_schedule(
        db_session,
        tenant.id,
        rec2,
        section.id,
        tech2.id,
        eq.id,
        target_date,
        "14:00",
        "16:00",
    )
    await db_session.commit()

    res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="SECTION_WISE",
        ),
        user_id=admin.id,
    )

    assert res.total_generated == 1
    assert res.grouping_mode == "SECTION_WISE"
    card = res.job_cards[0]
    assert card.section_id == section.id
    assert len(card.items) == 2


# =============================================================================
# Test 4: Idempotency Enforcement
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_idempotency_prevents_duplicate_generation(
    db_session: AsyncSession,
) -> None:
    """Subsequent generation requests on the same day without force_regenerate return existing cards."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "idem")

    target_date = date.today() + timedelta(days=5)
    await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    # First generation
    res1 = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    assert res1.total_generated == 1
    assert res1.job_cards[0].id is not None

    # Second generation without force_regenerate
    res2 = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
            force_regenerate=False,
        ),
        user_id=admin.id,
    )
    # Since existing items were already scheduled, total_generated should be 0 (no new cards created)
    assert res2.total_generated == 0


# =============================================================================
# Test 5: Acknowledgment Transitions & Assignment Sync
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_acknowledgement_synchronizes_assignments(
    db_session: AsyncSession,
) -> None:
    """Acknowledging a job card updates job card status and child assignments."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "ack")

    target_date = date.today() + timedelta(days=6)
    s1, a1 = await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    gen_res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = gen_res.job_cards[0].id

    # Acknowledge
    ack_res = await JobCardService.acknowledge_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        user_id=tech1.id,
    )
    assert ack_res.status == "ACKNOWLEDGED"
    assert ack_res.acknowledged_at is not None

    # Check child assignment status
    await set_tenant_context(db_session, tenant.id)
    assign = await db_session.get(TestAssignment, a1.id)
    assert assign.status == "ACKNOWLEDGED"
    assert assign.acknowledged_at is not None


# =============================================================================
# Test 6: Job Card Cancellation with Reason Catalogue
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_cancellation_with_reason_audit(
    db_session: AsyncSession,
) -> None:
    """Cancels job card with ReasonCatalogue enforcement and cascades to line items."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "cancel")

    target_date = date.today() + timedelta(days=7)
    await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    gen_res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = gen_res.job_cards[0].id

    # Cancellation with invalid reason fails
    with pytest.raises(ValidationError):
        await JobCardService.cancel_job_card(
            db=db_session,
            tenant_id=tenant.id,
            job_card_id=jc_id,
            payload=JobCardCancelRequest(
                reason_id=uuid.uuid4(),
                remarks="Random reason",
            ),
            user_id=admin.id,
        )

    # Valid cancellation
    cancel_res = await JobCardService.cancel_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        payload=JobCardCancelRequest(
            reason_id=reason.id,
            remarks="Sample crushed during preparation",
        ),
        user_id=admin.id,
    )
    assert cancel_res.status == "CANCELLED"
    assert cancel_res.is_active is False
    assert len(cancel_res.items) == 1
    assert cancel_res.items[0].status == "CANCELLED"

    # Cancelling again fails with ConflictError
    with pytest.raises(ConflictError):
        await JobCardService.cancel_job_card(
            db=db_session,
            tenant_id=tenant.id,
            job_card_id=jc_id,
            payload=JobCardCancelRequest(
                reason_id=reason.id,
            ),
            user_id=admin.id,
        )


# =============================================================================
# Test 7: Printable Payload Generation
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_print_payload_traceability(
    db_session: AsyncSession,
) -> None:
    """Printable payload provides full traceability across sample, customer, standard, method, and equipment."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "print")

    target_date = date.today() + timedelta(days=8)
    await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    gen_res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = gen_res.job_cards[0].id

    print_res = await JobCardService.print_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        user_id=tech1.id,
        is_reprint=False,
    )

    assert print_res.job_card_number is not None
    assert print_res.section_name is not None
    assert print_res.technician_name is not None
    assert len(print_res.lines) == 1
    line = print_res.lines[0]
    assert line.test_id_number is not None
    assert line.customer_name is not None
    assert line.material_name is not None
    assert line.test_method is not None
    assert line.test_standard is not None
    assert line.equipment is not None


# =============================================================================
# Test 8: Reprint Tracking & History Logging
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_reprint_counter_and_history(
    db_session: AsyncSession,
) -> None:
    """Printing increments reprint_count and logs audit entries in JobCardHistory."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "rep")

    target_date = date.today() + timedelta(days=9)
    await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    gen_res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = gen_res.job_cards[0].id

    # Print 1 (Initial Print)
    p1 = await JobCardService.print_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        user_id=tech1.id,
        is_reprint=False,
    )
    assert p1.reprint_count == 1
    assert p1.is_reprint is False

    # Print 2 (Reprint)
    p2 = await JobCardService.print_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        user_id=tech1.id,
        is_reprint=True,
        reason="Paper damaged at workstation",
    )
    assert p2.reprint_count == 2
    assert p2.is_reprint is True

    # Check updated card history
    card = await JobCardService.get_job_card(db_session, tenant.id, jc_id)
    assert card.reprint_count == 2
    history_actions = [h.action for h in card.history_entries]
    assert "REPRINTED" in history_actions


# =============================================================================
# Test 9: Daily Celery Batch Generation
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_daily_celery_batch(
    db_session: AsyncSession,
) -> None:
    """Simulates daily scheduled batch run generating job cards for the next day."""
    (
        tenant,
        admin,
        tech1,
        tech2,
        section,
        eq,
        reason,
        rec1,
        rec2,
    ) = await setup_job_card_facility(db_session, "batch")

    tomorrow = date.today() + timedelta(days=1)
    await create_schedule(
        db_session,
        tenant.id,
        rec1,
        section.id,
        tech1.id,
        eq.id,
        tomorrow,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    # Run daily batch
    batch_res = await JobCardService.generate_daily_batch(
        db=db_session,
        tenant_id=tenant.id,
        target_date=tomorrow,
    )
    assert batch_res.total_generated == 1
    assert batch_res.scheduled_date == tomorrow
    assert len(batch_res.job_cards) == 1


# =============================================================================
# Test 10: Multi-Tenant RLS Isolation
# =============================================================================


@pytest.mark.asyncio
async def test_job_card_multi_tenant_rls_isolation(
    db_session: AsyncSession,
) -> None:
    """Job cards generated in Tenant A cannot be retrieved, acknowledged, or cancelled by Tenant B."""
    (
        tenant_a,
        admin_a,
        tech1_a,
        _,
        sec_a,
        eq_a,
        _,
        rec1_a,
        _,
    ) = await setup_job_card_facility(db_session, "rls_a")

    (
        tenant_b,
        admin_b,
        tech1_b,
        _,
        _,
        _,
        _,
        _,
        _,
    ) = await setup_job_card_facility(db_session, "rls_b")

    target_date = date.today() + timedelta(days=10)
    await create_schedule(
        db_session,
        tenant_a.id,
        rec1_a,
        sec_a.id,
        tech1_a.id,
        eq_a.id,
        target_date,
        "09:00",
        "11:00",
    )
    await db_session.commit()

    gen_res = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant_a.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin_a.id,
    )
    card_a_id = gen_res.job_cards[0].id

    # Tenant B tries to retrieve Tenant A's job card
    with pytest.raises(NotFoundError):
        await JobCardService.get_job_card(
            db=db_session,
            tenant_id=tenant_b.id,
            job_card_id=card_a_id,
        )

    # Tenant B tries to acknowledge Tenant A's job card
    with pytest.raises(NotFoundError):
        await JobCardService.acknowledge_job_card(
            db=db_session,
            tenant_id=tenant_b.id,
            job_card_id=card_a_id,
            user_id=tech1_b.id,
        )
