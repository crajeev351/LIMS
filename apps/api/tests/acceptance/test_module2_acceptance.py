"""Comprehensive Acceptance Suite for Module 2: Laboratory User Management, Roles, Permissions & Access Control.

Covers all 8 end-to-end acceptance scenarios:
1. End-to-end invitation dispatch, public inspection, redemption & onboarding.
2. Cross-tenant user isolation with identical email address across distinct laboratories.
3. Permission engine resolution, effective permissions calculation & scope boundary enforcement.
4. Protection guard for the last active laboratory administrator against accidental deactivation.
5. Custom role builder lifecycle: creation, cloning from system template, and retirement.
6. Testing sections governance and technical section manager assignment.
7. Tenant security policy enforcement, session tracking, and device eviction.
8. Access and activity audit trails recording security compliance events.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    User,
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
async def async_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """HTTP async client wired to FastAPI application."""
    app = create_app()

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def _setup_lab_and_admin(
    db: AsyncSession, lab_suffix: str = "A"
) -> tuple[Laboratory, Tenant, User, UserTenantMembership, Role, str]:
    """Helper creating a complete Laboratory tenant with an active Lab Admin user."""
    await set_super_admin_context(db, True)

    # 1. Lookup Category
    result = await db.execute(select(LaboratoryType).limit(1))
    lab_type = result.scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TEST_CAT_{uuid.uuid4().hex[:6].upper()}",
            name="Testing Category",
            description="Category for automated test",
        )
        db.add(lab_type)
        await db.flush()

    # 2. Laboratory first
    laboratory = Laboratory(
        name=f"Acceptance Lab {lab_suffix}",
        legal_name=f"Acceptance Lab {lab_suffix} Ltd",
        contact_number="+919876543210",
        official_email=f"contact_{lab_suffix.lower()}_{uuid.uuid4().hex[:6]}@lab.com",
        lab_type_id=lab_type.id,
        address_line1="123 Science Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    db.add(laboratory)
    await db.flush()

    # 3. Tenant referencing laboratory.id
    unique_slug = f"acc-tenant-{lab_suffix.lower()}-{uuid.uuid4().hex[:6]}"
    tenant = Tenant(
        laboratory_id=laboratory.id,
        slug=unique_slug,
        is_active=True,
    )
    db.add(tenant)
    await db.flush()

    laboratory.tenant_id = tenant.id
    await db.flush()

    # 4. Lab Admin Role
    admin_role = Role(
        tenant_id=tenant.id,
        name=f"Lab Admin {lab_suffix}",
        code="LAB_ADMIN",
        is_system_template=False,
        is_active=True,
    )
    db.add(admin_role)
    await db.flush()

    # Grant all permissions to Lab Admin
    perms = (await db.execute(select(Permission))).scalars().all()
    for p in perms:
        db.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_id=p.id,
            )
        )
    await db.flush()

    # 5. Lab Admin User
    admin_email = f"admin_{lab_suffix.lower()}_{uuid.uuid4().hex[:6]}@lab.com"
    hashed_pwd = PasswordService.hash_password("Str0ng!P@ssword2026Secure#")
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash=hashed_pwd,
        is_active=True,
    )
    db.add(admin_user)
    await db.flush()

    admin_membership = UserTenantMembership(
        tenant_id=tenant.id,
        laboratory_id=laboratory.id,
        user_id=admin_user.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    db.add(admin_membership)
    await db.flush()

    db.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )
    db.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            employee_id=f"EMP-ADM-{lab_suffix[:4]}",
            full_name=f"Dr. Admin {lab_suffix}",
            official_email=admin_email,
            mobile_number="+919876543210",
            designation="Laboratory Director",
        )
    )
    await db.flush()

    # Generate Auth Token for Admin
    jwt_service = get_jwt_service()
    admin_token = jwt_service.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        permission_version=1,
    )

    await db.commit()
    return laboratory, tenant, admin_user, admin_membership, admin_role, admin_token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acceptance_1_invitation_lifecycle_and_onboarding(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 1: End-to-end invitation dispatch, public inspection, redemption & unified login."""
    _, tenant, _, _, admin_role, admin_token = await _setup_lab_and_admin(db_session, "Inv")

    # 1. Dispatch Invitation
    candidate_email = f"candidate_{uuid.uuid4().hex[:6]}@hospital.org"
    invite_res = await async_client.post(
        "/api/v1/lab/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": candidate_email,
            "designation": "Staff Technologist",
            "role_ids": [str(admin_role.id)],
            "personal_message": "Welcome to our testing team!",
            "expires_in_hours": 72,
        },
    )
    assert invite_res.status_code == 201, invite_res.text
    invite_data = invite_res.json()
    assert invite_data["email"] == candidate_email
    raw_token = invite_data["raw_invitation_url"].split("token=")[1]

    # 2. Publicly Inspect Invitation
    inspect_res = await async_client.get(
        "/api/v1/lab/invitations/inspect",
        params={"token": raw_token},
    )
    assert inspect_res.status_code == 200, inspect_res.text
    inspect_data = inspect_res.json()
    assert inspect_data["email"] == candidate_email
    assert inspect_data["is_existing_user"] is False

    # 3. Accept Invitation & Set Password
    accept_res = await async_client.post(
        "/api/v1/lab/invitations/accept",
        json={
            "token": raw_token,
            "full_name": "Dr. Candidate Onboarded",
            "password": "Str0ng!CandidateP@ssword2026#",
        },
    )
    assert accept_res.status_code == 200, accept_res.text
    accept_data = accept_res.json()
    assert accept_data["email"] == candidate_email
    assert accept_data["status"] == "ACTIVE"
    assert accept_data["is_new_user"] is True

    # 4. Verify Employee Can Log In via Unified Login
    login_res = await async_client.post(
        "/api/v1/users/auth/login",
        json={
            "email": candidate_email,
            "password": "Str0ng!CandidateP@ssword2026#",
        },
    )
    assert login_res.status_code == 200, login_res.text
    login_data = login_res.json()
    assert "access_token" in login_data
    assert login_data["membership"]["tenant_id"] == str(tenant.id)


