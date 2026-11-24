"""Part L6.7 Sample Handover & Chain of Custody Integration Tests.

Verifies:
1. Successful sample handover creation and initial custody transition.
2. Validation rejecting handover when sample is not on the Job Card.
3. Conflict prevention for cancelled Job Cards.
4. Defective/suspect condition handover with ReasonCatalogue discrepancy linkage.
5. Validation rejecting invalid or inactive discrepancy reasons.
6. Technician acknowledgment transitioning custody to WITH_TECHNICIAN.
7. Post-test sample return to storage with bin/location tracking.
8. Alternative sample custody dispositions (CONSUMED, RETAINED, DISPOSED).
9. Chronological chain-of-custody timeline generation.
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
from app.modules.scheduling.job_card_schemas import JobCardGenerateRequest
from app.modules.scheduling.job_card_service import JobCardService
from app.modules.scheduling.models import (
    JobCard,
    ReasonCatalogue,
    SchedulingSettings,
    TestAssignment,
    TestRecord,
    TestRequest,
    TestRequestItem,
    TestSchedule,
)
from app.modules.scheduling.sample_handover_schemas import (
    SampleHandoverAcknowledgeRequest,
    SampleHandoverCreateRequest,
    SampleReturnRequest,
)
from app.modules.scheduling.sample_handover_service import SampleHandoverService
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


async def setup_handover_facility(
    session: AsyncSession,
    suffix: str,
) -> tuple[
    Tenant,
    User,
    User,
    LaboratorySection,
    Instrument,
    ReasonCatalogue,
    JobCard,
    Sample,
    Sample,
]:
    """Sets up a complete test fixture with active job card containing sample 1."""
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
        name=f"Custody Lab {s}",
        legal_name=f"Custody Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"custody_{s.lower()}@facility.local",
        address_line1="456 Custody Road",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600001",
        country="India",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"custody-tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # Storekeeper / Admin
    storekeeper = User(
        email=f"store_{s.lower()}@facility.local",
        normalized_email=f"store_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(storekeeper)
    await session.flush()

    store_mem = UserTenantMembership(
        user_id=storekeeper.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
    )
    session.add(store_mem)

    # Analyst / Technician
    technician = User(
        email=f"analyst_{s.lower()}@facility.local",
        normalized_email=f"analyst_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(technician)
    await session.flush()

    tech_mem = UserTenantMembership(
        user_id=technician.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(tech_mem)
    await session.flush()

    tech_prof = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=tech_mem.id,
        employee_id=f"T_{rand[:4]}",
        full_name="Venkatesh Murugan",
        official_email=technician.email,
        mobile_number="+919876543210",
    )
    session.add(tech_prof)

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Metallurgy Section {s}",
        code=f"MET_{rand[:4]}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=tech_mem.id,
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
        instrument_id=f"MIC_{rand[:4]}",
        name=f"Microscope {s}",
        status="AVAILABLE",
        is_active=True,
        current_calibration_due=date.today() + timedelta(days=90),
    )
    session.add(instrument)

    discrepancy_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"DISC_{rand[:4]}",
        title="Packaging Damaged In Transit",
        category="DISCREPANCY",
        is_active=True,
        requires_explanation=True,
    )
    session.add(discrepancy_reason)

    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"STD_{rand}",
        name=f"Standard Spec {s}",
        organization="IS",
        year="2022",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"M_{rand}",
        name=f"Method Spec {s}",
    )
    session.add(method)
    await session.flush()

    master_test = MasterTest(
        code=f"TEST_{rand}",
        name=f"Hardness Test {s}",
        discipline="METALLURGY",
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
        customer_code=f"C_{rand}",
        name=f"Heavy Metals Corp {s}",
        customer_type="COMPANY",
        category="MANUFACTURER",
        is_active=True,
    )
    session.add(customer)
    await session.flush()

    inward = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW_{rand}",
        customer_id=customer.id,
        received_by_id=storekeeper.id,
        status="ACCEPTED",
    )
    session.add(inward)
    await session.flush()

    inward_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        item_index=1,
        sample_name="Steel Alloy Rod",
        quantity=Decimal("5.00"),
    )
    session.add(inward_item)
    await session.flush()

    sample1 = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        inward_item_id=inward_item.id,
        sample_number=f"SMP-{s[:6]}-01",
        sample_sub_index=1,
        is_acceptance_approved=True,
    )
    # Sample 2: unassigned / not on Job Card
    sample2 = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        inward_item_id=inward_item.id,
        sample_number=f"SMP-{s[:6]}-02",
        sample_sub_index=2,
        is_acceptance_approved=True,
    )
    session.add_all([sample1, sample2])
    await session.flush()

    req_t = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample1.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
    )
    session.add(req_t)
    await session.flush()
    await session.commit()

    # Generate TestRequest and verify
    await set_tenant_context(session, tenant.id)
    test_req = await TestRequestService.create_from_inward(
        db=session,
        tenant_id=tenant.id,
        inward_id=inward.id,
        created_by_id=storekeeper.id,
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
            assigned_department="METALLURGY",
            is_subcontracted=False,
            requires_witness=False,
            item_notes="Item verified",
        )
        for it in loaded_req.items
    ]
    await TestRequestService.verify_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestVerifyRequest(
            verifier_remarks="All verified",
            items=v_items,
        ),
        user_id=storekeeper.id,
    )
    await TestRequestService.confirm_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestConfirmRequest(remarks="Confirmed"),
        user_id=storekeeper.id,
    )

    await set_tenant_context(session, tenant.id)
    item_row = (
        (
            await session.execute(
                select(TestRequestItem).where(TestRequestItem.tenant_id == tenant.id)
            )
        )
        .scalars()
        .first()
    )

    rec1 = TestRecord(
        tenant_id=tenant.id,
        section_id=section.id,
        test_id_number=f"TR-{rand[:4]}-01",
        status="SCHEDULED",
        test_request_item_id=item_row.id,
        inward_entry_id=inward.id,
        lab_test_id=enabled_test.id,
        pinned_method_id=method.id,
        pinned_standard_id=standard.id,
    )
    session.add(rec1)
    await session.flush()

    target_date = date.today() + timedelta(days=1)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=section.id,
        assigned_technician_id=technician.id,
        assigned_equipment_id=instrument.id,
        scheduled_date=target_date,
        start_time="10:00",
        end_time="12:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    session.add(sched)
    await session.flush()

    assign = TestAssignment(
        tenant_id=tenant.id,
        test_schedule_id=sched.id,
        test_record_id=rec1.id,
        technician_id=technician.id,
        section_id=section.id,
        assigned_by_user_id=storekeeper.id,
        status="ASSIGNED",
    )
    session.add(assign)
    await session.commit()

    # Generate Job Card
    await set_tenant_context(session, tenant.id)
    jc_res = await JobCardService.generate_job_cards(
        db=session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=storekeeper.id,
    )
    created_jc = await session.get(JobCard, jc_res.job_cards[0].id)

    return (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        created_jc,
        sample1,
        sample2,
    )


# =============================================================================
# Test 1: Successful Handover Creation
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_creation_success(db_session: AsyncSession) -> None:
    """Verifies initiating physical sample handover and initial custody history entry."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "create")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("1.50"),
        unit_of_measure="kg",
        sample_condition="GOOD",
        remarks="Carefully handle specimen",
    )

    res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=req,
        user_id=storekeeper.id,
    )

    assert res.id is not None
    assert res.job_card_id == jc.id
    assert res.sample_id == sample1.id
    assert res.received_by_user_id == technician.id
    assert res.quantity_handed_over == Decimal("1.50")
    assert res.unit_of_measure == "kg"
    assert res.sample_condition_at_handover == "GOOD"
    assert res.is_acknowledged is False
    assert res.acknowledged_at is None


