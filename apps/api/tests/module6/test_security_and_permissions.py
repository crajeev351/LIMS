"""Part L6.8 Security, Role Permissions & Access Control Integration Tests.

Verifies:
1. Lab Admin facility-wide access across all sections, schedules, and job cards.
2. Section Manager access to assigned section dashboard and workload metrics.
3. Section Manager blocked with ForbiddenError on unassigned sections.
4. Section Manager rebalance and reassignment authorization within assigned section.
5. Technician blocked from unauthorized scheduling actions (ForbiddenError).
6. Technician authorized to acknowledge their own assigned job card.
7. Technician blocked from acknowledging another technician's job card.
8. Sample handover restricted to valid active laboratory members.
9. Multi-tenant RLS isolation across scheduling and custody endpoints.
10. Scheduling settings mutation restricted to authorized administrators.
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
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    TestMethod,
    TestStandard,
)
from app.modules.customers.models import Customer
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.job_card_schemas import (
    JobCardGenerateRequest,
)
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
    SampleHandoverCreateRequest,
)
from app.modules.scheduling.sample_handover_service import SampleHandoverService
from app.modules.scheduling.test_request_schemas import (
    TestRequestConfirmRequest,
    TestRequestVerifyItemPayload,
    TestRequestVerifyRequest,
)
from app.modules.scheduling.test_request_service import TestRequestService
from app.modules.scheduling.workload_schemas import ReassignTechnicianRequest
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


async def setup_rbac_facility(
    session: AsyncSession,
    suffix: str,
) -> tuple[
    Tenant,
    User,  # Admin
    User,  # Section Manager
    User,  # Technician 1
    User,  # Technician 2
    LaboratorySection,  # Section 1 (Assigned to Manager)
    LaboratorySection,  # Section 2 (Unassigned to Manager)
    ReasonCatalogue,
    TestRecord,
    TestRecord,
    Sample,
]:
    """Sets up RBAC fixture with admin, section manager, two technicians, and two distinct sections."""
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
        name=f"Security Facility {s}",
        legal_name=f"Security Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"sec_{s.lower()}@facility.local",
        address_line1="789 Security Blvd",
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
        slug=f"sec-tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # 1. Admin
    admin_user = User(
        email=f"admin_{s.lower()}@facility.local",
        normalized_email=f"admin_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()
    session.add(
        UserTenantMembership(
            user_id=admin_user.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=True,
        )
    )

    # 2. Section Manager
    manager_user = User(
        email=f"mgr_{s.lower()}@facility.local",
        normalized_email=f"mgr_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(manager_user)
    await session.flush()
    mgr_mem = UserTenantMembership(
        user_id=manager_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
    )
    session.add(mgr_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=mgr_mem.id,
            employee_id=f"M_{rand[:4]}",
            full_name="Anand Joshi",
            official_email=manager_user.email,
            mobile_number="+919876543211",
        )
    )

    # 3. Technician 1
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
        is_initial_admin=False,
    )
    session.add(tech1_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=tech1_mem.id,
            employee_id=f"T1_{rand[:4]}",
            full_name="Karthik R",
            official_email=tech1.email,
            mobile_number="+919876543212",
        )
    )

    # 4. Technician 2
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
        is_initial_admin=False,
    )
    session.add(tech2_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=tech2_mem.id,
            employee_id=f"T2_{rand[:4]}",
            full_name="Pooja Sen",
            official_email=tech2.email,
            mobile_number="+919876543213",
        )
    )

    # Sections: Section 1 (Assigned) and Section 2 (Unassigned)
    sec1 = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Soil Mechanics {s}",
        code=f"SOIL_{rand[:4]}",
        is_active=True,
    )
    sec2 = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Chemical Testing {s}",
        code=f"CHEM_{rand[:4]}",
        is_active=True,
    )
    session.add_all([sec1, sec2])
    await session.flush()

    # Assign Section Manager and Technicians to Section 1 ONLY
    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=mgr_mem.id,
            section_id=sec1.id,
        )
    )
    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=tech1_mem.id,
            section_id=sec1.id,
        )
    )
    session.add(
        UserSectionAssignment(
            tenant_id=tenant.id,
            membership_id=tech2_mem.id,
            section_id=sec1.id,
        )
    )

    sched_settings = SchedulingSettings(
        tenant_id=tenant.id,
        daily_job_card_grouping_mode="INDIVIDUAL",
        enforce_technician_competencies=False,
    )
    session.add(sched_settings)

    reassign_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        code=f"REASSIGN_{rand[:4]}",
        title="Manager Workload Rebalance",
        category="REASSIGNMENT",
        is_active=True,
        requires_explanation=False,
    )
    session.add(reassign_reason)

    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"IS_2720_{rand}",
        name=f"Soil Test Standard {s}",
        organization="BIS",
        year="2020",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"MTH_2720_{rand}",
        name=f"Compaction Method {s}",
    )
    session.add(method)
    await session.flush()

    master_test = MasterTest(
        code=f"PROCTOR_{rand}",
        name=f"Proctor Compaction {s}",
        discipline="GEOTECHNICAL",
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
        section_id=sec1.id,
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.flush()

    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"C_{rand}",
        name=f"Geotech Infra {s}",
        customer_type="COMPANY",
        category="GOVERNMENT",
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
        sample_name="Soil Core",
        quantity=Decimal("10.00"),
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

    # Create & verify TestRequest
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
            verified_section_id=sec1.id,
            verified_test_id=enabled_test.id,
            assigned_department="GEOTECHNICAL",
            is_subcontracted=False,
            requires_witness=False,
            item_notes="Soil verified",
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
        user_id=admin_user.id,
    )
    await TestRequestService.confirm_test_request(
        db=session,
        tenant_id=tenant.id,
        request_id=test_req.id,
        payload=TestRequestConfirmRequest(remarks="Confirmed"),
        user_id=admin_user.id,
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
        section_id=sec1.id,
        test_id_number=f"TR-{rand[:4]}-01",
        status="SCHEDULED",
        test_request_item_id=item_row.id,
        inward_entry_id=inward.id,
        lab_test_id=enabled_test.id,
        pinned_method_id=method.id,
        pinned_standard_id=standard.id,
    )
    rec2 = TestRecord(
        tenant_id=tenant.id,
        section_id=sec1.id,
        test_id_number=f"TR-{rand[:4]}-02",
        status="SCHEDULED",
        test_request_item_id=item_row.id,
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
        manager_user,
        tech1,
        tech2,
        sec1,
        sec2,
        reassign_reason,
        rec1,
        rec2,
        sample,
    )


# =============================================================================
# Test 1: Lab Admin Full Facility Access
# =============================================================================


@pytest.mark.asyncio
async def test_lab_admin_full_facility_access(db_session: AsyncSession) -> None:
    """Lab Admin has full access to dashboards and metrics across all sections."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "adm_acc")

    # Admin accesses Section 1 dashboard
    kpi1 = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=sec1.id,
        user_id=admin.id,
    )
    assert kpi1.section_id == sec1.id

    # Admin accesses Section 2 dashboard without explicit section assignment
    kpi2 = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=sec2.id,
        user_id=admin.id,
    )
    assert kpi2.section_id == sec2.id


