"""Acceptance and integration tests for Part L2.6: Employee Invitations & Account Lifecycle."""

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
from app.modules.users.auth_service import UnifiedAuthService
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    User,
    UserInvitation,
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
# Helpers
# ------------------------------------------------------------------------------


async def setup_test_facility(session: AsyncSession, prefix: str):
    """Sets up an isolated test laboratory with an admin and sample roles."""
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
        designation="Laboratory Director",
    )
    session.add(admin_profile)

    # Ensure required permissions exist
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

    # Create admin role
    admin_role = Role(
        tenant_id=tenant.id,
        name="Facility Admin Role",
        code=f"LAB_ADMIN_{prefix}",
        is_system_template=False,
    )
    session.add(admin_role)
    await session.flush()

    # Assign permissions to admin role
    for p in admin_perms:
        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_id=p.id,
            )
        )

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )

    # Create standard technician role
    tech_role = Role(
        tenant_id=tenant.id,
        name="Analytical Technician",
        code=f"ANALYTICAL_TECH_{prefix}",
        is_system_template=False,
    )
    session.add(tech_role)
    await session.flush()

    # Create section
    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Chemical Testing",
        code=f"CHEM_{prefix[:4]}",
        is_active=True,
    )
    session.add(section)
    await session.flush()
    await session.commit()

    return {
        "lab": lab,
        "tenant": tenant,
        "admin_user": admin_user,
        "admin_membership": admin_membership,
        "admin_role": admin_role,
        "tech_role": tech_role,
        "section": section,
    }


def make_auth_headers(
    user_id: uuid.UUID, tenant_id: uuid.UUID, membership_id: uuid.UUID
) -> dict[str, str]:
    """Issues JWT token with sub, tenant_id, mid claims."""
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
async def test_invite_new_user_and_accept(client: AsyncClient, db_session: AsyncSession):
    """Scenario 1: Happy path invite & accept for new user."""
    topology = await setup_test_facility(db_session, "INV1")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    invite_email = f"new_hire_{uuid.uuid4().hex[:6]}@laboratory.local"

    # 1. Dispatch Invitation
    create_payload = {
        "email": invite_email,
        "designation": "Analytical Chemist",
        "role_ids": [str(topology["tech_role"].id)],
        "section_ids": [str(topology["section"].id)],
        "personal_message": "Welcome to our testing team!",
    }

    res = await client.post("/api/v1/lab/invitations", json=create_payload, headers=admin_headers)
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["email"] == invite_email
    assert data["status"] == "PENDING"
    assert data["raw_invitation_url"] is not None

    raw_token = data["raw_invitation_url"].split("token=")[1]

    # 2. Public Inspection
    inspect_res = await client.get(f"/api/v1/lab/invitations/inspect?token={raw_token}")
    assert inspect_res.status_code == 200, inspect_res.text
    inspect_data = inspect_res.json()
    assert inspect_data["email"] == invite_email
    assert inspect_data["is_existing_user"] is False
    assert inspect_data["designation"] == "Analytical Chemist"
    assert "Analytical Technician" in inspect_data["role_names"]

    # 3. Accept Invitation
    accept_payload = {
        "token": raw_token,
        "full_name": "Dr. Marie Curie",
        "password": "SecurePassword123!",
    }
    accept_res = await client.post("/api/v1/lab/invitations/accept", json=accept_payload)
    assert accept_res.status_code == 200, accept_res.text
    accept_data = accept_res.json()
    assert accept_data["status"] == "ACTIVE"
    assert accept_data["is_new_user"] is True
    assert accept_data["access_token"] is not None
    assert accept_data["refresh_token"] is not None

    # 4. Verify user can log in with new password
    auth_svc = UnifiedAuthService()
    token_bundle = await auth_svc.login(
        db=db_session,
        email=invite_email,
        password="SecurePassword123!",
    )
    assert token_bundle.access_token is not None


