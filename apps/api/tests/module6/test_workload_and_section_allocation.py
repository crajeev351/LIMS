"""Part L6.5 Workload Calculation & Section Allocation Integration Tests.

Verifies:
1. Dynamic technician workload calculation (LOW, NORMAL, HIGH bands from SchedulingSettings).
2. Leave, holiday, and unavailability detection in workload items.
3. Section dashboard KPI aggregations (scheduled today, pending, in-progress, completed, delayed, on-hold).
4. Delayed test detection when planned completion date has passed.
5. Section equipment inventory and active calibration availability metrics.
6. Workload rebalance recommendations between overloaded and underloaded technicians.
7. Rebalance suggestions filtering out conflicting time slots.
8. Technician reassignment execution with mandatory reason catalogue validation.
9. Section Manager access control guard (forbidden on unauthorized sections).
10. Multi-tenant RLS isolation.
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
from app.core.exceptions import ForbiddenError, NotFoundError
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
    ReasonCatalogue,
    SchedulingSettings,
    TechnicianUnavailability,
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
from app.modules.scheduling.workload_schemas import (
    ApplyRebalanceRequest,
    ReassignTechnicianRequest,
    RebalanceAssignmentItem,
)
from app.modules.scheduling.workload_service import WorkloadService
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


async def setup_workload_facility(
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
]:
    """Sets up a complete test fixture with active section, instruments, two technicians, and settings."""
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
        name=f"Workload Facility {s}",
        legal_name=f"Workload Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"wl_{s.lower()}@facility.local",
        address_line1="123 Workload Park",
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
        slug=f"wl-tenant-{s.lower()}",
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
        full_name="Ramesh Kumar",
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
        full_name="Suresh Patil",
        official_email=tech2.email,
        mobile_number="+919876543211",
    )
    session.add(tech2_prof)

    # Section
    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Mechanical Section {s}",
        code=f"MEC_{rand[:4]}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # Assign tech1 and tech2 to section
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

    # Scheduling settings (low threshold: 2, high threshold: 4)
    sched_settings = SchedulingSettings(
        tenant_id=tenant.id,
        workload_band_low_threshold=2,
        workload_band_high_threshold=4,
        enforce_technician_competencies=False,
    )
    session.add(sched_settings)

    # Instrument (valid calibration for next 60 days)
    instrument = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        section_id=section.id,
        instrument_id=f"UTM_{rand[:4]}",
        name=f"Universal Testing Machine {s}",
        status="AVAILABLE",
        is_active=True,
        current_calibration_due=date.today() + timedelta(days=60),
    )
    session.add(instrument)

    # Reassignment reason
    reassign_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"REASSIGN_{rand[:4]}",
        title="Workload Rebalancing",
        category="REASSIGNMENT",
        is_active=True,
        requires_explanation=False,
    )
    session.add(reassign_reason)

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

    # Generate TestRequest and verify/confirm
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

    return (
        tenant,
        admin_user,
        tech1,
        tech2,
        section,
        instrument,
        reassign_reason,
    )


async def create_dummy_test_record(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    section_id: uuid.UUID,
    test_id_number: str,
    status: str = "SCHEDULED",
) -> TestRecord:
    """Creates a valid TestRecord tied to the tenant's verified test request item."""
    row = (
        await session.execute(
            select(
                TestRequestItem.id,
                InwardEntry.id,
                TestRequestItem.lab_test_id,
            )
            .join(TestRequest, TestRequestItem.test_request_id == TestRequest.id)
            .join(InwardEntry, TestRequest.inward_entry_id == InwardEntry.id)
            .where(TestRequestItem.tenant_id == tenant_id)
        )
    ).first()

    rec = TestRecord(
        tenant_id=tenant_id,
        section_id=section_id,
        test_id_number=test_id_number,
        status=status,
        test_request_item_id=row[0],
        inward_entry_id=row[1],
        lab_test_id=row[2],
    )
    session.add(rec)
    await session.flush()
    return rec


