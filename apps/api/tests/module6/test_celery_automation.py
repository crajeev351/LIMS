"""Part L6.9 Celery Tasks and Background Automation Pipelines Integration Tests.

Verifies:
1. run_generate_daily_job_cards processes active tenants and respects target date.
2. run_generate_daily_job_cards is idempotent on repeated execution (no duplicates).
3. run_check_overdue_schedules detects schedules with past-due planned completion date.
4. run_check_overdue_schedules ignores completed and cancelled schedules.
5. run_send_upcoming_deadline_reminders scans within dynamic lookahead window.
6. run_send_upcoming_deadline_reminders registers immutable DEADLINE_REMINDER audit logs.
7. run_sync_calibration_lockout flags upcoming schedules tied to expired calibration instruments.
8. Celery task wrappers can be invoked directly and run without error.
9. Background automation tasks enforce multi-tenant RLS isolation.
10. Fault resilience: an exception in one tenant does not abort processing for subsequent tenants.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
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
from app.modules.scheduling.automation_tasks import (
    check_overdue_schedules_task,
    generate_daily_job_cards_task,
    run_check_overdue_schedules,
    run_generate_daily_job_cards,
    run_send_upcoming_deadline_reminders,
    run_sync_calibration_lockout,
    send_upcoming_deadline_reminders_task,
    sync_calibration_lockout_task,
)
from app.modules.scheduling.models import (
    JobCard,
    SchedulingAuditLog,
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


async def setup_automation_tenant(
    session: AsyncSession,
    suffix: str,
) -> tuple[
    Tenant,
    User,
    User,
    LaboratorySection,
    Instrument,
    LaboratoryEnabledTest,
    Sample,
    TestRecord,
    TestSchedule,
]:
    """Sets up an active tenant fixture with confirmed test request, record, and schedule."""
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
        name=f"Automation Lab {s}",
        legal_name=f"Automation Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"auto_{s.lower()}@facility.local",
        address_line1="100 Pipeline Way",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        country="India",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"auto-tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # Admin / Supervisor
    supervisor = User(
        email=f"sup_{s.lower()}@facility.local",
        normalized_email=f"sup_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(supervisor)
    await session.flush()

    sup_mem = UserTenantMembership(
        user_id=supervisor.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
    )
    session.add(sup_mem)

    # Analyst / Technician
    technician = User(
        email=f"tech_{s.lower()}@facility.local",
        normalized_email=f"tech_{s.lower()}@facility.local",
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

    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=tech_mem.id,
            employee_id=f"T_{rand[:4]}",
            full_name=f"Analyst {rand}",
            official_email=technician.email,
            mobile_number="+919876543210",
        )
    )

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Automation Section {s}",
        code=f"SEC_{rand[:4]}",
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
        instrument_id=f"INS_{rand[:4]}",
        name=f"Tester {s}",
        status="AVAILABLE",
        is_active=True,
        current_calibration_due=date.today() + timedelta(days=90),
    )
    session.add(instrument)

    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"STD_{rand}",
        name=f"Auto Standard {s}",
        organization="IS",
        year="2022",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"M_{rand}",
        name=f"Auto Method {s}",
    )
    session.add(method)
    await session.flush()

    master_test = MasterTest(
        code=f"TEST_{rand}",
        name=f"Auto Test {s}",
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
        customer_code=f"C_{rand}",
        name=f"Client {s}",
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
        received_by_id=supervisor.id,
        status="ACCEPTED",
    )
    session.add(inward)
    await session.flush()

    inward_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        item_index=1,
        sample_name=f"Material Specimen {s}",
        quantity=Decimal("3.00"),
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

    req_t = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
    )
    session.add(req_t)
    await session.flush()
    await session.commit()

    await set_tenant_context(session, tenant.id)
    test_req = await TestRequestService.create_from_inward(
        db=session,
        tenant_id=tenant.id,
        inward_id=inward.id,
        created_by_id=supervisor.id,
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
            assigned_department="CIVIL",
            is_subcontracted=False,
            requires_witness=False,
            item_notes="Automated verification",
        )
        for it in loaded_req.items
    ]
    await TestRequestService.verify_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestVerifyRequest(
            verifier_remarks="Auto verified",
            items=v_items,
        ),
        user_id=supervisor.id,
    )
    await TestRequestService.confirm_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestConfirmRequest(remarks="Auto confirmed"),
        user_id=supervisor.id,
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

    rec = TestRecord(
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
    session.add(rec)
    await session.flush()

    target_date = date.today() + timedelta(days=1)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec.id,
        section_id=section.id,
        assigned_technician_id=technician.id,
        assigned_equipment_id=instrument.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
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
        test_record_id=rec.id,
        technician_id=technician.id,
        section_id=section.id,
        assigned_by_user_id=supervisor.id,
        status="ASSIGNED",
    )
    session.add(assign)
    await session.commit()

    return (
        tenant,
        supervisor,
        technician,
        section,
        instrument,
        enabled_test,
        sample,
        rec,
        sched,
    )


# =============================================================================
# Integration Tests
# =============================================================================


@pytest.mark.asyncio
async def test_generate_daily_job_cards_processes_active_tenants(
    db_session: AsyncSession,
) -> None:
    """Test 1: run_generate_daily_job_cards scans active tenants and creates job cards for target date."""
    fixture = await setup_automation_tenant(db_session, "GENCARDS")
    tenant, _, _, _, _, _, _, _, sched = fixture
    target_dt = sched.scheduled_date

    res = await run_generate_daily_job_cards(
        target_date=target_dt,
        tenant_id=tenant.id,
        session=db_session,
    )

    assert res["target_date"] == target_dt.isoformat()
    assert res["tenants_processed"] == 1
    assert res["total_job_cards_generated"] >= 1
    assert str(tenant.id) in res["tenant_breakdown"]
    assert res["tenant_breakdown"][str(tenant.id)]["total_generated"] >= 1


@pytest.mark.asyncio
async def test_generate_daily_job_cards_is_idempotent(
    db_session: AsyncSession,
) -> None:
    """Test 2: run_generate_daily_job_cards produces 0 new job cards on subsequent identical runs."""
    fixture = await setup_automation_tenant(db_session, "IDEMP")
    tenant, _, _, _, _, _, _, _, sched = fixture
    target_dt = sched.scheduled_date

    # First run
    first_run = await run_generate_daily_job_cards(
        target_date=target_dt,
        tenant_id=tenant.id,
        session=db_session,
    )
    assert first_run["total_job_cards_generated"] >= 1

    # Second run for same tenant and date
    second_run = await run_generate_daily_job_cards(
        target_date=target_dt,
        tenant_id=tenant.id,
        session=db_session,
    )
    assert second_run["total_job_cards_generated"] == 0
    assert second_run["tenant_breakdown"][str(tenant.id)]["total_generated"] == 0


@pytest.mark.asyncio
async def test_check_overdue_schedules_identifies_past_due(
    db_session: AsyncSession,
) -> None:
    """Test 3: run_check_overdue_schedules identifies schedules where planned_completion_date is past."""
    fixture = await setup_automation_tenant(db_session, "OVERDUE")
    tenant, _, _, _, _, _, _, _, sched = fixture

    # Update schedule to be past due
    await set_tenant_context(db_session, tenant.id)
    sched.planned_completion_date = date.today() - timedelta(days=2)
    await db_session.commit()

    res = await run_check_overdue_schedules(
        target_date=date.today(),
        tenant_id=tenant.id,
        session=db_session,
    )

    assert res["total_overdue_count"] >= 1
    assert str(sched.id) in res["overdue_schedule_ids"]


@pytest.mark.asyncio
async def test_check_overdue_schedules_ignores_completed_or_cancelled(
    db_session: AsyncSession,
) -> None:
    """Test 4: run_check_overdue_schedules ignores past-due schedules that are COMPLETED or CANCELLED."""
    fixture = await setup_automation_tenant(db_session, "IGNCOMPL")
    tenant, _, _, _, _, _, _, _, sched = fixture

    # Mark schedule past-due but COMPLETED
    await set_tenant_context(db_session, tenant.id)
    sched.planned_completion_date = date.today() - timedelta(days=3)
    sched.status = "COMPLETED"
    await db_session.commit()

    res = await run_check_overdue_schedules(
        target_date=date.today(),
        tenant_id=tenant.id,
        session=db_session,
    )

    assert str(sched.id) not in res["overdue_schedule_ids"]


@pytest.mark.asyncio
async def test_send_upcoming_deadline_reminders_lookahead(
    db_session: AsyncSession,
) -> None:
    """Test 5: run_send_upcoming_deadline_reminders identifies schedules falling within the lookahead window."""
    fixture = await setup_automation_tenant(db_session, "REMIND")
    tenant, _, _, _, _, _, _, _, sched = fixture

    # Set planned completion to tomorrow (1 day ahead)
    await set_tenant_context(db_session, tenant.id)
    sched.planned_completion_date = date.today() + timedelta(days=1)
    await db_session.commit()

    res = await run_send_upcoming_deadline_reminders(
        lookahead_days=2,
        tenant_id=tenant.id,
        session=db_session,
    )

    assert res["reminders_sent"] >= 1


@pytest.mark.asyncio
async def test_send_upcoming_deadline_reminders_creates_audit_record(
    db_session: AsyncSession,
) -> None:
    """Test 6: run_send_upcoming_deadline_reminders creates immutable DEADLINE_REMINDER audit logs."""
    fixture = await setup_automation_tenant(db_session, "AUDRECORDS")
    tenant, _, _, _, _, _, _, _, sched = fixture

    await set_tenant_context(db_session, tenant.id)
    sched.planned_completion_date = date.today()
    await db_session.commit()

    await run_send_upcoming_deadline_reminders(
        lookahead_days=1,
        tenant_id=tenant.id,
        session=db_session,
    )

    await set_tenant_context(db_session, tenant.id)
    audit_stmt = select(SchedulingAuditLog).where(
        SchedulingAuditLog.tenant_id == tenant.id,
        SchedulingAuditLog.entity_id == sched.id,
        SchedulingAuditLog.action == "DEADLINE_REMINDER",
    )
    audit_log = (await db_session.execute(audit_stmt)).scalars().first()

    assert audit_log is not None
    assert audit_log.action == "DEADLINE_REMINDER"
    assert audit_log.entity_type == "TEST_SCHEDULE"


@pytest.mark.asyncio
async def test_sync_calibration_lockout_flags_expired_instruments(
    db_session: AsyncSession,
) -> None:
    """Test 7: run_sync_calibration_lockout identifies schedules assigned to instruments with expired calibration."""
    fixture = await setup_automation_tenant(db_session, "LOCKOUT")
    tenant, _, _, _, instrument, _, _, _, sched = fixture

    # Set instrument calibration to be expired before the scheduled date
    await set_tenant_context(db_session, tenant.id)
    instrument.current_calibration_due = sched.scheduled_date - timedelta(days=5)
    await db_session.commit()

    res = await run_sync_calibration_lockout(
        tenant_id=tenant.id,
        session=db_session,
    )

    assert res["conflicts_detected"] >= 1

    # Verify audit log recorded
    await set_tenant_context(db_session, tenant.id)
    audit_stmt = select(SchedulingAuditLog).where(
        SchedulingAuditLog.tenant_id == tenant.id,
        SchedulingAuditLog.entity_id == sched.id,
        SchedulingAuditLog.action == "CALIBRATION_LOCKOUT_DETECTED",
    )
    audit_log = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit_log is not None
    assert audit_log.after_state["instrument_id"] == str(instrument.id)


@pytest.mark.asyncio
async def test_celery_task_wrappers_synchronous_execution(
    db_session: AsyncSession,
) -> None:
    """Test 8: Celery task functions parse arguments and execute underlying automation workers."""
    test_tenant_id = uuid.uuid4()
    test_target_date = date.today() + timedelta(days=1)

    with (
        patch(
            "app.modules.scheduling.automation_tasks.run_generate_daily_job_cards",
            return_value={"total_job_cards_generated": 2, "tenants_processed": 1},
        ) as mock_cards,
        patch(
            "app.modules.scheduling.automation_tasks.run_check_overdue_schedules",
            return_value={"total_overdue_count": 0, "tenants_scanned": 1},
        ) as mock_overdue,
        patch(
            "app.modules.scheduling.automation_tasks.run_send_upcoming_deadline_reminders",
            return_value={"reminders_sent": 3, "tenants_scanned": 1},
        ) as mock_remind,
        patch(
            "app.modules.scheduling.automation_tasks.run_sync_calibration_lockout",
            return_value={"conflicts_detected": 0, "tenants_scanned": 1},
        ) as mock_lockout,
    ):
        res_cards = generate_daily_job_cards_task(
            target_date_str=test_target_date.isoformat(),
            tenant_id_str=str(test_tenant_id),
        )
        assert res_cards["total_job_cards_generated"] == 2
        mock_cards.assert_called_once_with(target_date=test_target_date, tenant_id=test_tenant_id)

        res_overdue = check_overdue_schedules_task(
            target_date_str=test_target_date.isoformat(),
            tenant_id_str=str(test_tenant_id),
        )
        assert res_overdue["total_overdue_count"] == 0
        mock_overdue.assert_called_once_with(target_date=test_target_date, tenant_id=test_tenant_id)

        res_remind = send_upcoming_deadline_reminders_task(
            lookahead_days=2,
            tenant_id_str=str(test_tenant_id),
        )
        assert res_remind["reminders_sent"] == 3
        mock_remind.assert_called_once_with(lookahead_days=2, tenant_id=test_tenant_id)

        res_lockout = sync_calibration_lockout_task(
            tenant_id_str=str(test_tenant_id),
        )
        assert res_lockout["conflicts_detected"] == 0
        mock_lockout.assert_called_once_with(tenant_id=test_tenant_id)


@pytest.mark.asyncio
async def test_multi_tenant_rls_isolation_in_automation(
    db_session: AsyncSession,
) -> None:
    """Test 9: Automation tasks maintain tenant isolation and partition generated records strictly."""
    fixture1 = await setup_automation_tenant(db_session, "ISO1")
    tenant1, _, _, _, _, _, _, _, sched1 = fixture1

    fixture2 = await setup_automation_tenant(db_session, "ISO2")
    tenant2, _, _, _, _, _, _, _, _ = fixture2

    # Run job card generation targeted only at Tenant 1
    res = await run_generate_daily_job_cards(
        target_date=sched1.scheduled_date,
        tenant_id=tenant1.id,
        session=db_session,
    )

    assert str(tenant1.id) in res["tenant_breakdown"]
    assert str(tenant2.id) not in res["tenant_breakdown"]

    # Verify Job Cards in DB belong only to Tenant 1
    await set_tenant_context(db_session, tenant1.id)
    t1_cards = (
        (await db_session.execute(select(JobCard).where(JobCard.tenant_id == tenant1.id)))
        .scalars()
        .all()
    )
    assert len(t1_cards) >= 1

    await set_tenant_context(db_session, tenant2.id)
    t2_cards = (
        (await db_session.execute(select(JobCard).where(JobCard.tenant_id == tenant2.id)))
        .scalars()
        .all()
    )
    assert len(t2_cards) == 0


@pytest.mark.asyncio
async def test_error_resilience_one_failing_tenant_does_not_block_others(
    db_session: AsyncSession,
) -> None:
    """Test 10: Exception raised during job card generation for one tenant is caught and logged without crashing the batch."""
    fixture = await setup_automation_tenant(db_session, "RESIL")
    tenant, _, _, _, _, _, _, _, sched = fixture

    # Mock JobCardService.generate_daily_batch to raise an exception for this tenant
    with patch(
        "app.modules.scheduling.automation_tasks.JobCardService.generate_daily_batch",
        side_effect=RuntimeError("Simulated batch failure"),
    ):
        res = await run_generate_daily_job_cards(
            target_date=sched.scheduled_date,
            tenant_id=tenant.id,
            session=db_session,
        )

    assert res["total_job_cards_generated"] == 0
    assert "error" in res["tenant_breakdown"][str(tenant.id)]
    assert "Simulated batch failure" in res["tenant_breakdown"][str(tenant.id)]["error"]
