"""Acceptance and integration tests for Part L2.5: Laboratory Sections & Multi-Section Access Governance."""

import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.access_control.policy import authorize
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)
from app.modules.users.section_service import SectionService

# ------------------------------------------------------------------------------
# Fixtures
# ------------------------------------------------------------------------------


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated database session using NullPool."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    async with factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Test client bound to db session fixture."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


# ------------------------------------------------------------------------------
# Test Topologies
# ------------------------------------------------------------------------------


async def setup_test_lab(session: AsyncSession, prefix: str):
    """Sets up a complete isolated laboratory facility with an admin and sample roles."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Ltd",
        contact_number="+919876543210",
        official_email=f"facility_{prefix}_{uuid.uuid4().hex[:4]}@facility.local",
        address_line1="123 Science Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    # Create Initial Admin
    admin_email = f"admin_{prefix}_{uuid.uuid4().hex[:4]}@facility.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    admin_membership = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(admin_membership)
    await session.flush()

    admin_profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        employee_id=f"EMP-ADM-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)

    # Ensure LAB_ADMIN role exists
    admin_role = (
        await session.execute(
            select(Role).where(Role.code == "LAB_ADMIN", Role.tenant_id.is_(None))
        )
    ).scalar_one_or_none()
    if not admin_role:
        admin_role = Role(
            name="Laboratory Administrator", code="LAB_ADMIN", is_system_template=True
        )
        session.add(admin_role)
        await session.flush()

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )

    # Ensure standard permissions exist
    req_perms = [
        (PermissionModule.SECTIONS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.SECTIONS.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.SECTIONS.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.SECTIONS.value, PermissionAction.DELETE.value, "all"),
    ]
    for mod, act, sc in req_perms:
        code = f"{mod}:{act}:{sc}"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            session.add(
                Permission(
                    module=mod,
                    action=act,
                    scope=sc,
                    code=code,
                    name=f"{act} {mod}",
                )
            )

    # Seed default sections
    await SectionService.seed_default_sections(session, tenant.id, lab.id, admin_user.id)
    await session.commit()
    await set_super_admin_context(session, True)

    jwt_service = get_jwt_service()
    admin_token = jwt_service.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        permission_version=admin_membership.permission_version,
    )

    return lab, tenant, admin_user, admin_membership, admin_token


async def create_employee_in_lab(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    lab_id: uuid.UUID,
    name: str,
    role_code: str = "TECHNICIAN",
    can_approve: bool = False,
):
    """Helper to create an employee in the laboratory."""
    await set_super_admin_context(session, True)

    email = f"{name.lower().replace(' ', '_')}_{uuid.uuid4().hex[:4]}@test.local"
    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()

    profile = EmployeeProfile(
        tenant_id=tenant_id,
        membership_id=membership.id,
        employee_id=f"EMP-{uuid.uuid4().hex[:4].upper()}",
        full_name=name,
        official_email=email,
        mobile_number="+919876543211",
    )
    session.add(profile)
    await session.flush()

    role = (await session.execute(select(Role).where(Role.code == role_code))).scalars().first()
    if not role:
        role = Role(
            tenant_id=tenant_id,
            name=role_code.replace("_", " ").title(),
            code=role_code,
            is_system_template=False,
            can_approve_work=can_approve,
        )
        session.add(role)
        await session.flush()

    session.add(
        UserRole(
            tenant_id=tenant_id,
            membership_id=membership.id,
            role_id=role.id,
        )
    )
    await session.commit()
    await set_super_admin_context(session, True)

    jwt_service = get_jwt_service()
    token = jwt_service.create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant_id,
        membership_id=membership.id,
        permission_version=membership.permission_version,
    )

    return user, membership, profile, token


class MockResource:
    """Mock domain resource for scope testing."""

    def __init__(self, tenant_id: uuid.UUID, section_id: uuid.UUID | None = None):
        self.tenant_id = tenant_id
        self.section_id = section_id


# ------------------------------------------------------------------------------
# TESTS
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_and_seed_default_sections(client: AsyncClient, db_session: AsyncSession):
    """Verifies that default sections are seeded and listed with metadata."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "SECLIST")

    resp = await client.get(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data) >= 5

    codes = {s["code"] for s in data}
    assert "BUILDING_MATERIALS" in codes
    assert "SOIL_TESTING" in codes
    assert "WATER_CHEMICAL" in codes
    assert "METAL_CHEMICAL" in codes
    assert "NDT" in codes

    # Validate structure
    sec = data[0]
    assert "id" in sec
    assert sec["tenant_id"] == str(tenant.id)
    assert sec["is_active"] is True
    assert "assigned_user_count" in sec