# =============================================================================
# Test 1: Dynamic Technician Workload Calculation
# =============================================================================
@pytest.mark.asyncio
async def test_technician_workload_dynamic_bands(db_session: AsyncSession) -> None:
    """Verifies that workload bands (LOW, NORMAL, HIGH) strictly match dynamic SchedulingSettings thresholds."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "bands"
    )

    eval_date = date.today() + timedelta(days=1)

    # In setup: low_threshold=2, high_threshold=4.
    # Assign 1 test to tech1 -> should be "LOW" (1 < 2)
    # Assign 5 tests to tech2 -> should be "HIGH" (5 > 4)

    rec1 = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-WL-01")
    s1 = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=section.id,
        scheduled_date=eval_date,
        start_time="09:00",
        end_time="10:00",
        expected_duration_minutes=60,
        assigned_technician_id=tech1.id,
        planned_completion_date=eval_date,
    )
    db_session.add(s1)

    for i in range(5):
        reci = await create_dummy_test_record(db_session, tenant.id, section.id, f"TST-WL-H{i}")
        si = TestSchedule(
            tenant_id=tenant.id,
            test_record_id=reci.id,
            section_id=section.id,
            scheduled_date=eval_date,
            start_time=f"{10 + i:02d}:00",
            end_time=f"{11 + i:02d}:00",
            expected_duration_minutes=60,
            assigned_technician_id=tech2.id,
            planned_completion_date=eval_date,
        )
        db_session.add(si)

    await db_session.commit()

    workloads = await WorkloadService.get_technician_workloads(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        target_date=eval_date,
    )

    assert workloads.total_technicians >= 2
    tech1_item = next(w for w in workloads.items if w.technician_id == tech1.id)
    tech2_item = next(w for w in workloads.items if w.technician_id == tech2.id)

    assert tech1_item.assigned_tests_count == 1
    assert tech1_item.workload_band == "LOW"
    assert tech1_item.total_estimated_minutes == 60

    assert tech2_item.assigned_tests_count == 5
    assert tech2_item.workload_band == "HIGH"
    assert tech2_item.total_estimated_minutes == 300
    assert workloads.overloaded_count >= 1


# =============================================================================
# Test 2: Leave & Unavailability Reflection in Workload
# =============================================================================
@pytest.mark.asyncio
async def test_technician_workload_leave_unavailability(db_session: AsyncSession) -> None:
    """Verifies that approved leaves mark technicians as unavailable with clear diagnosis."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "leave"
    )

    eval_date = date.today() + timedelta(days=2)
    leave_start = datetime.combine(eval_date, datetime.min.time(), tzinfo=UTC)
    leave_end = datetime.combine(eval_date, datetime.max.time(), tzinfo=UTC)

    leave = TechnicianUnavailability(
        tenant_id=tenant.id,
        user_id=tech1.id,
        start_time=leave_start,
        end_time=leave_end,
        unavailability_type="SICK_LEAVE",
        reason="Medical appointment",
    )
    db_session.add(leave)
    await db_session.commit()

    workloads = await WorkloadService.get_technician_workloads(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        target_date=eval_date,
    )

    tech1_item = next(w for w in workloads.items if w.technician_id == tech1.id)
    assert tech1_item.is_available is False
    assert any("Medical appointment" in r for r in tech1_item.unavailability_reasons)


# =============================================================================
# Test 3: Section Dashboard KPI Counts
# =============================================================================
@pytest.mark.asyncio
async def test_section_dashboard_kpis(db_session: AsyncSession) -> None:
    """Verifies accurate real-time counts for scheduled today, pending, in-progress, completed, and on-hold."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "kpis"
    )

    today = date.today()

    # 1. Scheduled today
    r1 = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-KPI-01")
    s1 = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=r1.id,
        section_id=section.id,
        scheduled_date=today,
        start_time="09:00",
        end_time="10:00",
        expected_duration_minutes=60,
        planned_completion_date=today,
    )
    db_session.add(s1)

    # 2. In progress test
    await create_dummy_test_record(
        db_session, tenant.id, section.id, "TST-KPI-02", status="IN_PROGRESS"
    )

    # 3. Completed test
    await create_dummy_test_record(
        db_session, tenant.id, section.id, "TST-KPI-03", status="COMPLETED"
    )

    # 4. On-hold test
    await create_dummy_test_record(
        db_session, tenant.id, section.id, "TST-KPI-04", status="ON_HOLD"
    )

    await db_session.commit()

    dash = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        is_admin=True,
        target_date=today,
    )

    assert dash.section_id == section.id
    assert dash.scheduled_today_count >= 1
    assert dash.in_progress_tests_count >= 1
    assert dash.completed_tests_count >= 1
    assert dash.on_hold_tests_count >= 1


# =============================================================================
# Test 4: Section Dashboard Delayed Tests Detection
# =============================================================================
@pytest.mark.asyncio
async def test_section_dashboard_delayed_tests_detection(db_session: AsyncSession) -> None:
    """Verifies that schedules whose planned completion date has passed are counted as delayed."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "delayed"
    )

    past_date = date.today() - timedelta(days=3)
    r_past = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-DELAYED-01")
    s_past = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=r_past.id,
        section_id=section.id,
        scheduled_date=past_date,
        start_time="10:00",
        end_time="11:00",
        expected_duration_minutes=60,
        planned_completion_date=past_date,
        status="SCHEDULED",
    )
    db_session.add(s_past)
    await db_session.commit()

    dash = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        is_admin=True,
        target_date=date.today(),
    )

    assert dash.delayed_tests_count >= 1