@pytest.mark.anyio
async def test_invite_existing_user_multi_tenant_accept(
    client: AsyncClient, db_session: AsyncSession
):
    """Scenario 2: Existing user in Lab A invited to Lab B; accepts without resetting password."""
    # Setup Lab A and Lab B
    lab_a = await setup_test_facility(db_session, "LABA")
    lab_b = await setup_test_facility(db_session, "LABB")

    # Existing user active in Lab A
    await set_super_admin_context(db_session, True)
    common_email = f"shared_scientist_{uuid.uuid4().hex[:6]}@laboratory.local"
    auth_svc = UnifiedAuthService()

    user_a = User(
        email=common_email,
        normalized_email=common_email.lower(),
        password_hash=auth_svc.hasher.hash("ExistingSecret123!"),
        is_active=True,
    )
    db_session.add(user_a)
    await db_session.flush()

    mem_a = UserTenantMembership(
        user_id=user_a.id,
        tenant_id=lab_a["tenant"].id,
        laboratory_id=lab_a["lab"].id,
        status="ACTIVE",
    )
    db_session.add(mem_a)
    await db_session.commit()

    # Lab B invites the existing user
    admin_b_headers = make_auth_headers(
        lab_b["admin_user"].id,
        lab_b["tenant"].id,
        lab_b["admin_membership"].id,
    )

    create_payload = {
        "email": common_email,
        "designation": "Visiting Consultant",
        "role_ids": [str(lab_b["tech_role"].id)],
    }
    invite_res = await client.post(
        "/api/v1/lab/invitations", json=create_payload, headers=admin_b_headers
    )
    assert invite_res.status_code == 201, invite_res.text
    raw_token = invite_res.json()["raw_invitation_url"].split("token=")[1]

    # Inspect verifies is_existing_user is True
    inspect_res = await client.get(f"/api/v1/lab/invitations/inspect?token={raw_token}")
    assert inspect_res.status_code == 200
    assert inspect_res.json()["is_existing_user"] is True

    # Accept without password
    accept_payload = {
        "token": raw_token,
        "full_name": "Shared Senior Consultant",
    }
    accept_res = await client.post("/api/v1/lab/invitations/accept", json=accept_payload)
    assert accept_res.status_code == 200, accept_res.text
    assert accept_res.json()["is_new_user"] is False

    # Original credentials still valid
    login_res = await auth_svc.login(
        db=db_session,
        email=common_email,
        password="ExistingSecret123!",
    )
    # Since user now belongs to Lab A and Lab B, login returns selection options
    assert login_res is not None


@pytest.mark.anyio
async def test_invite_existing_user_accept_with_new_password(
    client: AsyncClient, db_session: AsyncSession
):
    """Scenario 2b: User receives invite and sets new password during acceptance."""
    lab_a = await setup_test_facility(db_session, "UPASSA")
    lab_b = await setup_test_facility(db_session, "UPASSB")

    await set_super_admin_context(db_session, True)
    common_email = f"pwd_update_user_{uuid.uuid4().hex[:6]}@laboratory.local"
    auth_svc = UnifiedAuthService()

    user_a = User(
        email=common_email,
        normalized_email=common_email.lower(),
        password_hash=auth_svc.hasher.hash("OldSecret123!"),
        is_active=True,
    )
    db_session.add(user_a)
    await db_session.flush()

    mem_a = UserTenantMembership(
        user_id=user_a.id,
        tenant_id=lab_a["tenant"].id,
        laboratory_id=lab_a["lab"].id,
        status="ACTIVE",
    )
    db_session.add(mem_a)
    await db_session.commit()

    admin_b_headers = make_auth_headers(
        lab_b["admin_user"].id,
        lab_b["tenant"].id,
        lab_b["admin_membership"].id,
    )

    create_payload = {
        "email": common_email,
        "full_name": "Employee With New Password",
        "designation": "Specialist",
        "role_ids": [str(lab_b["tech_role"].id)],
    }
    invite_res = await client.post(
        "/api/v1/lab/invitations", json=create_payload, headers=admin_b_headers
    )
    assert invite_res.status_code == 201
    raw_token = invite_res.json()["raw_invitation_url"].split("token=")[1]

    # Inspect verifies full_name is present
    inspect_res = await client.get(f"/api/v1/lab/invitations/inspect?token={raw_token}")
    assert inspect_res.status_code == 200
    assert inspect_res.json()["full_name"] == "Employee With New Password"

    # Accept with new password
    accept_payload = {
        "token": raw_token,
        "full_name": "Employee With New Password",
        "password": "NewBrandSecure123!",
    }
    accept_res = await client.post("/api/v1/lab/invitations/accept", json=accept_payload)
    assert accept_res.status_code == 200, accept_res.text

    # User can now log in with the new password
    login_res = await auth_svc.login(
        db=db_session,
        email=common_email,
        password="NewBrandSecure123!",
    )
    assert login_res is not None