@pytest.mark.asyncio
async def test_create_custom_section_and_audit(client: AsyncClient, db_session: AsyncSession):
    """Verifies creating custom sections with access rules, unique codes, and audit logs."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "SECCREATE")

    # 1. Create Microbiology Section
    payload = {
        "name": "Microbiology Lab",
        "code": "MICROBIOLOGY",
        "description": "Bacterial and fungal culture pathogen identification",
        "access_rules": {
            "allowed_sub_disciplines": ["Bacteriology", "Mycology"],
            "require_two_person_verification": True,
            "auto_assign_samples": False,
        },
    }

    resp = await client.post(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert resp.status_code == 201, resp.text
    sec_data = resp.json()
    assert sec_data["name"] == "Microbiology Lab"
    assert sec_data["code"] == "MICROBIOLOGY"
    assert sec_data["access_rules"]["require_two_person_verification"] is True

    # 2. Duplicate Code Rejection
    dup_resp = await client.post(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Microbiology Branch B",
            "code": "MICROBIOLOGY",
            "description": "Duplicate code test",
        },
    )
    assert dup_resp.status_code == 409

    # 3. Verify AccessAuditLog
    await set_super_admin_context(db_session, True)
    audit = (
        await db_session.execute(
            select(AccessAuditLog).where(
                AccessAuditLog.tenant_id == tenant.id,
                AccessAuditLog.event_type == "SECTION_CREATED",
            )
        )
    ).scalar_one_or_none()
    assert audit is not None
    assert audit.details["code"] == "MICROBIOLOGY"


@pytest.mark.asyncio
async def test_update_and_deactivate_section(client: AsyncClient, db_session: AsyncSession):
    """Verifies updating section metadata and soft deactivation preserving history."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "SECUPD")

    # Fetch a section to update
    await set_super_admin_context(db_session, True)
    sec = (
        await db_session.execute(
            select(LaboratorySection).where(
                LaboratorySection.tenant_id == tenant.id,
                LaboratorySection.code == "SOIL_TESTING",
            )
        )
    ).scalar_one()

    # 1. Update Description
    upd_resp = await client.put(
        f"/api/v1/lab/sections/{sec.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"description": "Updated soil mechanics and rock core testing scope"},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["description"] == "Updated soil mechanics and rock core testing scope"

    # 2. Deactivate Section
    del_resp = await client.delete(
        f"/api/v1/lab/sections/{sec.id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["is_active"] is False

    # 3. Active filter test
    list_active = await client.get(
        "/api/v1/lab/sections?include_inactive=false",
        headers={"Authorization": f"Bearer {token}"},
    )
    active_ids = [s["id"] for s in list_active.json()]
    assert str(sec.id) not in active_ids

    list_all = await client.get(
        "/api/v1/lab/sections?include_inactive=true",
        headers={"Authorization": f"Bearer {token}"},
    )
    all_ids = [s["id"] for s in list_all.json()]
    assert str(sec.id) in all_ids

    # 4. Verify DB record still exists (never deleted)
    await set_super_admin_context(db_session, True)
    db_sec = (
        await db_session.execute(select(LaboratorySection).where(LaboratorySection.id == sec.id))
    ).scalar_one()
    assert db_sec.is_active is False


@pytest.mark.asyncio
async def test_section_manager_eligible_role_validation(
    client: AsyncClient, db_session: AsyncSession
):
    """Verifies that only employees with eligible supervisory/technical roles can be Section Managers."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "SECMGR")

    # 1. Create a plain technician (ineligible)
    _, _, tech_profile, _ = await create_employee_in_lab(
        db_session, tenant.id, lab.id, "John Clerk", role_code="DATA_ENTRY_CLERK", can_approve=False
    )

    # 2. Create a Technical Manager (eligible)
    _, _, mgr_profile, _ = await create_employee_in_lab(
        db_session, tenant.id, lab.id, "Dr Robert", role_code="TECHNICAL_MANAGER", can_approve=True
    )

    # Ineligible assignment must fail
    fail_resp = await client.post(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Chemical Analysis",
            "code": "CHEM_ANALYSIS",
            "section_manager_id": str(tech_profile.id),
        },
    )
    assert fail_resp.status_code == 400
    assert "eligible supervisory/technical role" in fail_resp.text

    # Eligible assignment must succeed
    ok_resp = await client.post(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Chemical Analysis",
            "code": "CHEM_ANALYSIS",
            "section_manager_id": str(mgr_profile.id),
        },
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["section_manager_id"] == str(mgr_profile.id)
    assert ok_resp.json()["section_manager_name"] == "Dr Robert"


@pytest.mark.asyncio
async def test_multi_section_assignment_employees_a_to_d(
    client: AsyncClient, db_session: AsyncSession
):
    """Tests multi-section assignments matching spec scenarios: Employee A, B, C, D."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "SECABCD")

    # Resolve default section IDs
    await set_super_admin_context(db_session, True)
    sec_rows = (
        (
            await db_session.execute(
                select(LaboratorySection).where(LaboratorySection.tenant_id == tenant.id)
            )
        )
        .scalars()
        .all()
    )
    sec_map = {s.code: s.id for s in sec_rows}

    # Setup 4 employees:
    # Employee A: Building Materials + Soil Testing
    # Employee B: Water Chemical + Metal Chemical
    # Employee C: NDT only
    # Employee D: All Technical Sections
    _, mem_a, _, _ = await create_employee_in_lab(db_session, tenant.id, lab.id, "Employee A")
    _, mem_b, _, _ = await create_employee_in_lab(db_session, tenant.id, lab.id, "Employee B")
    _, mem_c, _, _ = await create_employee_in_lab(db_session, tenant.id, lab.id, "Employee C")
    _, mem_d, _, _ = await create_employee_in_lab(db_session, tenant.id, lab.id, "Employee D")

    # Assign Employee A
    resp_a = await client.put(
        f"/api/v1/lab/users/{mem_a.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "section_ids": [
                str(sec_map["BUILDING_MATERIALS"]),
                str(sec_map["SOIL_TESTING"]),
            ]
        },
    )
    assert resp_a.status_code == 200
    codes_a = {s["code"] for s in resp_a.json()["sections"]}
    assert codes_a == {"BUILDING_MATERIALS", "SOIL_TESTING"}

    # Assign Employee B
    resp_b = await client.put(
        f"/api/v1/lab/users/{mem_b.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "section_ids": [
                str(sec_map["WATER_CHEMICAL"]),
                str(sec_map["METAL_CHEMICAL"]),
            ]
        },
    )
    assert resp_b.status_code == 200
    codes_b = {s["code"] for s in resp_b.json()["sections"]}
    assert codes_b == {"WATER_CHEMICAL", "METAL_CHEMICAL"}

    # Assign Employee C
    resp_c = await client.put(
        f"/api/v1/lab/users/{mem_c.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={"section_ids": [str(sec_map["NDT"])]},
    )
    assert resp_c.status_code == 200
    codes_c = {s["code"] for s in resp_c.json()["sections"]}
    assert codes_c == {"NDT"}

    # Assign Employee D (all technical sections helper)
    resp_d = await client.put(
        f"/api/v1/lab/users/{mem_d.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={"assign_all_technical_sections": True},
    )
    assert resp_d.status_code == 200
    assert len(resp_d.json()["sections"]) >= 5

    # Check section member roster for Soil Testing (must contain A and D)
    soil_sec_id = sec_map["SOIL_TESTING"]
    roster_resp = await client.get(
        f"/api/v1/lab/sections/{soil_sec_id}/users",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert roster_resp.status_code == 200
    roster_mids = {m["membership_id"] for m in roster_resp.json()}
    assert str(mem_a.id) in roster_mids
    assert str(mem_d.id) in roster_mids
    assert str(mem_b.id) not in roster_mids


@pytest.mark.asyncio
async def test_reassignment_without_new_account_and_immediate_scope_effect(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Verifies reassignment without creating a new account, bumping permission_version, and immediate SECTION scope change."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "REASSIGN")

    await set_super_admin_context(db_session, True)
    sec_rows = (
        (
            await db_session.execute(
                select(LaboratorySection).where(LaboratorySection.tenant_id == tenant.id)
            )
        )
        .scalars()
        .all()
    )
    sec_map = {s.code: s.id for s in sec_rows}

    # Setup Employee
    user_e, mem_e, prof_e, token_e = await create_employee_in_lab(
        db_session, tenant.id, lab.id, "Technician E", role_code="TECHNICIAN"
    )

    # Assign initial permission to view datasheets within assigned section
    perm_code = "Datasheets:view:assigned_section"
    p = (
        await db_session.execute(select(Permission).where(Permission.code == perm_code))
    ).scalar_one_or_none()
    if not p:
        p = Permission(
            module="Datasheets",
            action="view",
            scope="assigned_section",
            code=perm_code,
            name="View Datasheets in Assigned Section",
        )
        db_session.add(p)
        await db_session.flush()

    # Create a tenant-specific technician role with section-scoped view permission
    tech_role = Role(
        tenant_id=tenant.id,
        name="Custom Technician",
        code=f"TECH_{uuid.uuid4().hex[:6].upper()}",
        is_system_template=False,
    )
    db_session.add(tech_role)
    await db_session.flush()

    db_session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=mem_e.id,
            role_id=tech_role.id,
        )
    )
    db_session.add(
        RolePermission(
            tenant_id=tenant.id,
            role_id=tech_role.id,
            permission_id=p.id,
        )
    )
    await db_session.commit()
    await set_super_admin_context(db_session, True)

    # 1. Assign to Building Materials
    await client.put(
        f"/api/v1/lab/users/{mem_e.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={"section_ids": [str(sec_map["BUILDING_MATERIALS"])]},
    )

    # Verify initial permission engine state
    engine = get_permission_engine()
    eff_initial = await engine.get_effective_permissions(
        db=db_session,
        membership_id=mem_e.id,
        tenant_id=tenant.id,
        permission_version=1,
    )
    assert str(sec_map["BUILDING_MATERIALS"]) in eff_initial.assigned_section_ids
    assert str(sec_map["SOIL_TESTING"]) not in eff_initial.assigned_section_ids

    # Build AuthenticatedContext for policy test
    await db_session.refresh(mem_e)
    ctx = AuthenticatedContext(user=user_e, membership=mem_e, session_id=None)

    # Policy checks: Resource in Building Materials allowed, Soil Testing denied
    res_bm = MockResource(tenant_id=tenant.id, section_id=sec_map["BUILDING_MATERIALS"])
    res_soil = MockResource(tenant_id=tenant.id, section_id=sec_map["SOIL_TESTING"])

    assert authorize(res_bm, "view", ctx, eff_initial, "Datasheets") is True
    with pytest.raises(ForbiddenError):
        authorize(res_soil, "view", ctx, eff_initial, "Datasheets")

    # 2. REASSIGN EMPLOYEE TO SOIL TESTING WITHOUT NEW ACCOUNT
    v_before = mem_e.permission_version
    reassign_resp = await client.put(
        f"/api/v1/lab/users/{mem_e.id}/sections",
        headers={"Authorization": f"Bearer {token}"},
        json={"section_ids": [str(sec_map["SOIL_TESTING"])]},
    )
    assert reassign_resp.status_code == 200

    # Verify permission_version bumped
    await db_session.refresh(mem_e)
    assert mem_e.permission_version > v_before

    # 3. ON VERY NEXT REQUEST, EFFECTIVE PERMISSIONS REFLECT SOIL TESTING
    eff_updated = await engine.get_effective_permissions(
        db=db_session,
        membership_id=mem_e.id,
        tenant_id=tenant.id,
        permission_version=mem_e.permission_version,
    )
    assert str(sec_map["SOIL_TESTING"]) in eff_updated.assigned_section_ids
    assert str(sec_map["BUILDING_MATERIALS"]) not in eff_updated.assigned_section_ids

    # Policy check now flips: Soil Testing allowed, Building Materials denied!
    assert authorize(res_soil, "view", ctx, eff_updated, "Datasheets") is True
    with pytest.raises(ForbiddenError):
        authorize(res_bm, "view", ctx, eff_updated, "Datasheets")

    # Verify audit record
    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(AccessAuditLog)
                .where(
                    AccessAuditLog.tenant_id == tenant.id,
                    AccessAuditLog.target_membership_id == mem_e.id,
                    AccessAuditLog.event_type == "USER_SECTIONS_UPDATED",
                )
                .order_by(AccessAuditLog.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    assert len(audits) >= 2
    latest_audit = audits[0]
    assert latest_audit.details["total_assigned"] == 1


@pytest.mark.asyncio
async def test_cross_tenant_section_isolation(client: AsyncClient, db_session: AsyncSession):
    """Verifies that Laboratory A cannot access or modify sections belonging to Laboratory B."""
    lab_a, tenant_a, _, _, token_a = await setup_test_lab(db_session, "TENTA")
    lab_b, tenant_b, _, _, token_b = await setup_test_lab(db_session, "TENTB")

    # Fetch section belonging to Tenant B
    await set_super_admin_context(db_session, True)
    sec_b = (
        await db_session.execute(
            select(LaboratorySection).where(
                LaboratorySection.tenant_id == tenant_b.id,
                LaboratorySection.code == "BUILDING_MATERIALS",
            )
        )
    ).scalar_one()

    # Tenant A tries to GET Tenant B's section -> 404
    resp_get = await client.get(
        f"/api/v1/lab/sections/{sec_b.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_get.status_code == 404

    # Tenant A tries to UPDATE Tenant B's section -> 404
    resp_put = await client.put(
        f"/api/v1/lab/sections/{sec_b.id}",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"name": "Hijacked Section"},
    )
    assert resp_put.status_code == 404

    # Tenant A tries to DELETE Tenant B's section -> 404
    resp_del = await client.delete(
        f"/api/v1/lab/sections/{sec_b.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_del.status_code == 404


@pytest.mark.asyncio
async def test_assign_section_manager_endpoint(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Verifies POST /lab/sections/{id}/manager endpoint with eligible role and unassignment."""
    lab, tenant, admin_user, admin_membership, token = await setup_test_lab(db_session, "MGRPOST")

    await set_super_admin_context(db_session, True)
    sec = (
        await db_session.execute(
            select(LaboratorySection).where(LaboratorySection.tenant_id == tenant.id).limit(1)
        )
    ).scalar_one()

    # 1. Ineligible staff
    _, inelig_mem, _, _ = await create_employee_in_lab(
        db_session, tenant.id, lab.id, "Tech Junior", role_code="TECHNICIAN", can_approve=False
    )

    # 2. Eligible manager
    _, elig_mem, elig_prof, _ = await create_employee_in_lab(
        db_session, tenant.id, lab.id, "Dr Lead", role_code="TECHNICAL_MANAGER", can_approve=True
    )

    # Attempting to assign ineligible member fails with 400
    inelig_resp = await client.post(
        f"/api/v1/lab/sections/{sec.id}/manager",
        headers={"Authorization": f"Bearer {token}"},
        json={"manager_membership_id": str(inelig_mem.id)},
    )
    assert inelig_resp.status_code == 400
    assert "eligible supervisory/technical role" in inelig_resp.text

    # Assigning eligible manager succeeds with 200
    ok_resp = await client.post(
        f"/api/v1/lab/sections/{sec.id}/manager",
        headers={"Authorization": f"Bearer {token}"},
        json={"manager_membership_id": str(elig_mem.id)},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["section_manager_id"] == str(elig_prof.id)
    assert ok_resp.json()["section_manager_name"] == "Dr Lead"

    # Unassigning manager succeeds with 200
    unassign_resp = await client.post(
        f"/api/v1/lab/sections/{sec.id}/manager",
        headers={"Authorization": f"Bearer {token}"},
        json={"manager_membership_id": None},
    )
    assert unassign_resp.status_code == 200
    assert unassign_resp.json()["section_manager_id"] is None
    assert unassign_resp.json()["section_manager_name"] is None