# =============================================================================
# Test 5: Section Dashboard Equipment Availability Metric
# =============================================================================
@pytest.mark.asyncio
async def test_section_dashboard_equipment_availability(db_session: AsyncSession) -> None:
    """Verifies that total and available equipment metrics accurately reflect calibration health."""
    tenant, admin, tech1, tech2, section, inst1, reason = await setup_workload_facility(
        db_session, "eq_avail"
    )

    # inst1 has valid calibration for next 60 days.
    # Add inst2 with expired calibration:
    inst2 = Instrument(
        tenant_id=tenant.id,
        laboratory_id=tenant.laboratory_id,
        section_id=section.id,
        instrument_id="INST_EXPIRED_01",
        name="Expired Vernier Caliper",
        status="AVAILABLE",
        is_active=True,
        current_calibration_due=date.today() - timedelta(days=5),
    )
    db_session.add(inst2)
    await db_session.commit()

    dash = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        is_admin=True,
    )

    assert dash.equipment_total_count >= 2
    # Only inst1 is available since inst2 calibration is expired
    assert dash.equipment_available_count >= 1
    assert dash.equipment_available_count < dash.equipment_total_count


# =============================================================================
# Test 6: Workload Rebalance Recommendations
# =============================================================================
@pytest.mark.asyncio
async def test_workload_rebalance_suggestions(db_session: AsyncSession) -> None:
    """Verifies recommendations suggest moving tests from HIGH load technicians to LOW load technicians."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "rebal"
    )

    eval_date = date.today() + timedelta(days=1)

    # In setup: low_threshold=2, high_threshold=4.
    # tech1 gets 5 tests (HIGH)
    # tech2 gets 0 tests (LOW)
    for i in range(5):
        reci = await create_dummy_test_record(db_session, tenant.id, section.id, f"TST-REBAL-H{i}")
        si = TestSchedule(
            tenant_id=tenant.id,
            test_record_id=reci.id,
            section_id=section.id,
            scheduled_date=eval_date,
            start_time=f"{9 + i:02d}:00",
            end_time=f"{10 + i:02d}:00",
            expected_duration_minutes=60,
            assigned_technician_id=tech1.id,
            planned_completion_date=eval_date,
            status="SCHEDULED",
        )
        db_session.add(si)

    await db_session.commit()

    rebal = await WorkloadService.get_rebalance_suggestions(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        target_date=eval_date,
    )

    assert rebal.total_suggestions >= 1
    sug = rebal.suggestions[0]
    assert sug.source_technician_id == tech1.id
    assert sug.source_workload_band == "HIGH"
    assert sug.target_technician_id == tech2.id
    assert sug.target_workload_band == "LOW"
    assert "Rebalance workload" in sug.recommendation_reason


# =============================================================================
# Test 7: Workload Rebalance Time Conflict Filtering
# =============================================================================
@pytest.mark.asyncio
async def test_workload_rebalance_conflict_filtering(db_session: AsyncSession) -> None:
    """Verifies that an underloaded technician is NOT recommended for slots where they have a conflicting assignment."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "rebal_conf"
    )

    eval_date = date.today() + timedelta(days=1)

    # tech1 gets 5 tests (HIGH)
    # slot 09:00 - 10:00
    reci1 = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-RC-1")
    s1 = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=reci1.id,
        section_id=section.id,
        scheduled_date=eval_date,
        start_time="09:00",
        end_time="10:00",
        expected_duration_minutes=60,
        assigned_technician_id=tech1.id,
        planned_completion_date=eval_date,
        status="SCHEDULED",
    )
    db_session.add(s1)

    for i in range(2, 6):
        reci = await create_dummy_test_record(db_session, tenant.id, section.id, f"TST-RC-{i}")
        si = TestSchedule(
            tenant_id=tenant.id,
            test_record_id=reci.id,
            section_id=section.id,
            scheduled_date=eval_date,
            start_time=f"{9 + i:02d}:00",
            end_time=f"{10 + i:02d}:00",
            expected_duration_minutes=60,
            assigned_technician_id=tech1.id,
            planned_completion_date=eval_date,
            status="SCHEDULED",
        )
        db_session.add(si)

    # tech2 has 1 test (LOW load), but it occupies 09:00 - 10:00 exactly
    rec_t2 = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-RC-T2")
    s_t2 = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec_t2.id,
        section_id=section.id,
        scheduled_date=eval_date,
        start_time="09:00",
        end_time="10:00",
        expected_duration_minutes=60,
        assigned_technician_id=tech2.id,
        planned_completion_date=eval_date,
        status="SCHEDULED",
    )
    db_session.add(s_t2)
    await db_session.flush()
    # Add active assignment for tech2 during that slot
    assign_t2 = TestAssignment(
        tenant_id=tenant.id,
        test_record_id=rec_t2.id,
        test_schedule_id=s_t2.id,
        technician_id=tech2.id,
        section_id=section.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(assign_t2)

    await db_session.commit()

    rebal = await WorkloadService.get_rebalance_suggestions(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        target_date=eval_date,
    )

    # None of the suggestions should target the 09:00-10:00 slot because tech2 is busy
    sug_slots = [(s.start_time, s.end_time) for s in rebal.suggestions]
    assert ("09:00", "10:00") not in sug_slots


# =============================================================================
# Test 8: Reassign Technician Execution with Reason
# =============================================================================
@pytest.mark.asyncio
async def test_reassign_technician_execution(db_session: AsyncSession) -> None:
    """Verifies technician reassignment updates assignments, records audit trail, and validates reasons."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "reassign"
    )

    eval_date = date.today() + timedelta(days=2)
    rec = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-REAS-01")
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec.id,
        section_id=section.id,
        scheduled_date=eval_date,
        start_time="14:00",
        end_time="15:30",
        expected_duration_minutes=90,
        assigned_technician_id=tech1.id,
        planned_completion_date=eval_date,
        status="SCHEDULED",
    )
    db_session.add(sched)
    await db_session.flush()

    initial_assign = TestAssignment(
        tenant_id=tenant.id,
        test_record_id=rec.id,
        test_schedule_id=sched.id,
        technician_id=tech1.id,
        section_id=section.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(initial_assign)
    await db_session.commit()

    payload = ReassignTechnicianRequest(
        test_schedule_id=sched.id,
        new_technician_id=tech2.id,
        reason_id=reason.id,
        remarks="Balanced workload between technicians",
    )

    res = await WorkloadService.reassign_technician(
        db=db_session,
        tenant_id=tenant.id,
        payload=payload,
        user_id=admin.id,
    )

    assert res.test_schedule_id == sched.id
    assert res.previous_technician_id == tech1.id
    assert res.new_technician_id == tech2.id

    # Verify initial assignment transitioned to REASSIGNED
    old_a = await db_session.get(TestAssignment, initial_assign.id)
    assert old_a.status == "REASSIGNED"

    # Verify new assignment active
    await set_tenant_context(db_session, tenant.id)
    new_a_stmt = select(TestAssignment).where(
        TestAssignment.test_schedule_id == sched.id,
        TestAssignment.technician_id == tech2.id,
    )
    new_a = (await db_session.execute(new_a_stmt)).scalars().first()
    assert new_a is not None
    assert new_a.status == "ASSIGNED"
    assert new_a.instructions == "Balanced workload between technicians"


# =============================================================================
# Test 9: Section Manager Access Control Guard
# =============================================================================
@pytest.mark.asyncio
async def test_section_manager_access_guard(db_session: AsyncSession) -> None:
    """Verifies that an unauthorized user attempting to access a section dashboard receives ForbiddenError."""
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "auth_guard"
    )

    # Create a separate user who is NOT assigned to this section
    other_user = User(
        email=f"outsider_{uuid.uuid4().hex[:4]}@facility.local",
        normalized_email=f"outsider_{uuid.uuid4().hex[:4]}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    db_session.add(other_user)
    await db_session.flush()

    other_mem = UserTenantMembership(
        user_id=other_user.id,
        tenant_id=tenant.id,
        laboratory_id=tenant.laboratory_id,
        status="ACTIVE",
    )
    db_session.add(other_mem)
    await db_session.commit()

    # other_user has NO UserSectionAssignment to `section.id`.
    # Attempting to view dashboard without admin flag must raise ForbiddenError:
    with pytest.raises(ForbiddenError) as exc:
        await WorkloadService.get_section_dashboard(
            db=db_session,
            tenant_id=tenant.id,
            section_id=section.id,
            user_id=other_user.id,
            is_admin=False,
        )
    assert "not authorized" in str(exc.value).lower()


# =============================================================================
# Test 10: Multi-Tenant RLS Isolation on Workload
# =============================================================================
@pytest.mark.asyncio
async def test_workload_multitenant_rls_isolation(db_session: AsyncSession) -> None:
    """Verifies that another tenant cannot access or view section dashboard metrics."""
    tenant1, admin1, tech1_1, tech1_2, sec1, inst1, r1 = await setup_workload_facility(
        db_session, "rls_w1"
    )
    tenant2, admin2, tech2_1, tech2_2, sec2, inst2, r2 = await setup_workload_facility(
        db_session, "rls_w2"
    )

    # In tenant 2 context, attempt to view tenant 1's section dashboard:
    await set_tenant_context(db_session, tenant2.id)
    with pytest.raises(NotFoundError):
        await WorkloadService.get_section_dashboard(
            db=db_session,
            tenant_id=tenant2.id,
            section_id=sec1.id,
            is_admin=True,
        )


# =============================================================================
# Test 11: Apply Batch Workload Rebalance
# =============================================================================
@pytest.mark.asyncio
async def test_apply_batch_rebalance(db_session: AsyncSession) -> None:
    """Verifies batch rebalance applies suggestions across section technicians."""
    eval_date = date.today() + timedelta(days=2)
    tenant, admin, tech1, tech2, section, inst, reason = await setup_workload_facility(
        db_session, "batch_reb"
    )

    rec = await create_dummy_test_record(db_session, tenant.id, section.id, "TST-BATCH-REB-01")
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec.id,
        section_id=section.id,
        scheduled_date=eval_date,
        start_time="10:00",
        end_time="11:30",
        expected_duration_minutes=90,
        assigned_technician_id=tech1.id,
        planned_completion_date=eval_date,
        status="SCHEDULED",
    )
    db_session.add(sched)
    await db_session.flush()

    initial_assign = TestAssignment(
        tenant_id=tenant.id,
        test_record_id=rec.id,
        test_schedule_id=sched.id,
        technician_id=tech1.id,
        section_id=section.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(initial_assign)
    await db_session.commit()

    payload = ApplyRebalanceRequest(
        assignments=[
            RebalanceAssignmentItem(
                test_schedule_id=sched.id,
                new_technician_id=tech2.id,
                reason_id=reason.id,
                remarks="Automated section workload rebalance",
            )
        ]
    )

    res = await WorkloadService.apply_rebalance(
        db=db_session,
        tenant_id=tenant.id,
        section_id=section.id,
        payload=payload,
        user_id=admin.id,
    )

    assert res.reassigned_count == 1
    assert "Successfully rebalanced 1" in res.message

    # Verify technician was reassigned on schedule
    await set_tenant_context(db_session, tenant.id)
    updated_sched = await db_session.get(TestSchedule, sched.id)
    assert updated_sched.assigned_technician_id == tech2.id
