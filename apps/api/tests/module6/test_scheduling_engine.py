"""Part L6.4 Scheduling Engine, Conflict Detection & Calendar Tests.

Verifies:
1. Slot booking, equipment reservation, and technician assignment.
2. Conflict detection for technician overlap.
3. Conflict detection for equipment double-booking.
4. Equipment calibration restriction engine enforcement.
5. Laboratory holiday and technician leave conflict detection.
6. Rescheduling workflow with mandatory reason catalogue validation.
7. Schedule cancellation with resource release and reason enforcement.
8. Calendar feed generation with resource/section views.
9. Multi-tenant RLS isolation.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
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
from app.modules.scheduling.models import (
    EquipmentReservation,
    LaboratoryHoliday,
    ReasonCatalogue,
    SchedulingSettings,
    TechnicianUnavailability,
    TestAssignment,
    TestRecord,
    TestScheduleHistory,
)
from app.modules.scheduling.schedule_schemas import (
    ScheduleConflictCheckRequest,
    TestScheduleCancelRequest,
    TestScheduleCreateRequest,
    TestScheduleRescheduleRequest,
)
from app.modules.scheduling.schedule_service import TestScheduleService
from app.modules.scheduling.test_record_service import TestRecordService
from app.modules.scheduling.test_request_schemas import (
    TestRequestConfirmRequest,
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


async def setup_facility_and_test_record(
    session: AsyncSession,
    suffix: str,
) -> tuple[
    Tenant, User, User, LaboratorySection, Instrument, TestRecord, ReasonCatalogue, ReasonCatalogue
]:
    """Sets up a complete test fixture with active instrument, technician, and confirmed TestRecord."""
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
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s.lower()}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        country="India",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # User 1: Admin / Scheduler
    admin_user = User(
        email=f"admin_{s.lower()}@facility.local",
        normalized_email=f"admin_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(admin_user)

    # User 2: Technician
    tech_user = User(
        email=f"tech_{s.lower()}@facility.local",
        normalized_email=f"tech_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(tech_user)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        code=f"SEC_{rand}",
        name=f"Section {s}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # Equipment / Instrument (active, calibrated for next 180 days)
    instrument = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        section_id=section.id,
        instrument_id=f"EQ-{rand[:6]}",
        name=f"Compression Machine {s}",
        status="ACTIVE",
        is_active=True,
        current_calibration_due=date.today() + timedelta(days=180),
    )
    session.add(instrument)
    await session.flush()

    # Scheduling settings
    sched_settings = SchedulingSettings(
        tenant_id=tenant.id,
        working_days=[1, 2, 3, 4, 5, 6],
        working_hours_start="08:00",
        working_hours_end="19:00",
        enforce_technician_competencies=False,
        allow_conflict_overrides=True,
    )
    session.add(sched_settings)
    await session.flush()

    # Reasons
    reschedule_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"RESCHED_{rand[:6]}",
        title="Customer Requested Postponement",
        category="RESCHEDULE",
        requires_explanation=True,
        is_active=True,
    )
    session.add(reschedule_reason)

    cancel_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"CANCEL_{rand[:6]}",
        title="Specimen Damaged in Transit",
        category="TEST_CANCELLATION",
        requires_explanation=True,
        is_active=True,
    )
    session.add(cancel_reason)
    await session.flush()

    # Master Test & Enabled Test
    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"IS_{rand}",
        name=f"Standard {s}",
        organization="BIS",
        year="2024",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"MTH_{rand}",
        name=f"Method {s}",
    )
    session.add(method)
    await session.flush()

    master_test = MasterTest(
        code=f"TEST_{rand}",
        name=f"Test {s}",
        discipline="CIVIL",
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

    # Customer & Inward
    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST_{rand}",
        name=f"Client {s}",
        customer_type="COMPANY",
        category="CONTRACTOR",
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
        sample_name="Concrete Core Specimen",
        quantity=Decimal("1.00"),
    )
    session.add(inward_item)
    await session.flush()

    sample = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        inward_item_id=inward_item.id,
        sample_number=f"SMP-{s[:6]}-01",
        sample_sub_index=1,
        is_acceptance_approved=True,
    )
    session.add(sample)
    await session.flush()

    req_test = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
    )
    session.add(req_test)
    await session.flush()
    await session.commit()

    # Generate TestRequest and TestRecord
    await set_tenant_context(session, tenant.id)
    test_req = await TestRequestService.create_from_inward(
        db=session,
        tenant_id=tenant.id,
        inward_id=inward.id,
        created_by_id=admin_user.id,
    )

    verify_payload = TestRequestVerifyRequest(
        items=[
            TestRequestVerifyItemPayload(
                item_id=test_req.items[0].id,
                is_sample_suitable=True,
                confirmed_section_id=section.id,
            )
        ]
    )
    await TestRequestService.verify_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=verify_payload,
        user_id=admin_user.id,
    )

    confirm_payload = TestRequestConfirmRequest(item_ids_to_confirm=[test_req.items[0].id])
    await TestRequestService.confirm_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=confirm_payload,
        user_id=admin_user.id,
    )

    records = await TestRecordService.generate_records_from_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        user_id=admin_user.id,
    )

    test_record = (
        (
            await session.execute(
                select(TestRecord).where(
                    TestRecord.id == records[0].id, TestRecord.tenant_id == tenant.id
                )
            )
        )
        .scalars()
        .first()
    )

    return (
        tenant,
        admin_user,
        tech_user,
        section,
        instrument,
        test_record,
        reschedule_reason,
        cancel_reason,
    )


# =============================================================================
# Test 1: Successful Slot Booking & Resource Reservations
# =============================================================================
@pytest.mark.asyncio
async def test_schedule_slot_creation_success(db_session: AsyncSession) -> None:
    """Verifies slot creation, equipment reservation, technician assignment, and status history."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "sched_ok")

    target_date = date.today() + timedelta(days=2)
    payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="09:30",
        end_time="11:00",
        section_id=section.id,
        technician_id=tech.id,
        equipment_id=inst.id,
        schedule_remarks="Carry out 28-day curing test",
    )

    schedule = await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=payload,
        user_id=admin.id,
    )

    assert schedule.id is not None
    assert schedule.status == "SCHEDULED"
    assert schedule.scheduled_date == target_date
    assert schedule.start_time == "09:30"
    assert schedule.end_time == "11:00"
    assert schedule.assigned_technician_id == tech.id
    assert schedule.assigned_equipment_id == inst.id
    assert schedule.expected_duration_minutes == 90

    # Verify TestRecord status updated
    rec_stmt = select(TestRecord).where(TestRecord.id == test_rec.id)
    rec = (await db_session.execute(rec_stmt)).scalars().first()
    assert rec.status == "SCHEDULED"

    # Verify Equipment Reservation
    res_stmt = select(EquipmentReservation).where(
        EquipmentReservation.test_schedule_id == schedule.id
    )
    reservation = (await db_session.execute(res_stmt)).scalars().first()
    assert reservation is not None
    assert reservation.instrument_id == inst.id
    assert reservation.status == "ACTIVE"
    assert reservation.start_time == "09:30"

    # Verify Technician Assignment
    assign_stmt = select(TestAssignment).where(TestAssignment.test_schedule_id == schedule.id)
    assignment = (await db_session.execute(assign_stmt)).scalars().first()
    assert assignment is not None
    assert assignment.technician_id == tech.id
    assert assignment.status == "ASSIGNED"

    # Verify History Entry
    hist_stmt = select(TestScheduleHistory).where(
        TestScheduleHistory.test_schedule_id == schedule.id
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.change_type == "INITIAL_SCHEDULE"


# =============================================================================
# Test 2: Conflict Detection — Technician Overlap
# =============================================================================
@pytest.mark.asyncio
async def test_conflict_technician_overlap(db_session: AsyncSession) -> None:
    """Verifies that an overlapping technician assignment triggers a blocking conflict."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "tech_ovlp")

    target_date = date.today() + timedelta(days=3)
    # Book first slot: 10:00 - 11:30
    payload1 = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="10:00",
        end_time="11:30",
        section_id=section.id,
        technician_id=tech.id,
    )
    await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=payload1,
        user_id=admin.id,
    )

    # Check conflict for overlapping slot: 11:00 - 12:00
    conflict_req = ScheduleConflictCheckRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="11:00",
        end_time="12:00",
        technician_id=tech.id,
        section_id=section.id,
    )
    result = await TestScheduleService.check_conflicts(db_session, tenant.id, conflict_req)

    assert result.has_conflicts is True
    assert result.has_blocking_conflicts is True
    conflict_types = [c.conflict_type for c in result.conflicts]
    assert "TECHNICIAN_OVERLAP" in conflict_types


# =============================================================================
# Test 3: Conflict Detection — Equipment Double-Booking Overlap
# =============================================================================
@pytest.mark.asyncio
async def test_conflict_equipment_overlap(db_session: AsyncSession) -> None:
    """Verifies that double-booking an equipment triggers a blocking conflict."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "eq_ovlp")

    target_date = date.today() + timedelta(days=4)
    # Book first slot: 14:00 - 16:00 on instrument
    payload1 = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="14:00",
        end_time="16:00",
        section_id=section.id,
        equipment_id=inst.id,
    )
    await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=payload1,
        user_id=admin.id,
    )

    # Check conflict for overlapping window: 15:00 - 17:00
    conflict_req = ScheduleConflictCheckRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="15:00",
        end_time="17:00",
        equipment_id=inst.id,
    )
    result = await TestScheduleService.check_conflicts(db_session, tenant.id, conflict_req)

    assert result.has_conflicts is True
    assert result.has_blocking_conflicts is True
    conflict_types = [c.conflict_type for c in result.conflicts]
    assert "EQUIPMENT_OVERLAP" in conflict_types


