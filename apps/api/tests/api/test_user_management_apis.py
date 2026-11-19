"""Acceptance and integration tests for Part L2.7: Laboratory User Management & Employee Records."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    PermissionVersion,
    User,
    UserSectionAssignment,
    UserSession,
    UserTenantMembership,
)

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
# Helper Topologies
# ------------------------------------------------------------------------------


async def setup_test_facility(session: AsyncSession, prefix: str):
    """Sets up an isolated test laboratory with permissions and roles."""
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

    # Permissions
    req_perms = [
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.DELETE.value, "all"),
    ]
    admin_perms = []
    for mod, act, sc in req_perms:
        code = f"{mod}:{act}:{sc}"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            p = Permission(
                module=mod,
                action=act,
                scope=sc,
                code=code,
                name=f"{act} {mod}",
            )
            session.add(p)
            await session.flush()
        admin_perms.append(p)

    # Admin Role
    admin_role = Role(
        tenant_id=tenant.id,
        name="Laboratory Administrator",
        code="LAB_ADMIN",
        is_system_template=False,
    )
    session.add(admin_role)
    await session.flush()

    for p in admin_perms:
        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_id=p.id,
            )
        )

    # Tech Role
    tech_role = Role(
        tenant_id=tenant.id,
        name="Quality Analyst",
        code=f"QA_ANALYST_{prefix}",
        is_system_template=False,
    )
    session.add(tech_role)
    await session.flush()

    # Sections
    sec_chem = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Chemical Section",
        code=f"CHEM_{prefix[:4]}",
        is_active=True,
    )
    sec_mech = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Mechanical Section",
        code=f"MECH_{prefix[:4]}",
        is_active=True,
    )
    session.add_all([sec_chem, sec_mech])
    await session.flush()

    # Admin User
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
        employee_id=f"EMP-ADM-{prefix[:4]}",
        full_name="Facility Administrator",
        official_email=admin_email,
        mobile_number="+919876543210",
        designation="Managing Director",
    )
    session.add(admin_profile)

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )

    session.add(
        PermissionVersion(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            version=1,
        )
    )

    await session.commit()

    return {
        "lab": lab,
        "tenant": tenant,
        "admin_user": admin_user,
        "admin_membership": admin_membership,
        "admin_role": admin_role,
        "tech_role": tech_role,
        "sec_chem": sec_chem,
        "sec_mech": sec_mech,
    }


async def create_test_employee(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    lab_id: uuid.UUID,
    full_name: str,
    email: str,
    emp_code: str,
    role_id: uuid.UUID,
    section_id: uuid.UUID | None = None,
    manager_id: uuid.UUID | None = None,
    status: str = "ACTIVE",
):
    """Creates a full employee record in the laboratory tenant."""
    await set_super_admin_context(session, True)

    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    mem = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        status=status,
        permission_version=1,
    )
    session.add(mem)
    await session.flush()

    prof = EmployeeProfile(
        tenant_id=tenant_id,
        membership_id=mem.id,
        employee_id=emp_code,
        full_name=full_name,
        official_email=email,
        mobile_number="+919876543200",
        designation="Senior Analyst",
        reporting_manager_id=manager_id,
    )
    session.add(prof)

    session.add(
        UserRole(
            tenant_id=tenant_id,
            membership_id=mem.id,
            role_id=role_id,
        )
    )

    if section_id:
        session.add(
            UserSectionAssignment(
                tenant_id=tenant_id,
                membership_id=mem.id,
                section_id=section_id,
            )
        )

    session.add(
        PermissionVersion(
            tenant_id=tenant_id,
            membership_id=mem.id,
            version=1,
        )
    )

    await session.commit()
    return {"user": user, "membership": mem, "profile": prof}


def make_auth_headers(
    user_id: uuid.UUID, tenant_id: uuid.UUID, membership_id: uuid.UUID
) -> dict[str, str]:
    """Issues valid JWT token with tenant_id and membership_id claims."""
    jwt_svc = get_jwt_service()
    tok = jwt_svc.create_access_token(
        subject=str(user_id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant_id,
        membership_id=membership_id,
        permission_version=1,
    )
    return {"Authorization": f"Bearer {tok}"}


# ------------------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_list_employees_with_filtering_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    """Scenario 1: List employees with search, section filter, role filter, status, and pagination."""
    top = await setup_test_facility(db_session, "LST")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    # Create additional employees
    await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Alice Smith",
        f"alice_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-0101",
        top["tech_role"].id,
        top["sec_chem"].id,
    )
    await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Bob Johnson",
        f"bob_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-0102",
        top["tech_role"].id,
        top["sec_mech"].id,
        status="SUSPENDED",
    )

    # 1. List all
    res = await client.get("/api/v1/lab/users", headers=admin_headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total"] >= 3
    assert len(data["users"]) >= 3

    # 2. Filter by search
    res_search = await client.get("/api/v1/lab/users?search=Alice", headers=admin_headers)
    assert res_search.status_code == 200
    assert any(u["full_name"] == "Alice Smith" for u in res_search.json()["users"])
    assert not any(u["full_name"] == "Bob Johnson" for u in res_search.json()["users"])

    # 3. Filter by section
    res_sec = await client.get(
        f"/api/v1/lab/users?section_id={top['sec_chem'].id}", headers=admin_headers
    )
    assert res_sec.status_code == 200
    chem_users = [u["full_name"] for u in res_sec.json()["users"]]
    assert "Alice Smith" in chem_users
    assert "Bob Johnson" not in chem_users

    # 4. Filter by status
    res_susp = await client.get("/api/v1/lab/users?status=SUSPENDED", headers=admin_headers)
    assert res_susp.status_code == 200
    susp_names = [u["full_name"] for u in res_susp.json()["users"]]
    assert "Bob Johnson" in susp_names
    assert "Alice Smith" not in susp_names

    # 5. Pagination
    res_page = await client.get("/api/v1/lab/users?page=1&limit=2", headers=admin_headers)
    assert res_page.status_code == 200
    assert len(res_page.json()["users"]) == 2


@pytest.mark.anyio
async def test_get_employee_detail_hierarchy(client: AsyncClient, db_session: AsyncSession):
    """Scenario 2: Employee detail returns manager profile and direct reports list."""
    top = await setup_test_facility(db_session, "HIE")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    # Manager M
    m = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Manager Mike",
        f"mike_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-MGR",
        top["tech_role"].id,
    )
    # Employee E (reports to M)
    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Employee Eric",
        f"eric_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-EMP",
        top["tech_role"].id,
        manager_id=m["profile"].id,
    )
    # Subordinate S (reports to E)
    await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Subordinate Sam",
        f"sam_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-SUB",
        top["tech_role"].id,
        manager_id=e["profile"].id,
    )

    # Fetch detail of Employee E
    res = await client.get(f"/api/v1/lab/users/{e['membership'].id}", headers=admin_headers)
    assert res.status_code == 200, res.text
    detail = res.json()
    assert detail["full_name"] == "Employee Eric"
    assert detail["reporting_manager"] is not None
    assert detail["reporting_manager"]["full_name"] == "Manager Mike"
    assert len(detail["direct_reports"]) == 1
    assert detail["direct_reports"][0]["full_name"] == "Subordinate Sam"


@pytest.mark.anyio
async def test_update_employee_profile_and_assignments(
    client: AsyncClient, db_session: AsyncSession
):
    """Scenario 3: Update employee profile, designated roles, and section assignments."""
    top = await setup_test_facility(db_session, "UPD")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Charlie Brown",
        f"charlie_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-CH",
        top["tech_role"].id,
    )

    # Initial permission version is 1
    assert e["membership"].permission_version == 1

    update_payload = {
        "full_name": "Dr. Charles Brown",
        "designation": "Lead Chemist",
        "department": "Analytical Chemistry",
        "mobile_number": "+919988776655",
        "section_ids": [str(top["sec_chem"].id)],
        "role_ids": [str(top["tech_role"].id)],
    }

    res = await client.put(
        f"/api/v1/lab/users/{e['membership'].id}", json=update_payload, headers=admin_headers
    )
    assert res.status_code == 200, res.text
    updated = res.json()
    assert updated["full_name"] == "Dr. Charles Brown"
    assert updated["designation"] == "Lead Chemist"
    assert updated["department"] == "Analytical Chemistry"
    assert updated["mobile_number"] == "+919988776655"
    assert len(updated["sections"]) == 1
    assert updated["sections"][0]["name"] == "Chemical Section"
    # Permission version bumped
    assert updated["permission_version"] == 2


@pytest.mark.anyio
async def test_cyclic_reporting_manager_detection(client: AsyncClient, db_session: AsyncSession):
    """Scenario 4: Cycle detection rejects self-reporting and indirect subordinate hierarchy cycles."""
    top = await setup_test_facility(db_session, "CYC")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    # Manager M
    m = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Manager Mary",
        f"mary_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-MM",
        top["tech_role"].id,
    )
    # Employee E reports to M
    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Employee Ed",
        f"ed_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-ED",
        top["tech_role"].id,
        manager_id=m["profile"].id,
    )

    # 1. Direct Self-Cycle
    res_self = await client.put(
        f"/api/v1/lab/users/{e['membership'].id}",
        json={"reporting_manager_id": str(e["profile"].id)},
        headers=admin_headers,
    )
    assert res_self.status_code == 400
    assert "own reporting manager" in res_self.text.lower()

    # 2. Indirect Cycle: Try to make Manager M report to Employee E (E already reports to M)
    res_cycle = await client.put(
        f"/api/v1/lab/users/{m['membership'].id}",
        json={"reporting_manager_id": str(e["profile"].id)},
        headers=admin_headers,
    )
    assert res_cycle.status_code == 400
    assert "circular reporting hierarchy detected" in res_cycle.text.lower()


@pytest.mark.anyio
async def test_suspend_and_reactivate_user(client: AsyncClient, db_session: AsyncSession):
    """Scenario 5: Suspending an employee revokes sessions and bumps version; reactivating restores."""
    top = await setup_test_facility(db_session, "SUS")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Dave Miller",
        f"dave_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-DM",
        top["tech_role"].id,
    )

    # Create dummy active session for employee
    await set_super_admin_context(db_session, True)
    now = datetime.now(UTC)
    sess = UserSession(
        tenant_id=tenant_id,
        membership_id=e["membership"].id,
        user_id=e["user"].id,
        refresh_token_hash=f"dummy_hash_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    db_session.add(sess)
    await db_session.commit()

    # 1. Suspend
    sus_res = await client.post(
        f"/api/v1/lab/users/{e['membership'].id}/suspend",
        json={"reason": "Security protocol compliance review"},
        headers=admin_headers,
    )
    assert sus_res.status_code == 200, sus_res.text
    assert sus_res.json()["status"] == "SUSPENDED"

    # Verify session was invalidated in DB
    await set_super_admin_context(db_session, True)
    refreshed_sess = (
        await db_session.execute(select(UserSession).where(UserSession.id == sess.id))
    ).scalar_one()
    assert refreshed_sess.is_active is False

    # 2. Reactivate
    act_res = await client.post(
        f"/api/v1/lab/users/{e['membership'].id}/activate", headers=admin_headers
    )
    assert act_res.status_code == 200, act_res.text
    assert act_res.json()["status"] == "ACTIVE"


@pytest.mark.anyio
async def test_deactivate_user_soft_deletion(client: AsyncClient, db_session: AsyncSession):
    """Scenario 6: Soft deactivation sets status DEACTIVATED, revokes sessions, retains row."""
    top = await setup_test_facility(db_session, "DEA")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Grace Hopper",
        f"grace_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-GH",
        top["tech_role"].id,
    )

    res = await client.post(
        f"/api/v1/lab/users/{e['membership'].id}/deactivate",
        json={"reason": "Voluntary separation"},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "DEACTIVATED"

    # Row is preserved in DB
    await set_super_admin_context(db_session, True)
    mem_db = (
        await db_session.execute(
            select(UserTenantMembership).where(UserTenantMembership.id == e["membership"].id)
        )
    ).scalar_one()
    assert mem_db.status == "DEACTIVATED"

    # Permanently delete employee
    del_res = await client.delete(
        f"/api/v1/lab/users/{e['membership'].id}",
        headers=admin_headers,
    )
    assert del_res.status_code == 200, del_res.text
    assert del_res.json()["status"] == "DELETED"

    # Verify deleted from DB
    deleted_mem = (
        await db_session.execute(
            select(UserTenantMembership).where(UserTenantMembership.id == e["membership"].id)
        )
    ).scalar_one_or_none()
    assert deleted_mem is None


@pytest.mark.anyio
async def test_last_admin_protection_prevents_deactivation_and_suspension(
    client: AsyncClient, db_session: AsyncSession
):
    """Scenario 7: Last Admin Protection prevents deactivation, suspension, or demoting sole admin."""
    top = await setup_test_facility(db_session, "PROT")
    tenant_id = top["tenant"].id
    admin_mem_id = top["admin_membership"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, admin_mem_id)

    # 1. Sole Admin cannot be suspended
    sus_res = await client.post(
        f"/api/v1/lab/users/{admin_mem_id}/suspend",
        json={"reason": "Accidental self-suspension"},
        headers=admin_headers,
    )
    assert sus_res.status_code == 409
    assert "sole active laboratory administrator" in sus_res.text.lower()

    # 2. Sole Admin cannot be deactivated
    dea_res = await client.post(
        f"/api/v1/lab/users/{admin_mem_id}/deactivate",
        json={"reason": "Accidental self-deactivation"},
        headers=admin_headers,
    )
    assert dea_res.status_code == 409
    assert "sole active laboratory administrator" in dea_res.text.lower()

    # 3. Sole Admin cannot be deleted
    del_admin_res = await client.delete(
        f"/api/v1/lab/users/{admin_mem_id}",
        headers=admin_headers,
    )
    assert del_admin_res.status_code == 409
    assert "sole active laboratory administrator" in del_admin_res.text.lower()

    # 4. Sole Admin cannot have admin role stripped away
    role_res = await client.put(
        f"/api/v1/lab/users/{admin_mem_id}",
        json={"role_ids": [str(top["tech_role"].id)]},  # Demoting to tech role
        headers=admin_headers,
    )
    assert role_res.status_code == 409
    assert "sole active laboratory administrator" in role_res.text.lower()


@pytest.mark.anyio
async def test_audit_logging_on_user_lifecycle(client: AsyncClient, db_session: AsyncSession):
    """Scenario 8: AccessAuditLog records USER_UPDATED, USER_SUSPENDED, USER_ACTIVATED, USER_DEACTIVATED."""
    top = await setup_test_facility(db_session, "AUDIT")
    tenant_id = top["tenant"].id
    lab_id = top["lab"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    e = await create_test_employee(
        db_session,
        tenant_id,
        lab_id,
        "Audit Target",
        f"audit_target_{uuid.uuid4().hex[:6]}@lab.local",
        "EMP-AUD",
        top["tech_role"].id,
    )

    mem_id = e["membership"].id

    # Update
    await client.put(
        f"/api/v1/lab/users/{mem_id}",
        json={"designation": "Principal Scientist"},
        headers=admin_headers,
    )
    # Suspend
    await client.post(
        f"/api/v1/lab/users/{mem_id}/suspend",
        json={"reason": "Auditing protocol"},
        headers=admin_headers,
    )
    # Activate
    await client.post(f"/api/v1/lab/users/{mem_id}/activate", headers=admin_headers)
    # Deactivate
    await client.post(
        f"/api/v1/lab/users/{mem_id}/deactivate",
        json={"reason": "End of contract"},
        headers=admin_headers,
    )

    # Check audit logs
    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(AccessAuditLog).where(
                    AccessAuditLog.tenant_id == tenant_id,
                    AccessAuditLog.target_membership_id == mem_id,
                )
            )
        )
        .scalars()
        .all()
    )

    events = [a.event_type for a in audits]
    assert "USER_UPDATED" in events
    assert "USER_SUSPENDED" in events
    assert "USER_ACTIVATED" in events
    assert "USER_DEACTIVATED" in events