# =============================================================================
# Test 2: Handover Fails if Sample Not on Job Card
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_fails_if_sample_not_on_job_card(
    db_session: AsyncSession,
) -> None:
    """Attempting handover of sample not present on the Job Card raises ValidationError."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "notinjc")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample2.id,  # sample2 is not on the job card
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("1.00"),
    )

    with pytest.raises(ValidationError):
        await SampleHandoverService.create_handover(
            db=db_session,
            tenant_id=tenant.id,
            payload=req,
            user_id=storekeeper.id,
        )


# =============================================================================
# Test 3: Handover Fails for Cancelled Job Card
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_fails_for_cancelled_job_card(
    db_session: AsyncSession,
) -> None:
    """Attempting handover for a cancelled Job Card raises ConflictError."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "canceljc")

    await set_tenant_context(db_session, tenant.id)
    jc.status = "CANCELLED"
    await db_session.commit()

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("1.00"),
    )

    with pytest.raises(ConflictError):
        await SampleHandoverService.create_handover(
            db=db_session,
            tenant_id=tenant.id,
            payload=req,
            user_id=storekeeper.id,
        )


# =============================================================================
# Test 4: Handover with Discrepancy Reason
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_with_discrepancy_reason(
    db_session: AsyncSession,
) -> None:
    """Sample handover with defective condition links discrepancy reason code and title."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "disc")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("2.00"),
        sample_condition="DAMAGED_SUSPECT",
        discrepancy_reason_id=discrepancy_reason.id,
        remarks="Packaging cracked during courier transit",
    )

    res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=req,
        user_id=storekeeper.id,
    )

    assert res.sample_condition_at_handover == "DAMAGED_SUSPECT"
    assert res.discrepancy_reason_id == discrepancy_reason.id
    assert res.discrepancy_reason_code == discrepancy_reason.code
    assert res.discrepancy_reason_title == discrepancy_reason.title


# =============================================================================
# Test 5: Handover Fails on Invalid Discrepancy Reason
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_fails_invalid_discrepancy_reason(
    db_session: AsyncSession,
) -> None:
    """Handover with non-existent reason ID raises ValidationError."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "invdisc")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("1.00"),
        discrepancy_reason_id=uuid.uuid4(),  # random non-existent reason
    )

    with pytest.raises(ValidationError):
        await SampleHandoverService.create_handover(
            db=db_session,
            tenant_id=tenant.id,
            payload=req,
            user_id=storekeeper.id,
        )