# =============================================================================
# Test 4: Conflict Detection — Calibration Restriction Engine
# =============================================================================
@pytest.mark.asyncio
async def test_conflict_calibration_restriction(db_session: AsyncSession) -> None:
    """Verifies that expired equipment calibration blocks scheduling."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "calib_exp")

    # Set instrument calibration to expired in the past
    inst.current_calibration_due = date.today() - timedelta(days=5)
    await db_session.flush()
    await db_session.commit()

    conflict_req = ScheduleConflictCheckRequest(
        test_record_id=test_rec.id,
        scheduled_date=date.today(),
        start_time="10:00",
        end_time="11:00",
        equipment_id=inst.id,
    )
    result = await TestScheduleService.check_conflicts(db_session, tenant.id, conflict_req)

    assert result.has_conflicts is True
    assert result.has_blocking_conflicts is True
    conflict_types = [c.conflict_type for c in result.conflicts]
    assert "CALIBRATION_RESTRICTION" in conflict_types

    # Ensure booking attempt fails
    payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=date.today(),
        start_time="10:00",
        end_time="11:00",
        equipment_id=inst.id,
    )
    with pytest.raises(ConflictError) as exc:
        await TestScheduleService.create_schedule(
            db=db_session,
            tenant_id=tenant.id,
            payload=payload,
            user_id=admin.id,
        )
    assert "blocking conflicts" in str(exc.value).lower()


# =============================================================================
# Test 5: Conflict Detection — Laboratory Holiday & Technician Leave
# =============================================================================
@pytest.mark.asyncio
async def test_conflict_holiday_and_leave(db_session: AsyncSession) -> None:
    """Verifies that calendar holidays and scheduled leaves are diagnosed."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "hol_leave")

    target_date = date.today() + timedelta(days=10)

    # 1. Add Laboratory Holiday
    holiday = LaboratoryHoliday(
        tenant_id=tenant.id,
        holiday_date=target_date,
        holiday_name="National Laboratory Day",
        is_half_day=False,
    )
    db_session.add(holiday)

    # 2. Add Technician Leave
    leave_start = datetime.combine(target_date, datetime.min.time(), tzinfo=UTC)
    leave_end = datetime.combine(target_date, datetime.max.time(), tzinfo=UTC)
    leave = TechnicianUnavailability(
        tenant_id=tenant.id,
        user_id=tech.id,
        start_time=leave_start,
        end_time=leave_end,
        unavailability_type="LEAVE",
        reason="Annual vacation",
    )
    db_session.add(leave)
    await db_session.commit()

    conflict_req = ScheduleConflictCheckRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="10:00",
        technician_id=tech.id,
    )
    result = await TestScheduleService.check_conflicts(db_session, tenant.id, conflict_req)

    assert result.has_conflicts is True
    conflict_types = [c.conflict_type for c in result.conflicts]
    assert "LAB_HOLIDAY" in conflict_types
    assert "TECHNICIAN_UNAVAILABLE" in conflict_types


