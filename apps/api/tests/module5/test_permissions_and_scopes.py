"""Unit & Integration Test Suite for Module 5 Part 5.9: Role & Permission Engine Integration.

Tests:
1. Full RBAC matrix verification (EffectivePermissions, roles, scopes, assigned sections).
2. 'ASSIGNED' section scope filtering for inward register, multi-criteria search, and universal specimen lookup.
3. IDOR guard: Staff attempting to directly fetch inward entries/details outside their assigned sections receive 403 Forbidden.
4. Acceptance approval boundary: Section Heads cannot approve consignments containing tests outside their assigned sections.
5. Segregation of duties: Self-acceptance blocked when `prevent_self_acceptance` is True in operational settings.
6. Customer visibility scoping for staff with `ASSIGNED` scope.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.access_control.enums import PermissionAction, PermissionModule, PermissionScope
from app.modules.access_control.permission_engine import (
    EffectivePermissionGrant,
    EffectivePermissions,
)
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.schemas import (
    InwardAcceptanceDecisionRequest,
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardRequestedTestCreate,
    SampleCreate,
)
from app.modules.inward.service import InwardService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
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


async def setup_scoped_fixture(session: AsyncSession, suffix: str) -> dict:
    """Provisions a laboratory with two distinct operational sections and staff fixtures."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_SCOPE_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Scope {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Scope Lab {s}",
        legal_name=f"Scope Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"scope_{s}@limstest.local",
        address_line1="404 Authorization Blvd",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-scope-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # User 1: Receiving Staff
    user_rec = User(
        email=f"receiver_{s}@limstest.local",
        normalized_email=f"receiver_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    session.add(user_rec)
    await session.flush()

    mem_rec = UserTenantMembership(
        user_id=user_rec.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(mem_rec)
    await session.flush()

    prof_rec = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=mem_rec.id,
        employee_id=f"EMP-REC-{s[:4].upper()}",
        full_name=f"Receiving Staff {s}",
        official_email=f"receiver_{s}@limstest.local",
        mobile_number="+919876543210",
        designation="Receptionist",
        department="Material Inward",
    )
    session.add(prof_rec)

    # User 2: Section Head (Section A)
    user_head = User(
        email=f"head_{s}@limstest.local",
        normalized_email=f"head_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    session.add(user_head)
    await session.flush()

    mem_head = UserTenantMembership(
        user_id=user_head.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(mem_head)
    await session.flush()

    prof_head = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=mem_head.id,
        employee_id=f"EMP-MGR-{s[:4].upper()}",
        full_name=f"Section Head {s}",
        official_email=f"head_{s}@limstest.local",
        mobile_number="+919876543210",
        designation="Section Manager",
        department="Testing Laboratory",
    )
    session.add(prof_head)

    # User 3: Quality Reviewer / Approver
    user_approver = User(
        email=f"approver_{s}@limstest.local",
        normalized_email=f"approver_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    session.add(user_approver)
    await session.flush()

    mem_approver = UserTenantMembership(
        user_id=user_approver.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(mem_approver)
    await session.flush()

    prof_approver = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=mem_approver.id,
        employee_id=f"EMP-QAL-{s[:4].upper()}",
        full_name=f"Quality Approver {s}",
        official_email=f"approver_{s}@limstest.local",
        mobile_number="+919876543210",
        designation="Quality Manager",
        department="Quality Assurance",
    )
    session.add(prof_approver)

    # Two distinct testing sections: Section A (Civil Concrete) and Section B (Chemical Testing)
    sec_a = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Civil Section {s}",
        code=f"SEC_CIVIL_{s[:4].upper()}",
    )
    sec_b = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Chemical Section {s}",
        code=f"SEC_CHEM_{s[:4].upper()}",
    )
    session.add_all([sec_a, sec_b])
    await session.flush()

    # Master Tests for each section
    mt_a = MasterTest(
        code=f"MT-SEC-A-{uuid.uuid4().hex[:8].upper()}",
        name=f"Concrete Compressive Strength {s}",
        discipline="CIVIL",
        is_active=True,
    )
    mt_b = MasterTest(
        code=f"MT-SEC-B-{uuid.uuid4().hex[:8].upper()}",
        name=f"Water pH & Acidity {s}",
        discipline="CHEMICAL",
        is_active=True,
    )
    session.add_all([mt_a, mt_b])
    await session.flush()

    # Laboratory Enabled Tests linked to sections
    let_a = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mt_a.id,
        section_id=sec_a.id,
        is_enabled=True,
        standard_price=Decimal("1200.00"),
    )
    let_b = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mt_b.id,
        section_id=sec_b.id,
        is_enabled=True,
        standard_price=Decimal("800.00"),
    )
    session.add_all([let_a, let_b])
    await session.flush()

    # Create Customer 1 (associated with Section Head user_head as creator / manager)
    await set_tenant_context(session, tenant.id)
    c1_req = CustomerCreateRequest(
        name=f"Scoped Alpha Infrastructure {s}",
        customer_type="COMPANY",
        category="CONTRACTOR",
        gstin="27AABCU9603R1ZM",
    )
    cust_1 = await CustomerService.create_customer(
        session, tenant.id, c1_req, actor_id=user_head.id
    )

    # Create Customer 2 (general customer with no account manager)
    c2_req = CustomerCreateRequest(
        name=f"Scoped Beta Chemicals {s}",
        customer_type="COMPANY",
        category="MANUFACTURER",
        gstin="27AABCU9603R2ZN",
    )
    cust_2 = await CustomerService.create_customer(session, tenant.id, c2_req, actor_id=user_rec.id)

    await session.commit()
    await set_tenant_context(session, tenant.id)

    return {
        "lab": lab,
        "tenant": tenant,
        "user_rec": user_rec,
        "user_head": user_head,
        "user_approver": user_approver,
        "sec_a": sec_a,
        "sec_b": sec_b,
        "let_a": let_a,
        "let_b": let_b,
        "cust_1": cust_1,
        "cust_2": cust_2,
    }