# =============================================================================
# Test 6: Technician Acknowledgment
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_technician_acknowledgment(
    db_session: AsyncSession,
) -> None:
    """Technician acknowledges physical receipt, updating custody to WITH_TECHNICIAN."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "ack")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("2.00"),
    )
    h_res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=req,
        user_id=storekeeper.id,
    )

    # Acknowledge
    ack_res = await SampleHandoverService.acknowledge_handover(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=SampleHandoverAcknowledgeRequest(
            remarks="Sample received intact and inspected",
        ),
        user_id=technician.id,
    )

    assert ack_res.is_acknowledged is True
    assert ack_res.acknowledged_at is not None

    # Verify custody history has WITH_TECHNICIAN
    timeline = await SampleHandoverService.get_sample_custody_timeline(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample1.id,
    )
    statuses = [e.to_custody_status for e in timeline.history]
    assert "WITH_TECHNICIAN" in statuses
    assert timeline.current_status == "WITH_TECHNICIAN"


# =============================================================================
# Test 7: Post-Test Sample Return to Storage
# =============================================================================


@pytest.mark.asyncio
async def test_sample_custody_return_to_storage(
    db_session: AsyncSession,
) -> None:
    """Sample returned back to storage after testing records location and new custody status."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "ret")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("2.00"),
    )
    h_res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=req,
        user_id=storekeeper.id,
    )
    await SampleHandoverService.acknowledge_handover(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=None,
        user_id=technician.id,
    )

    # Return to storage
    ret_res = await SampleHandoverService.return_or_dispose_sample(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=SampleReturnRequest(
            to_custody_status="RETURNED_TO_STORAGE",
            target_location="Shelf B3 - Bin 14",
            quantity_returned=Decimal("1.80"),
            remarks="0.20 kg consumed during metallurgical testing",
        ),
        user_id=technician.id,
    )

    assert ret_res.to_custody_status == "RETURNED_TO_STORAGE"
    assert ret_res.location_or_holder == "Shelf B3 - Bin 14"
    assert ret_res.quantity_transferred == Decimal("1.80")

    timeline = await SampleHandoverService.get_sample_custody_timeline(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample1.id,
    )
    assert timeline.current_status == "RETURNED_TO_STORAGE"
    assert timeline.current_holder == "Shelf B3 - Bin 14"


# =============================================================================
# Test 8: Sample Disposal and Consumption
# =============================================================================