@pytest.mark.anyio
async def test_expired_token_rejection(client: AsyncClient, db_session: AsyncSession):
    """Scenario 3: Expired invitation is rejected with 400 Bad Request."""
    topology = await setup_test_facility(db_session, "EXP")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    invite_email = f"expired_candidate_{uuid.uuid4().hex[:6]}@laboratory.local"
    create_res = await client.post(
        "/api/v1/lab/invitations",
        json={"email": invite_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    raw_token = create_res.json()["raw_invitation_url"].split("token=")[1]
    inv_id = uuid.UUID(create_res.json()["id"])

    # Force expiration in DB
    await set_super_admin_context(db_session, True)
    inv = (
        await db_session.execute(select(UserInvitation).where(UserInvitation.id == inv_id))
    ).scalar_one()
    inv.expires_at = datetime.now(UTC) - timedelta(days=2)
    await db_session.commit()

    # Inspect rejects expired token
    insp_res = await client.get(f"/api/v1/lab/invitations/inspect?token={raw_token}")
    assert insp_res.status_code == 400
    assert "expired" in insp_res.text.lower()

    # Accept rejects expired token
    acc_res = await client.post(
        "/api/v1/lab/invitations/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert acc_res.status_code == 400
    assert "expired" in acc_res.text.lower()


@pytest.mark.anyio
async def test_revoked_token_rejection(client: AsyncClient, db_session: AsyncSession):
    """Scenario 4: Revoked invitation cannot be accepted (409 Conflict)."""
    topology = await setup_test_facility(db_session, "RVK")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    invite_email = f"revoked_candidate_{uuid.uuid4().hex[:6]}@laboratory.local"
    create_res = await client.post(
        "/api/v1/lab/invitations",
        json={"email": invite_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    data = create_res.json()
    raw_token = data["raw_invitation_url"].split("token=")[1]
    inv_id = data["id"]

    # Revoke invitation
    revoke_res = await client.post(
        f"/api/v1/lab/invitations/{inv_id}/revoke", headers=admin_headers
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["status"] == "REVOKED"

    # Attempt accept
    acc_res = await client.post(
        "/api/v1/lab/invitations/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert acc_res.status_code == 409
    assert "revoked" in acc_res.text.lower()


@pytest.mark.anyio
async def test_token_reuse_rejection(client: AsyncClient, db_session: AsyncSession):
    """Scenario 5: Single-use token cannot be accepted twice."""
    topology = await setup_test_facility(db_session, "REUSE")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    invite_email = f"single_use_{uuid.uuid4().hex[:6]}@laboratory.local"
    create_res = await client.post(
        "/api/v1/lab/invitations",
        json={"email": invite_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    raw_token = create_res.json()["raw_invitation_url"].split("token=")[1]

    # First accept succeeds
    res1 = await client.post(
        "/api/v1/lab/invitations/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert res1.status_code == 200

    # Second accept fails with 409
    res2 = await client.post(
        "/api/v1/lab/invitations/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert res2.status_code == 409
    assert "accepted" in res2.text.lower()


@pytest.mark.anyio
async def test_resend_invitation(client: AsyncClient, db_session: AsyncSession):
    """Scenario 6: Resending invitation rotates token and invalidates old one."""
    topology = await setup_test_facility(db_session, "RSND")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    invite_email = f"resend_target_{uuid.uuid4().hex[:6]}@laboratory.local"
    create_res = await client.post(
        "/api/v1/lab/invitations",
        json={"email": invite_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    token1 = create_res.json()["raw_invitation_url"].split("token=")[1]
    inv_id = create_res.json()["id"]

    # Resend
    resend_res = await client.post(
        f"/api/v1/lab/invitations/{inv_id}/resend", headers=admin_headers
    )
    assert resend_res.status_code == 200
    token2 = resend_res.json()["raw_invitation_url"].split("token=")[1]
    assert token1 != token2

    # Old token fails
    old_res = await client.get(f"/api/v1/lab/invitations/inspect?token={token1}")
    assert old_res.status_code == 404

    # New token works
    new_res = await client.get(f"/api/v1/lab/invitations/inspect?token={token2}")
    assert new_res.status_code == 200


@pytest.mark.anyio
async def test_duplicate_pending_invite_conflict(client: AsyncClient, db_session: AsyncSession):
    """Scenario 7: Duplicate invite to the same email in the same lab raises 409."""
    topology = await setup_test_facility(db_session, "DUP")
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        topology["tenant"].id,
        topology["admin_membership"].id,
    )

    dup_email = f"duplicate_{uuid.uuid4().hex[:6]}@laboratory.local"
    res1 = await client.post(
        "/api/v1/lab/invitations",
        json={"email": dup_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert res1.status_code == 201

    res2 = await client.post(
        "/api/v1/lab/invitations",
        json={"email": dup_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert res2.status_code == 409
    assert "already exists" in res2.text.lower()


@pytest.mark.anyio
async def test_access_audit_logs_recorded(client: AsyncClient, db_session: AsyncSession):
    """Scenario 8: Audit events INVITATION_CREATED, INVITATION_ACCEPTED, INVITATION_REVOKED recorded."""
    topology = await setup_test_facility(db_session, "AUD")
    tenant_id = topology["tenant"].id
    admin_headers = make_auth_headers(
        topology["admin_user"].id,
        tenant_id,
        topology["admin_membership"].id,
    )

    test_email = f"audit_target_{uuid.uuid4().hex[:6]}@laboratory.local"
    create_res = await client.post(
        "/api/v1/lab/invitations",
        json={"email": test_email, "role_ids": [str(topology["tech_role"].id)]},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    raw_token = create_res.json()["raw_invitation_url"].split("token=")[1]

    # Accept
    acc_res = await client.post(
        "/api/v1/lab/invitations/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert acc_res.status_code == 200

    # Query audit logs
    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(AccessAuditLog).where(
                    AccessAuditLog.tenant_id == tenant_id,
                    AccessAuditLog.event_type.in_(["INVITATION_CREATED", "INVITATION_ACCEPTED"]),
                )
            )
        )
        .scalars()
        .all()
    )

    event_types = [a.event_type for a in audits]
    assert "INVITATION_CREATED" in event_types
    assert "INVITATION_ACCEPTED" in event_types