@pytest.mark.asyncio
async def test_rbac_matrix_effective_permissions_structure() -> None:
    """Verifies EffectivePermissions evaluation with scope hierarchy and assigned section IDs."""
    tid = uuid.uuid4()
    mid = uuid.uuid4()
    sec_id_1 = str(uuid.uuid4())
    sec_id_2 = str(uuid.uuid4())

    # Section Head with ASSIGNED scope and two assigned section IDs
    perms = EffectivePermissions(
        membership_id=mid,
        tenant_id=tid,
        permission_version=1,
        is_admin=False,
        modules={
            PermissionModule.MATERIAL_INWARD.value: {
                PermissionAction.VIEW.value: EffectivePermissionGrant(
                    granted=True,
                    scope=PermissionScope.ASSIGNED.value,
                ),
                PermissionAction.APPROVE.value: EffectivePermissionGrant(
                    granted=True,
                    scope=PermissionScope.ASSIGNED.value,
                ),
            },
            PermissionModule.CUSTOMERS.value: {
                PermissionAction.VIEW.value: EffectivePermissionGrant(
                    granted=True,
                    scope=PermissionScope.ASSIGNED.value,
                ),
            },
        },
        assigned_section_ids=[sec_id_1, sec_id_2],
    )

    # Assertions
    assert perms.has_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    assert perms.has_permission(
        PermissionModule.MATERIAL_INWARD.value,
        PermissionAction.VIEW.value,
        min_scope=PermissionScope.ASSIGNED,
    )
    # Asking for broader scope (ALL) returns False
    assert not perms.has_permission(
        PermissionModule.MATERIAL_INWARD.value,
        PermissionAction.VIEW.value,
        min_scope=PermissionScope.ALL,
    )
    assert (
        perms.get_scope(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
        == PermissionScope.ASSIGNED
    )
    assert len(perms.assigned_section_ids) == 2
    assert sec_id_1 in perms.assigned_section_ids


@pytest.mark.asyncio
async def test_assigned_scope_inward_register_and_search_filter(db_session: AsyncSession) -> None:
    """Verifies that staff with 'ASSIGNED' scope only see consignments belonging to their assigned sections."""
    fx = await setup_scoped_fixture(db_session, "filter")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_head = fx["user_head"]
    sec_a = fx["sec_a"]
    sec_b = fx["sec_b"]
    let_a = fx["let_a"]
    let_b = fx["let_b"]
    cust_1 = fx["cust_1"]
    cust_2 = fx["cust_2"]

    # 1. Inward Consignment 1: contains Test A (belongs to Section A)
    req1 = InwardEntryCreateRequest(
        customer_id=cust_1.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-SEC-A-01",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Concrete Core Specimen A",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=let_a.id,
                                assigned_section_id=sec_a.id,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry_1 = await InwardService.create_inward_entry(
        session, tenant_id, req1, actor_id=user_rec.id
    )

    # 2. Inward Consignment 2: contains Test B (belongs to Section B)
    req2 = InwardEntryCreateRequest(
        customer_id=cust_2.id,
        delivery_mode="COURIER",
        courier_name="Express Logistics",
        tracking_number="EXP-99988811",
        customer_ref_number="REF-SEC-B-02",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Water Chemical Sample B",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=let_b.id,
                                assigned_section_id=sec_b.id,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry_2 = await InwardService.create_inward_entry(
        session, tenant_id, req2, actor_id=user_rec.id
    )

    # --- Scenario A: Section Head assigned ONLY to Section A ---
    reg_a = await InwardService.get_inward_register(
        db=session,
        tenant_id=tenant_id,
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id],
        actor_id=user_head.id,
    )
    reg_a_ids = {item.inward_id for item in reg_a.items}
    assert entry_1.id in reg_a_ids
    assert entry_2.id not in reg_a_ids, (
        "Consignment belonging exclusively to Section B must NOT appear for Section Head A"
    )

    # Search Inward with assigned scope A
    search_a = await InwardService.search_inward(
        db=session,
        tenant_id=tenant_id,
        query_str="REF-SEC",
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id],
        actor_id=user_head.id,
    )
    search_a_ids = {item.inward_id for item in search_a}
    assert entry_1.id in search_a_ids
    assert entry_2.id not in search_a_ids

    # Search Samples with assigned scope A
    samples_a = await InwardService.search_samples(
        db=session,
        tenant_id=tenant_id,
        query_str="Specimen",
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id],
        actor_id=user_head.id,
    )
    assert len(samples_a) >= 1
    assert all(s.sample_name == "Concrete Core Specimen A" for s in samples_a)

    # --- Scenario B: Section Head assigned to Section B ---
    reg_b = await InwardService.get_inward_register(
        db=session,
        tenant_id=tenant_id,
        effective_scope="assigned",
        assigned_section_ids=[sec_b.id],
        actor_id=user_head.id,
    )
    reg_b_ids = {item.inward_id for item in reg_b.items}
    assert entry_1.id not in reg_b_ids
    assert entry_2.id in reg_b_ids

    # --- Scenario C: Lab Admin with ALL scope sees both ---
    reg_all = await InwardService.get_inward_register(
        db=session,
        tenant_id=tenant_id,
        effective_scope="all",
        actor_id=user_head.id,
    )
    reg_all_ids = {item.inward_id for item in reg_all.items}
    assert entry_1.id in reg_all_ids
    assert entry_2.id in reg_all_ids