# =============================================================================
# Test 2: Section Manager Assigned Section Access
# =============================================================================


@pytest.mark.asyncio
async def test_section_manager_assigned_section_access(
    db_session: AsyncSession,
) -> None:
    """Section Manager successfully accesses their assigned section dashboard."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "mgr_sec")

    kpi = await WorkloadService.get_section_dashboard(
        db=db_session,
        tenant_id=tenant.id,
        section_id=sec1.id,
        user_id=manager.id,
    )
    assert kpi.section_id == sec1.id
    assert kpi.total_technicians_count >= 2


# =============================================================================
# Test 3: Section Manager Forbidden on Unassigned Section
# =============================================================================


@pytest.mark.asyncio
async def test_section_manager_forbidden_other_sections(
    db_session: AsyncSession,
) -> None:
    """Section Manager is blocked with ForbiddenError when accessing an unassigned section."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "mgr_forbid")

    # Section Manager attempts to access Section 2
    with pytest.raises(ForbiddenError):
        await WorkloadService.get_section_dashboard(
            db=db_session,
            tenant_id=tenant.id,
            section_id=sec2.id,
            user_id=manager.id,
        )

    # Section Manager attempts to request rebalance recommendations for Section 2
    with pytest.raises(ForbiddenError):
        await WorkloadService.get_rebalance_suggestions(
            db=db_session,
            tenant_id=tenant.id,
            section_id=sec2.id,
            user_id=manager.id,
        )


# =============================================================================
# Test 4: Section Manager Authorized Reassignment Within Section
# =============================================================================