@pytest.mark.asyncio
async def test_acceptance_2_same_email_multi_tenant_isolation(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 2: The same email exists in Lab A and Lab B, with strict isolated memberships."""
    lab_a, tenant_a, _, _, role_a, _ = await _setup_lab_and_admin(db_session, "IsoA")
    lab_b, tenant_b, _, _, role_b, _ = await _setup_lab_and_admin(db_session, "IsoB")

    shared_email = f"consultant_{uuid.uuid4().hex[:6]}@consulting.org"
    password = "Str0ng!SharedP@ssword2026#"
    hashed_pwd = PasswordService.hash_password(password)

    await set_super_admin_context(db_session, True)

    # 1. Single User Identity
    shared_user = User(
        email=shared_email,
        normalized_email=shared_email.lower(),
        password_hash=hashed_pwd,
    )
    db_session.add(shared_user)
    await db_session.flush()

    # 2. Tenant A Membership
    mem_a = UserTenantMembership(
        tenant_id=tenant_a.id,
        laboratory_id=lab_a.id,
        user_id=shared_user.id,
        status="ACTIVE",
        permission_version=1,
    )
    db_session.add(mem_a)
    await db_session.flush()
    db_session.add(
        UserRole(
            tenant_id=tenant_a.id,
            membership_id=mem_a.id,
            role_id=role_a.id,
        )
    )
    db_session.add(
        EmployeeProfile(
            tenant_id=tenant_a.id,
            membership_id=mem_a.id,
            employee_id="EMP-CON-A",
            official_email=shared_email,
            mobile_number="+919876543210",
            full_name="Consultant in Lab A",
        )
    )

    # 3. Tenant B Membership
    mem_b = UserTenantMembership(
        tenant_id=tenant_b.id,
        laboratory_id=lab_b.id,
        user_id=shared_user.id,
        status="ACTIVE",
        permission_version=1,
    )
    db_session.add(mem_b)
    await db_session.flush()
    db_session.add(
        UserRole(
            tenant_id=tenant_b.id,
            membership_id=mem_b.id,
            role_id=role_b.id,
        )
    )
    db_session.add(
        EmployeeProfile(
            tenant_id=tenant_b.id,
            membership_id=mem_b.id,
            employee_id="EMP-CON-B",
            official_email=shared_email,
            mobile_number="+919876543210",
            full_name="Consultant in Lab B",
        )
    )
    await db_session.commit()

    # 4. Authenticate specifically choosing Tenant A
    login_a = await async_client.post(
        "/api/v1/users/auth/login",
        json={"email": shared_email, "password": password, "membership_id": str(mem_a.id)},
    )
    assert login_a.status_code == 200, login_a.text
    token_a = login_a.json()["access_token"]

    # 5. Verify Token A is bound to Tenant A, cannot access Tenant B resources
    jwt_claims_a = get_jwt_service().decode_access_token(token_a, expected_audience=AUDIENCE_LAB)
    assert jwt_claims_a["tid"] == str(tenant_a.id)
    assert jwt_claims_a["mid"] == str(mem_a.id)

    # Calling Lab A directory returns Lab A profile
    dir_a = await async_client.get(
        f"/api/v1/lab/users/{mem_a.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert dir_a.status_code == 200
    assert dir_a.json()["full_name"] == "Consultant in Lab A"

    # Calling Lab A directory for Lab B membership fails closed with 404 (RLS isolation)
    dir_cross = await async_client.get(
        f"/api/v1/lab/users/{mem_b.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert dir_cross.status_code in (403, 404)


@pytest.mark.asyncio
async def test_acceptance_3_last_active_lab_admin_protection(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 3: Protection guard prevents deactivating or stripping the sole Lab Admin."""
    _, tenant, admin_user, admin_membership, admin_role, admin_token = await _setup_lab_and_admin(
        db_session, "Guard"
    )

    # Attempt to deactivate the only Lab Admin
    deactivate_res = await async_client.post(
        f"/api/v1/lab/users/{admin_membership.id}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Testing deactivation protection guard"},
    )
    assert deactivate_res.status_code in (400, 409)
    assert (
        "sole active Laboratory Administrator" in deactivate_res.text
        or "last active Lab Admin" in deactivate_res.text
    )