@pytest.mark.asyncio
async def test_idor_unauthorized_section_detail_forbidden(db_session: AsyncSession) -> None:
    """Verifies that an IDOR attempt by Section Head to fetch consignment outside their section raises 403 Forbidden."""
    fx = await setup_scoped_fixture(db_session, "idor")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_head = fx["user_head"]
    sec_a = fx["sec_a"]
    sec_b = fx["sec_b"]
    let_b = fx["let_b"]
    cust_2 = fx["cust_2"]

    # Consignment belongs strictly to Section B
    req = InwardEntryCreateRequest(
        customer_id=cust_2.id,
        delivery_mode="COURIER",
        courier_name="Express Logistics",
        tracking_number="EXP-IDOR-888",
        customer_ref_number="REF-IDOR-SEC-B",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Chemical Flask",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=let_b.id,
                                assigned_section_id=sec_b.id,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry_b = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)

    # Section Head A attempting direct entry fetch on Section B's consignment
    with pytest.raises(ForbiddenError) as exc_info:
        await InwardService.get_inward_entry(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry_b.id,
            effective_scope="assigned",
            assigned_section_ids=[sec_a.id],
            actor_id=user_head.id,
        )
    assert "outside your assigned sections" in str(exc_info.value)

    # Section Head A attempting direct 10-dimension detail fetch on Section B's consignment
    with pytest.raises(ForbiddenError) as exc_info_detail:
        await InwardService.get_inward_detail(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry_b.id,
            effective_scope="assigned",
            assigned_section_ids=[sec_a.id],
            actor_id=user_head.id,
        )
    assert "outside your assigned sections" in str(exc_info_detail.value)