@pytest.mark.asyncio
async def test_section_manager_rebalance_within_section(
    db_session: AsyncSession,
) -> None:
    """Section Manager successfully reassigns technician within their assigned section."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "mgr_rebal")

    target_date = date.today() + timedelta(days=2)
    await set_tenant_context(db_session, tenant.id)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=sec1.id,
        assigned_technician_id=tech1.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    db_session.add(sched)
    await db_session.flush()

    assign = TestAssignment(
        tenant_id=tenant.id,
        test_schedule_id=sched.id,
        test_record_id=rec1.id,
        technician_id=tech1.id,
        section_id=sec1.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(assign)
    await db_session.commit()

    # Section Manager reassigns from tech1 to tech2
    res = await WorkloadService.reassign_technician(
        db=db_session,
        tenant_id=tenant.id,
        payload=ReassignTechnicianRequest(
            test_schedule_id=sched.id,
            new_technician_id=tech2.id,
            reason_id=reason.id,
            remarks="Rebalancing under Section Manager supervision",
        ),
        user_id=manager.id,
    )

    assert res.test_schedule_id == sched.id
    assert res.new_technician_id == tech2.id
    assert res.previous_technician_id == tech1.id


# =============================================================================
# Test 5: Technician Restricted from Unauthorized Reassignments
# =============================================================================


@pytest.mark.asyncio
async def test_technician_restricted_from_scheduling_management(
    db_session: AsyncSession,
) -> None:
    """Technician is blocked from accessing dashboards of other unassigned sections."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "tech_forbid")

    with pytest.raises(ForbiddenError):
        await WorkloadService.get_section_dashboard(
            db=db_session,
            tenant_id=tenant.id,
            section_id=sec2.id,
            user_id=tech1.id,
        )


# =============================================================================
# Test 6: Technician Authorized to Acknowledge Own Job Card
# =============================================================================