# =============================================================================
# Test 6: Rescheduling Workflow with Mandatory Reason Catalogue
# =============================================================================
@pytest.mark.asyncio
async def test_reschedule_with_reason_success(db_session: AsyncSession) -> None:
    """Verifies rescheduling updates slots, generates revision 2 history, and releases previous reservations."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "resched_ok")

    # Create initial booking
    initial_date = date.today() + timedelta(days=1)
    create_payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=initial_date,
        start_time="10:00",
        end_time="11:30",
        section_id=section.id,
        technician_id=tech.id,
        equipment_id=inst.id,
    )
    sched = await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=create_payload,
        user_id=admin.id,
    )

    # Reschedule to day 5
    new_date = date.today() + timedelta(days=5)
    resched_payload = TestScheduleRescheduleRequest(
        new_scheduled_date=new_date,
        new_start_time="14:00",
        new_end_time="15:30",
        reason_id=resched_r.id,
        remarks="Postponed at client request due to site delay",
    )

    updated = await TestScheduleService.reschedule_test(
        db=db_session,
        tenant_id=tenant.id,
        schedule_id=sched.id,
        payload=resched_payload,
        user_id=admin.id,
    )

    assert updated.status == "RESCHEDULED"
    assert updated.scheduled_date == new_date
    assert updated.start_time == "14:00"
    assert updated.end_time == "15:30"

    # Verify History has 2 entries (INITIAL_SCHEDULE and RESCHEDULE)
    hist_stmt = (
        select(TestScheduleHistory)
        .where(TestScheduleHistory.test_schedule_id == sched.id)
        .order_by(TestScheduleHistory.recorded_at.asc())
    )
    history = (await db_session.execute(hist_stmt)).scalars().all()
    assert len(history) == 2
    assert history[0].change_type == "INITIAL_SCHEDULE"
    assert history[1].change_type == "RESCHEDULE"
    assert history[1].previous_scheduled_date == initial_date
    assert history[1].new_scheduled_date == new_date
    assert history[1].reschedule_reason_id == resched_r.id

    # Verify old equipment reservation was cancelled and new one is active on new date
    res_stmt = (
        select(EquipmentReservation)
        .where(EquipmentReservation.test_schedule_id == sched.id)
        .order_by(EquipmentReservation.created_at.asc())
    )
    reservations = (await db_session.execute(res_stmt)).scalars().all()
    assert len(reservations) == 2
    assert reservations[0].status == "CANCELLED"
    assert reservations[1].status == "ACTIVE"
    assert reservations[1].reservation_date == new_date


# =============================================================================
# Test 7: Rescheduling Without Valid Reason Rejected
# =============================================================================
@pytest.mark.asyncio
async def test_reschedule_invalid_reason_rejected(db_session: AsyncSession) -> None:
    """Verifies that rescheduling without a registered ReasonCatalogue ID raises ValidationError."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "resched_bad")

    create_payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=date.today() + timedelta(days=1),
        start_time="10:00",
        end_time="11:00",
    )
    sched = await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=create_payload,
        user_id=admin.id,
    )

    bogus_reason_id = uuid.uuid4()
    resched_payload = TestScheduleRescheduleRequest(
        new_scheduled_date=date.today() + timedelta(days=2),
        new_start_time="11:00",
        new_end_time="12:00",
        reason_id=bogus_reason_id,
        remarks="Some reason",
    )

    with pytest.raises(ValidationError) as exc:
        await TestScheduleService.reschedule_test(
            db=db_session,
            tenant_id=tenant.id,
            schedule_id=sched.id,
            payload=resched_payload,
            user_id=admin.id,
        )
    assert "invalid or inactive" in str(exc.value).lower()