@pytest.mark.asyncio
async def test_section_head_acceptance_approval_boundary(db_session: AsyncSession) -> None:
    """Verifies that staff with ASSIGNED scope cannot approve consignments containing tests outside their assigned sections."""
    fx = await setup_scoped_fixture(db_session, "boundary")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_head = fx["user_head"]
    sec_a = fx["sec_a"]
    sec_b = fx["sec_b"]
    let_b = fx["let_b"]
    cust_2 = fx["cust_2"]

    # Consignment containing Section B test
    req = InwardEntryCreateRequest(
        customer_id=cust_2.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-APPROVAL-SEC-B",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Soil Chemistry Core",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=let_b.id,
                                assigned_section_id=sec_b.id,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)

    # Acceptance decision payload
    acc_req = InwardAcceptanceDecisionRequest(
        decision="ACCEPTED",
        remarks="Quality verified by section manager",
    )

    # Attempt 1: Section Head assigned ONLY to Section A tries to approve Section B consignment -> Blocked with 403
    with pytest.raises(ForbiddenError) as exc_info:
        await InwardService.record_acceptance_decision(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            req=acc_req,
            actor_id=user_head.id,
            effective_scope="assigned",
            assigned_section_ids=[sec_a.id],
        )
    assert "within your assigned sections" in str(exc_info.value)

    # Attempt 2: Section Head assigned to Section B as well -> Succeeded!
    res = await InwardService.record_acceptance_decision(
        db=session,
        tenant_id=tenant_id,
        inward_id=entry.id,
        req=acc_req,
        actor_id=user_head.id,
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id, sec_b.id],
    )
    assert res.decision == "ACCEPTED"


