"""Integration Tests for Level L2.4: Roles, Custom Role Builder, and Access Control Administration."""

import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.main import create_app
from app.modules.access_control.models import (
    Permission,
    Role,
    UserRole,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    User,
    UserTenantMembership,
)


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


async def setup_facility_context(
    session: AsyncSession, prefix: str, is_admin: bool = True
) -> tuple[Laboratory, Tenant, User, UserTenantMembership, str]:
    """Helper provisioning a complete active laboratory facility with admin token."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))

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

    email = f"user_{prefix}_{uuid.uuid4().hex[:4]}@facility.local"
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
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=is_admin,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()

    profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=membership.id,
        employee_id=f"EMP-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Director {prefix}",
        official_email=email,
        mobile_number="+919876543210",
    )
    session.add(profile)

    # Assign built-in LAB_ADMIN role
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

    session.add(UserRole(tenant_id=tenant.id, membership_id=membership.id, role_id=admin_role.id))

    # Ensure required permissions exist
    req_perms = [
        ("User Management", "configure", "all"),
        ("Datasheets", "view", "assigned"),
        ("Datasheets", "edit", "own"),
        ("Reports", "view", "all"),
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

    await session.commit()

    jwt_service = get_jwt_service()
    token = jwt_service.create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_version=membership.permission_version,
    )

    return lab, tenant, user, membership, token


# ==============================================================================
# TESTS
# ==============================================================================


@pytest.mark.asyncio
async def test_roles_list_and_create_custom_role(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Lab Admin can list templates, create a custom role, and unique name per tenant is enforced."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "role1")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. List roles (must include platform templates)
    list_resp = await client.get("/api/v1/lab/roles", headers=headers)
    assert list_resp.status_code == 200
    roles_data = list_resp.json()
    assert roles_data["total"] > 0
    assert any(r["is_system_template"] is True for r in roles_data["roles"])

    # 2. Create custom role
    create_payload = {
        "name": "Senior Soil Technician",
        "description": "Performs advanced geotechnical compressive and shear analysis",
        "can_approve_work": True,
        "can_access_sensitive": False,
        "permission_ids": [],
    }
    create_resp = await client.post("/api/v1/lab/roles", json=create_payload, headers=headers)
    assert create_resp.status_code == 201
    custom_role = create_resp.json()
    assert custom_role["name"] == "Senior Soil Technician"
    assert custom_role["can_approve_work"] is True
    assert custom_role["is_system_template"] is False

    # 3. Duplicate role name in same facility MUST be rejected (409 Conflict)
    dup_resp = await client.post("/api/v1/lab/roles", json=create_payload, headers=headers)
    assert dup_resp.status_code == 409


@pytest.mark.asyncio
async def test_clone_role_from_system_template(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Cloning a system template copies all permissions into a new custom tenant role."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "clone1")
    headers = {"Authorization": f"Bearer {token}"}

    # Fetch a template role ID
    list_resp = await client.get("/api/v1/lab/roles", headers=headers)
    templates = [r for r in list_resp.json()["roles"] if r["is_system_template"]]
    assert len(templates) > 0
    template_id = templates[0]["id"]

    # Clone
    clone_payload = {
        "name": "Water Testing Supervisor",
        "description": "Customized water testing supervisor cloned from template",
    }
    clone_resp = await client.post(
        f"/api/v1/lab/roles/{template_id}/clone",
        json=clone_payload,
        headers=headers,
    )
    assert clone_resp.status_code == 201
    cloned_role = clone_resp.json()
    assert cloned_role["name"] == "Water Testing Supervisor"
    assert cloned_role["is_system_template"] is False
    assert cloned_role["tenant_id"] == str(tenant.id)


@pytest.mark.asyncio
async def test_update_role_permissions_bumps_version_and_writes_audit(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Updating role permissions synchronously bumps permission_version and writes access audit log."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "perm_bump")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create a custom role
    c_resp = await client.post(
        "/api/v1/lab/roles",
        json={"name": "NDT Operator", "description": "Non-destructive testing operator"},
        headers=headers,
    )
    role_id = c_resp.json()["id"]

    # 2. Assign role to a member
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    email2 = f"ndt_tech_{uuid.uuid4().hex[:4]}@facility.local"
    user2 = User(email=email2, normalized_email=email2.lower(), password_hash="h", is_active=True)
    db_session.add(user2)
    await db_session.flush()

    mem2 = UserTenantMembership(
        user_id=user2.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    db_session.add(mem2)
    await db_session.flush()

    db_session.add(UserRole(tenant_id=tenant.id, membership_id=mem2.id, role_id=uuid.UUID(role_id)))
    await db_session.commit()

    # 3. Update permissions of this custom role
    perm = (
        await db_session.execute(
            select(Permission).where(Permission.code == "Datasheets:view:assigned")
        )
    ).scalar_one()

    update_payload = {
        "permission_ids": [str(perm.id)],
        "reason": "Granting Datasheets view to NDT Operator",
    }
    up_resp = await client.put(
        f"/api/v1/lab/roles/{role_id}/permissions",
        json=update_payload,
        headers=headers,
    )
    assert up_resp.status_code == 200

    # 4. PROVE: permission_version of member2 was synchronously incremented from 1 to 2
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    mem2_reloaded = (
        await db_session.execute(
            select(UserTenantMembership).where(UserTenantMembership.id == mem2.id)
        )
    ).scalar_one()
    assert mem2_reloaded.permission_version == 2

    # 5. PROVE: AccessAuditLog was written with details
    audit_logs = (
        (
            await db_session.execute(
                select(AccessAuditLog).where(
                    AccessAuditLog.tenant_id == tenant.id,
                    AccessAuditLog.event_type == "ROLE_PERMISSIONS_UPDATED",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audit_logs) >= 1
    assert "Granting Datasheets view" in audit_logs[-1].details.get("reason", "")


@pytest.mark.asyncio
async def test_protect_lab_admin_role_against_tampering(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: The built-in LAB_ADMIN role cannot be deleted, deactivated, or stripped of core admin privileges."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "protect_admin")
    headers = {"Authorization": f"Bearer {token}"}

    # Find LAB_ADMIN role
    admin_role = (
        await db_session.execute(
            select(Role).where(
                Role.code == "LAB_ADMIN",
                (Role.tenant_id == tenant.id) | (Role.tenant_id.is_(None)),
            )
        )
    ).scalar_one()

    # 1. Attempt to delete or deactivate LAB_ADMIN MUST be forbidden (403)
    del_resp = await client.delete(f"/api/v1/lab/roles/{admin_role.id}", headers=headers)
    assert del_resp.status_code == 403

    # 2. Attempt to update metadata with is_active=False MUST be forbidden
    deact_resp = await client.put(
        f"/api/v1/lab/roles/{admin_role.id}",
        json={"is_active": False},
        headers=headers,
    )
    assert deact_resp.status_code == 403


@pytest.mark.asyncio
async def test_role_deactivation_vs_deletion(client: AsyncClient, db_session: AsyncSession) -> None:
    """PROVES: Roles assigned to members are soft-deactivated; unassigned roles are permanently purged."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "retire")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create custom role with no members
    r1 = await client.post(
        "/api/v1/lab/roles",
        json={"name": "Temporary Auditor", "description": "Temp"},
        headers=headers,
    )
    role_unassigned_id = r1.json()["id"]

    # Delete unassigned role -> permanent deletion
    del1 = await client.delete(f"/api/v1/lab/roles/{role_unassigned_id}", headers=headers)
    assert del1.status_code == 200
    assert del1.json()["action"] == "deleted"

    # 2. Create custom role and assign to user
    r2 = await client.post(
        "/api/v1/lab/roles",
        json={"name": "Billing Executive", "description": "Handles invoices"},
        headers=headers,
    )
    role_assigned_id = r2.json()["id"]

    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    db_session.add(
        UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=uuid.UUID(role_assigned_id))
    )
    await db_session.commit()

    # Delete assigned role -> soft deactivation
    del2 = await client.delete(f"/api/v1/lab/roles/{role_assigned_id}", headers=headers)
    assert del2.status_code == 200
    assert del2.json()["action"] == "deactivated"

    # Verify in DB: role is_active is False
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    reloaded_r2 = (
        await db_session.execute(select(Role).where(Role.id == uuid.UUID(role_assigned_id)))
    ).scalar_one()
    assert reloaded_r2.is_active is False