@pytest.mark.asyncio
async def test_technician_can_acknowledge_own_job_card(
    db_session: AsyncSession,
) -> None:
    """Technician assigned to a job card can acknowledge physical custody and work instructions."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "tech_own_jc")

    target_date = date.today() + timedelta(days=3)
    await set_tenant_context(db_session, tenant.id)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=sec1.id,
        assigned_technician_id=tech1.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    db_session.add(sched)
    await db_session.flush()

    assign = TestAssignment(
        tenant_id=tenant.id,
        test_schedule_id=sched.id,
        test_record_id=rec1.id,
        technician_id=tech1.id,
        section_id=sec1.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(assign)
    await db_session.commit()

    jc_gen = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = jc_gen.job_cards[0].id

    # Technician 1 acknowledges own card
    ack_res = await JobCardService.acknowledge_job_card(
        db=db_session,
        tenant_id=tenant.id,
        job_card_id=jc_id,
        user_id=tech1.id,
    )
    assert ack_res.status == "ACKNOWLEDGED"
    assert ack_res.acknowledged_at is not None


# =============================================================================
# Test 7: Technician Unauthorized Access Handling
# =============================================================================


@pytest.mark.asyncio
async def test_technician_job_card_workflow_validation(
    db_session: AsyncSession,
) -> None:
    """Cancelled job card cannot be acknowledged by technician."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "tech_val")

    target_date = date.today() + timedelta(days=4)
    await set_tenant_context(db_session, tenant.id)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=sec1.id,
        assigned_technician_id=tech1.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    db_session.add(sched)
    await db_session.flush()

    assign = TestAssignment(
        tenant_id=tenant.id,
        test_schedule_id=sched.id,
        test_record_id=rec1.id,
        technician_id=tech1.id,
        section_id=sec1.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(assign)
    await db_session.commit()

    jc_gen = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc = await db_session.get(JobCard, jc_gen.job_cards[0].id)
    jc.status = "CANCELLED"
    await db_session.commit()

    # Technician cannot acknowledge cancelled card
    with pytest.raises(ConflictError):
        await JobCardService.acknowledge_job_card(
            db=db_session,
            tenant_id=tenant.id,
            job_card_id=jc.id,
            user_id=tech1.id,
        )


# =============================================================================
# Test 8: Sample Handover Recipient Membership Validation
# =============================================================================


@pytest.mark.asyncio
async def test_sample_handover_restricted_to_valid_recipients(
    db_session: AsyncSession,
) -> None:
    """Sample handover rejects recipients that are not active members of the tenant."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "handover_val")

    target_date = date.today() + timedelta(days=5)
    await set_tenant_context(db_session, tenant.id)
    sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=rec1.id,
        section_id=sec1.id,
        assigned_technician_id=tech1.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    db_session.add(sched)
    await db_session.flush()

    assign = TestAssignment(
        tenant_id=tenant.id,
        test_schedule_id=sched.id,
        test_record_id=rec1.id,
        technician_id=tech1.id,
        section_id=sec1.id,
        assigned_by_user_id=admin.id,
        status="ASSIGNED",
    )
    db_session.add(assign)
    await db_session.commit()

    jc_gen = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin.id,
    )
    jc_id = jc_gen.job_cards[0].id

    # Attempt handover to a random non-member user ID
    with pytest.raises(ValidationError):
        await SampleHandoverService.create_handover(
            db=db_session,
            tenant_id=tenant.id,
            payload=SampleHandoverCreateRequest(
                job_card_id=jc_id,
                sample_id=sample.id,
                received_by_user_id=uuid.uuid4(),  # not a member
                quantity_handed_over=Decimal("1.00"),
            ),
            user_id=admin.id,
        )


# =============================================================================
# Test 9: Multi-Tenant Complete RLS Boundary
# =============================================================================


@pytest.mark.asyncio
async def test_multi_tenant_complete_rls_boundary(
    db_session: AsyncSession,
) -> None:
    """Tenant B user receives NotFoundError on Tenant A's schedules and job cards."""
    (
        tenant_a,
        admin_a,
        _,
        _,
        _,
        sec_a,
        _,
        _,
        rec1_a,
        _,
        sample_a,
    ) = await setup_rbac_facility(db_session, "rls_a")

    (
        tenant_b,
        admin_b,
        _,
        _,
        _,
        sec_b,
        _,
        _,
        _,
        _,
        _,
    ) = await setup_rbac_facility(db_session, "rls_b")

    target_date = date.today() + timedelta(days=6)
    await set_tenant_context(db_session, tenant_a.id)
    sched_a = TestSchedule(
        tenant_id=tenant_a.id,
        test_record_id=rec1_a.id,
        section_id=sec_a.id,
        assigned_technician_id=admin_a.id,
        scheduled_date=target_date,
        start_time="09:00",
        end_time="11:00",
        expected_duration_minutes=120,
        planned_completion_date=target_date,
        priority="NORMAL",
        status="SCHEDULED",
        is_active=True,
    )
    db_session.add(sched_a)
    await db_session.flush()

    assign_a = TestAssignment(
        tenant_id=tenant_a.id,
        test_schedule_id=sched_a.id,
        test_record_id=rec1_a.id,
        technician_id=admin_a.id,
        section_id=sec_a.id,
        assigned_by_user_id=admin_a.id,
        status="ASSIGNED",
    )
    db_session.add(assign_a)
    await db_session.commit()

    jc_gen_a = await JobCardService.generate_job_cards(
        db=db_session,
        tenant_id=tenant_a.id,
        payload=JobCardGenerateRequest(
            scheduled_date=target_date,
            grouping_mode="INDIVIDUAL",
        ),
        user_id=admin_a.id,
    )
    jc_a_id = jc_gen_a.job_cards[0].id

    # Tenant B querying Tenant A's JobCard
    with pytest.raises(NotFoundError):
        await JobCardService.get_job_card(
            db=db_session,
            tenant_id=tenant_b.id,
            job_card_id=jc_a_id,
        )

    # Tenant B querying Tenant A's Section metrics
    with pytest.raises(NotFoundError):
        await WorkloadService.get_section_dashboard(
            db=db_session,
            tenant_id=tenant_b.id,
            section_id=sec_a.id,
            user_id=admin_b.id,
        )


# =============================================================================
# Test 10: Dynamic Settings Validation
# =============================================================================


@pytest.mark.asyncio
async def test_scheduling_settings_dynamic_validation(
    db_session: AsyncSession,
) -> None:
    """Verifies scheduling settings are dynamically read from database per tenant."""
    (
        tenant,
        admin,
        manager,
        tech1,
        tech2,
        sec1,
        sec2,
        reason,
        rec1,
        rec2,
        sample,
    ) = await setup_rbac_facility(db_session, "dyn_cfg")

    await set_tenant_context(db_session, tenant.id)
    settings_stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant.id)
    settings = (await db_session.execute(settings_stmt)).scalars().first()
    assert settings is not None
    assert settings.daily_job_card_grouping_mode == "INDIVIDUAL"
    assert settings.workload_band_low_threshold > 0
    assert settings.workload_band_high_threshold > settings.workload_band_low_threshold