@pytest.mark.asyncio
async def test_segregation_of_duties_prevent_self_acceptance(db_session: AsyncSession) -> None:
    """Verifies that receiving staff cannot approve their own consignment when prevent_self_acceptance is enabled."""
    fx = await setup_scoped_fixture(db_session, "sod")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_approver = fx["user_approver"]
    let_a = fx["let_a"]
    cust_1 = fx["cust_1"]

    # 1. Enable segregation of duties setting in LaboratoryOperationalSettings
    await set_super_admin_context(session, True)
    setting = LaboratoryOperationalSettings(
        tenant_id=tenant_id,
        laboratory_id=fx["lab"].id,
        custom_settings={"prevent_self_acceptance": True},
    )
    session.add(setting)
    await session.commit()
    await set_tenant_context(session, tenant_id)

    # 2. User 1 receives material consignment
    req = InwardEntryCreateRequest(
        customer_id=cust_1.id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-SOD-001",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Cube Batch SOD",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[InwardRequestedTestCreate(lab_test_id=let_a.id)],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant_id, req, actor_id=user_rec.id)

    acc_req = InwardAcceptanceDecisionRequest(
        decision="ACCEPTED",
        remarks="Attempting self-acceptance",
    )

    # 3. User 1 (receiving staff) attempts to accept consignment -> Blocked with 403 Forbidden
    with pytest.raises(ForbiddenError) as exc_info:
        await InwardService.record_acceptance_decision(
            db=session,
            tenant_id=tenant_id,
            inward_id=entry.id,
            req=acc_req,
            actor_id=user_rec.id,
        )
    assert "Segregation of duties" in str(exc_info.value)
    assert "cannot approve or reject an inward consignment that you received" in str(exc_info.value)

    # 4. User 3 (different staff / quality manager) accepts consignment -> Succeeded!
    res = await InwardService.record_acceptance_decision(
        db=session,
        tenant_id=tenant_id,
        inward_id=entry.id,
        req=acc_req,
        actor_id=user_approver.id,
    )
    assert res.decision == "ACCEPTED"


@pytest.mark.asyncio
async def test_customer_visibility_scoping_for_assigned_scope(db_session: AsyncSession) -> None:
    """Verifies customer directory scoping: staff with ASSIGNED scope only see customers with consignments in their section or where they are account manager."""
    fx = await setup_scoped_fixture(db_session, "cust_scope")
    session = db_session
    tenant_id = fx["tenant"].id
    user_rec = fx["user_rec"]
    user_head = fx["user_head"]
    sec_a = fx["sec_a"]
    sec_b = fx["sec_b"]
    let_b = fx["let_b"]
    cust_1 = fx["cust_1"]
    cust_2 = fx["cust_2"]

    # Inward for Customer 2 is in Section B
    req2 = InwardEntryCreateRequest(
        customer_id=cust_2.id,
        delivery_mode="COURIER",
        courier_name="Blue Dart",
        tracking_number="BD-CUST-999",
        customer_ref_number="REF-CUST-B-01",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Chemical Compound 2",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=let_b.id,
                                assigned_section_id=sec_b.id,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    await InwardService.create_inward_entry(session, tenant_id, req2, actor_id=user_rec.id)

    # User Head has assigned scope with section_a ONLY.
    # Customer 1 has account_manager_id == user_head.id -> Visible!
    # Customer 2 has no inward in Section A and account manager is not user_head -> NOT Visible!
    cust_list = await CustomerService.list_customers(
        db=session,
        tenant_id=tenant_id,
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id],
        actor_id=user_head.id,
    )
    cust_ids = {c.id for c in cust_list.items}
    assert cust_1.id in cust_ids
    assert cust_2.id not in cust_ids, (
        "Customer 2 belongs strictly to Section B and must not be visible to Section Head A"
    )

    # Direct IDOR fetch on Customer 2 raises 403 Forbidden
    with pytest.raises(ForbiddenError) as exc_info:
        await CustomerService.get_customer(
            db=session,
            tenant_id=tenant_id,
            customer_id=cust_2.id,
            effective_scope="assigned",
            assigned_section_ids=[sec_a.id],
            actor_id=user_head.id,
        )
    assert "outside your assigned sections" in str(exc_info.value)

    # Customer 1 direct fetch succeeds
    c1_fetched = await CustomerService.get_customer(
        db=session,
        tenant_id=tenant_id,
        customer_id=cust_1.id,
        effective_scope="assigned",
        assigned_section_ids=[sec_a.id],
        actor_id=user_head.id,
    )
    assert c1_fetched.id == cust_1.id