# =============================================================================
# Test 8: Cancellation with Reason & Resource Deallocation
# =============================================================================
@pytest.mark.asyncio
async def test_cancel_schedule_with_reason(db_session: AsyncSession) -> None:
    """Verifies cancellation releases equipment and technician reservations and updates statuses."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "cancel_ok")

    create_payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=date.today() + timedelta(days=1),
        start_time="14:00",
        end_time="16:00",
        section_id=section.id,
        technician_id=tech.id,
        equipment_id=inst.id,
    )
    sched = await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=create_payload,
        user_id=admin.id,
    )

    cancel_payload = TestScheduleCancelRequest(
        reason_id=cancel_r.id,
        remarks="Client cancelled order because material was rejected on site",
    )

    cancelled = await TestScheduleService.cancel_schedule(
        db=db_session,
        tenant_id=tenant.id,
        schedule_id=sched.id,
        payload=cancel_payload,
        user_id=admin.id,
    )

    assert cancelled.status == "CANCELLED"
    assert cancelled.is_active is False

    # Check reservations released
    res = (
        (
            await db_session.execute(
                select(EquipmentReservation).where(
                    EquipmentReservation.test_schedule_id == sched.id
                )
            )
        )
        .scalars()
        .first()
    )
    assert res.status == "CANCELLED"

    assign = (
        (
            await db_session.execute(
                select(TestAssignment).where(TestAssignment.test_schedule_id == sched.id)
            )
        )
        .scalars()
        .first()
    )
    assert assign.status == "CANCELLED"

    # Check TestRecord status
    rec = (
        (await db_session.execute(select(TestRecord).where(TestRecord.id == test_rec.id)))
        .scalars()
        .first()
    )
    assert rec.status == "CANCELLED"


# =============================================================================
# Test 9: Calendar Feed Aggregation
# =============================================================================
@pytest.mark.asyncio
async def test_calendar_feed_aggregation(db_session: AsyncSession) -> None:
    """Verifies retrieval of structured calendar feed with date filtering and priority badge colors."""
    (
        tenant,
        admin,
        tech,
        section,
        inst,
        test_rec,
        resched_r,
        cancel_r,
    ) = await setup_facility_and_test_record(db_session, "cal_feed")

    target_date = date.today() + timedelta(days=2)
    payload = TestScheduleCreateRequest(
        test_record_id=test_rec.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        section_id=section.id,
        technician_id=tech.id,
        equipment_id=inst.id,
        priority="HIGH",
    )
    await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant.id,
        payload=payload,
        user_id=admin.id,
    )

    feed = await TestScheduleService.get_calendar_feed(
        db=db_session,
        tenant_id=tenant.id,
        date_from=date.today(),
        date_to=date.today() + timedelta(days=7),
        section_id=section.id,
    )

    assert feed.total_events >= 1
    event = feed.events[0]
    assert event.date == target_date.isoformat()
    assert event.section_id == section.id
    assert event.technician_id == tech.id
    assert event.equipment_id == inst.id
    assert event.priority == "HIGH"
    assert event.priority_color is not None


# =============================================================================
# Test 10: Multi-tenant RLS Isolation on Schedules
# =============================================================================
@pytest.mark.asyncio
async def test_schedule_multitenant_rls_isolation(db_session: AsyncSession) -> None:
    """Verifies that schedules are strictly invisible to other tenants."""
    (
        tenant1,
        admin1,
        tech1,
        sec1,
        inst1,
        rec1,
        resched1,
        cancel1,
    ) = await setup_facility_and_test_record(db_session, "rls_t1")
    (
        tenant2,
        admin2,
        tech2,
        sec2,
        inst2,
        rec2,
        resched2,
        cancel2,
    ) = await setup_facility_and_test_record(db_session, "rls_t2")

    # Create schedule in Tenant 1
    sched1 = await TestScheduleService.create_schedule(
        db=db_session,
        tenant_id=tenant1.id,
        payload=TestScheduleCreateRequest(
            test_record_id=rec1.id,
            scheduled_date=date.today() + timedelta(days=2),
            start_time="10:00",
            end_time="11:00",
        ),
        user_id=admin1.id,
    )

    # Tenant 2 cannot access Tenant 1's schedule
    await set_tenant_context(db_session, tenant2.id)
    with pytest.raises(NotFoundError):
        await TestScheduleService.get_schedule(db_session, tenant2.id, sched1.id)