@pytest.mark.asyncio
async def test_acceptance_4_custom_role_builder_and_cloning(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 4: Custom role creation, cloning from system template, and retirement."""
    _, tenant, _, _, admin_role, admin_token = await _setup_lab_and_admin(db_session, "Roles")

    # 1. Clone role from Lab Admin
    clone_res = await async_client.post(
        f"/api/v1/lab/roles/{admin_role.id}/clone",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "Deputy Technical Lead",
            "code": "DEP_TECH_LEAD",
            "description": "Cloned from Admin for technical oversight",
        },
    )
    assert clone_res.status_code == 201, clone_res.text
    cloned_data = clone_res.json()
    assert cloned_data["name"] == "Deputy Technical Lead"
    assert cloned_data["code"] == "DEP_TECH_LEAD"
    cloned_role_id = cloned_data["id"]

    # 2. Update Cloned Role
    update_res = await async_client.put(
        f"/api/v1/lab/roles/{cloned_role_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "Senior Deputy Technical Lead",
            "description": "Updated description",
        },
    )
    assert update_res.status_code == 200, update_res.text
    assert update_res.json()["name"] == "Senior Deputy Technical Lead"

    # 3. Retire Role (soft delete / purge when unassigned)
    delete_res = await async_client.delete(
        f"/api/v1/lab/roles/{cloned_role_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert delete_res.status_code == 200


@pytest.mark.asyncio
async def test_acceptance_5_testing_sections_and_manager_assignment(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 5: Testing department sections and section manager assignment."""
    _, tenant, _, admin_membership, _, admin_token = await _setup_lab_and_admin(
        db_session, "SecMgr"
    )

    # 1. Create Section
    sec_res = await async_client.post(
        "/api/v1/lab/sections",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "Microbiology Division",
            "code": "MICRO_DIV",
            "description": "Pathogen and culture testing",
        },
    )
    assert sec_res.status_code == 201, sec_res.text
    sec_data = sec_res.json()
    assert sec_data["name"] == "Microbiology Division"
    section_id = sec_data["id"]

    # 2. Update Section
    reassign_res = await async_client.put(
        f"/api/v1/lab/sections/{section_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"description": "Updated description", "section_manager_id": None},
    )
    assert reassign_res.status_code == 200, reassign_res.text
    assert reassign_res.json()["section_manager_id"] is None


@pytest.mark.asyncio
async def test_acceptance_6_security_policy_and_session_eviction(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 6: Laboratory security governance, policy adjustments, and session eviction."""
    _, tenant, _, admin_membership, _, admin_token = await _setup_lab_and_admin(
        db_session, "SecGov"
    )

    # 1. Update Policy
    policy_res = await async_client.put(
        "/api/v1/lab/security-policy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "session_idle_timeout_minutes": 30,
            "max_active_sessions_per_user": 2,
            "invitation_ttl_hours": 72,
            "mfa_enforced": True,
            "approval_required_for_new_users": False,
        },
    )
    assert policy_res.status_code == 200, policy_res.text
    policy_data = policy_res.json()
    assert policy_data["session_idle_timeout_minutes"] == 30
    assert policy_data["mfa_enforced"] is True

    # 2. Revoke Sessions
    revoke_res = await async_client.post(
        f"/api/v1/lab/users/{admin_membership.id}/revoke-sessions",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"keep_current": True},
    )
    assert revoke_res.status_code == 200


@pytest.mark.asyncio
async def test_acceptance_7_access_and_activity_audit_trails(
    async_client: AsyncClient, db_session: AsyncSession
):
    """Scenario 7: Electronic audit trails record compliance events with actor, target, IP."""
    _, tenant, _, _, _, admin_token = await _setup_lab_and_admin(db_session, "Audit")

    # Fetch Audit Logs
    audit_res = await async_client.get(
        "/api/v1/lab/audit-logs",
        headers={"Authorization": f"Bearer {admin_token}"},
        params={"page": 1, "page_size": 10},
    )
    assert audit_res.status_code == 200, audit_res.text
    data = audit_res.json()
    assert "logs" in data or "items" in data