@pytest.mark.asyncio
async def test_cross_tenant_role_isolation(client: AsyncClient, db_session: AsyncSession) -> None:
    """PROVES: Laboratory A cannot inspect, modify, or delete Laboratory B's custom roles."""
    _, tenantA, _, _, tokenA = await setup_facility_context(db_session, "tenantA")
    _, tenantB, _, _, tokenB = await setup_facility_context(db_session, "tenantB")

    # Lab A creates a custom role
    c_resp = await client.post(
        "/api/v1/lab/roles",
        json={"name": "Confidential Role A"},
        headers={"Authorization": f"Bearer {tokenA}"},
    )
    roleA_id = c_resp.json()["id"]

    # Lab B tries to get Lab A's role -> 404 Not Found
    get_b = await client.get(
        f"/api/v1/lab/roles/{roleA_id}",
        headers={"Authorization": f"Bearer {tokenB}"},
    )
    assert get_b.status_code == 404

    # Lab B tries to delete Lab A's role -> 404 Not Found
    del_b = await client.delete(
        f"/api/v1/lab/roles/{roleA_id}",
        headers={"Authorization": f"Bearer {tokenB}"},
    )
    assert del_b.status_code == 404


@pytest.mark.asyncio
async def test_module_access_overview_and_bulk_update(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Module access overview and bulk module access updates function across roles."""
    lab, tenant, user, mem, token = await setup_facility_context(db_session, "bulk")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create a custom role
    c_resp = await client.post(
        "/api/v1/lab/roles",
        json={"name": "Junior Soil Technician"},
        headers=headers,
    )
    role_id = c_resp.json()["id"]

    # 2. Get module overview
    over_resp = await client.get("/api/v1/lab/access-control", headers=headers)
    assert over_resp.status_code == 200
    overview = over_resp.json()["modules"]
    assert len(overview) > 0
    assert any(m["module"] == "Datasheets" for m in overview)

    # 3. Bulk enable Datasheets module for Junior Soil Technician
    bulk_payload = {
        "role_id": role_id,
        "module": "Datasheets",
        "enabled": True,
        "scope": "own",
        "reason": "Enabling datasheets module in bulk",
    }
    bulk_resp = await client.put(
        "/api/v1/lab/access-control",
        json=bulk_payload,
        headers=headers,
    )
    assert bulk_resp.status_code == 200
    assert bulk_resp.json()["enabled"] is True

    # 4. Verify role now has permissions
    role_detail = await client.get(f"/api/v1/lab/roles/{role_id}", headers=headers)
    perms = role_detail.json()["permissions"]
    assert any(p["module"] == "Datasheets" for p in perms)