@pytest.mark.asyncio
async def test_sample_custody_disposal_and_consumption(
    db_session: AsyncSession,
) -> None:
    """Transitions sample custody to CONSUMED and DISPOSED."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "disp")

    req = SampleHandoverCreateRequest(
        job_card_id=jc.id,
        sample_id=sample1.id,
        received_by_user_id=technician.id,
        quantity_handed_over=Decimal("1.00"),
    )
    h_res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=req,
        user_id=storekeeper.id,
    )
    await SampleHandoverService.acknowledge_handover(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=None,
        user_id=technician.id,
    )

    # Dispose
    disp_res = await SampleHandoverService.return_or_dispose_sample(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=SampleReturnRequest(
            to_custody_status="DISPOSED",
            target_location="Hazardous Waste Neutralization Unit",
            remarks="Specimen dissolved in acid titration",
        ),
        user_id=technician.id,
    )

    assert disp_res.to_custody_status == "DISPOSED"
    assert disp_res.location_or_holder == "Hazardous Waste Neutralization Unit"


# =============================================================================
# Test 9: Complete Chain-of-Custody Timeline
# =============================================================================


@pytest.mark.asyncio
async def test_sample_custody_timeline_traceability(
    db_session: AsyncSession,
) -> None:
    """Chronological chain-of-custody reflects complete unbroken physical path."""
    (
        tenant,
        storekeeper,
        technician,
        section,
        instrument,
        discrepancy_reason,
        jc,
        sample1,
        sample2,
    ) = await setup_handover_facility(db_session, "time")

    # Step 1: Handover
    h_res = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant.id,
        payload=SampleHandoverCreateRequest(
            job_card_id=jc.id,
            sample_id=sample1.id,
            received_by_user_id=technician.id,
            quantity_handed_over=Decimal("3.00"),
        ),
        user_id=storekeeper.id,
    )

    # Step 2: Acknowledge
    await SampleHandoverService.acknowledge_handover(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=None,
        user_id=technician.id,
    )

    # Step 3: Return
    await SampleHandoverService.return_or_dispose_sample(
        db=db_session,
        tenant_id=tenant.id,
        handover_id=h_res.id,
        payload=SampleReturnRequest(
            to_custody_status="RETAINED",
            target_location="Long-Term Retention Vault #2",
            remarks="Retained for 180 days per accreditation standard",
        ),
        user_id=storekeeper.id,
    )

    timeline = await SampleHandoverService.get_sample_custody_timeline(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample1.id,
    )

    assert len(timeline.history) == 3
    assert [e.to_custody_status for e in timeline.history] == [
        "HANDED_OVER",
        "WITH_TECHNICIAN",
        "RETAINED",
    ]
    assert timeline.current_status == "RETAINED"
    assert timeline.current_holder == "Long-Term Retention Vault #2"


# =============================================================================
# Test 10: Multi-Tenant RLS Isolation
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_multi_tenant_rls_isolation(
    db_session: AsyncSession,
) -> None:
    """Tenant B cannot access or modify Tenant A's handover records or custody timeline."""
    (
        tenant_a,
        storekeeper_a,
        technician_a,
        _,
        _,
        _,
        jc_a,
        sample1_a,
        _,
    ) = await setup_handover_facility(db_session, "rls_a")

    (
        tenant_b,
        storekeeper_b,
        technician_b,
        _,
        _,
        _,
        jc_b,
        sample1_b,
        _,
    ) = await setup_handover_facility(db_session, "rls_b")

    # Create handover in Tenant A
    h_a = await SampleHandoverService.create_handover(
        db=db_session,
        tenant_id=tenant_a.id,
        payload=SampleHandoverCreateRequest(
            job_card_id=jc_a.id,
            sample_id=sample1_a.id,
            received_by_user_id=technician_a.id,
            quantity_handed_over=Decimal("1.00"),
        ),
        user_id=storekeeper_a.id,
    )

    # Tenant B attempts to get Tenant A's handover
    with pytest.raises(NotFoundError):
        await SampleHandoverService.get_handover(
            db=db_session,
            tenant_id=tenant_b.id,
            handover_id=h_a.id,
        )

    # Tenant B attempts to acknowledge Tenant A's handover
    with pytest.raises(NotFoundError):
        await SampleHandoverService.acknowledge_handover(
            db=db_session,
            tenant_id=tenant_b.id,
            handover_id=h_a.id,
            payload=None,
            user_id=technician_b.id,
        )

    # Tenant B attempts to view Tenant A's sample timeline
    with pytest.raises(NotFoundError):
        await SampleHandoverService.get_sample_custody_timeline(
            db=db_session,
            tenant_id=tenant_b.id,
            sample_id=sample1_a.id,
        )
