"""Acceptance and integration tests for Part L2.8: Sessions, Security Policy, Access Audit, and Activity Logs."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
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
    PermissionVersion,
    User,
    UserActivityLog,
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
# Helpers
# ------------------------------------------------------------------------------


async def setup_test_facility(session: AsyncSession, prefix: str):
    """Sets up an isolated test laboratory with permissions, roles, and admin."""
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

    req_perms = [
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.DELETE.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.CONFIGURE.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value, "all"),
    ]
    admin_perms = []
    for mod, act, sc in req_perms:
        code = f"{mod}:{act}:{sc}"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            p = Permission(module=mod, action=act, scope=sc, code=code, name=f"{act} {mod}")
            session.add(p)
            await session.flush()
        admin_perms.append(p)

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
    }


def make_auth_headers(
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
) -> dict[str, str]:
    """Issues valid JWT token with tenant_id and membership_id claims."""
    jwt_svc = get_jwt_service()
    tok = jwt_svc.create_access_token(
        subject=str(user_id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant_id,
        membership_id=membership_id,
        permission_version=1,
        session_id=session_id,
    )
    return {"Authorization": f"Bearer {tok}"}


# ------------------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_list_user_sessions(client: AsyncClient, db_session: AsyncSession):
    """Scenario 1: List active and historical sessions for an employee."""
    top = await setup_test_facility(db_session, "SESS1")
    tenant_id = top["tenant"].id
    admin_mem_id = top["admin_membership"].id
    admin_user_id = top["admin_user"].id

    now = datetime.now(UTC)
    current_sid = uuid.uuid4()
    admin_headers = make_auth_headers(admin_user_id, tenant_id, admin_mem_id, current_sid)

    # Insert 2 active sessions and 1 inactive session
    await set_super_admin_context(db_session, True)
    s1 = UserSession(
        id=current_sid,
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        ip_address="192.168.1.10",
        device_info="Chrome on Windows",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    s2 = UserSession(
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        ip_address="192.168.1.20",
        device_info="Safari on macOS",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    s3 = UserSession(
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        ip_address="10.0.0.1",
        device_info="Firefox on Linux",
        is_active=False,
        last_activity_at=now - timedelta(days=10),
        expires_at=now - timedelta(days=3),
    )
    db_session.add_all([s1, s2, s3])
    await db_session.commit()

    # 1. List all sessions
    res = await client.get(f"/api/v1/lab/users/{admin_mem_id}/sessions", headers=admin_headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total"] == 3
    # Verify current session flag
    current_session = next(s for s in data["sessions"] if s["id"] == str(current_sid))
    assert current_session["is_current"] is True

    # 2. Filter active sessions only
    res_active = await client.get(
        f"/api/v1/lab/users/{admin_mem_id}/sessions?is_active=true", headers=admin_headers
    )
    assert res_active.status_code == 200
    assert res_active.json()["total"] == 2


@pytest.mark.anyio
async def test_revoke_single_session(client: AsyncClient, db_session: AsyncSession):
    """Scenario 2: Revoking a specific session marks it inactive and audits the event."""
    top = await setup_test_facility(db_session, "RVK1")
    tenant_id = top["tenant"].id
    admin_mem_id = top["admin_membership"].id
    admin_user_id = top["admin_user"].id
    admin_headers = make_auth_headers(admin_user_id, tenant_id, admin_mem_id)

    now = datetime.now(UTC)
    sess_id = uuid.uuid4()
    await set_super_admin_context(db_session, True)
    sess = UserSession(
        id=sess_id,
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        ip_address="192.168.1.15",
        device_info="Edge on Windows",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    db_session.add(sess)
    await db_session.commit()

    # Revoke
    res = await client.delete(
        f"/api/v1/lab/users/{admin_mem_id}/sessions/{sess_id}", headers=admin_headers
    )
    assert res.status_code == 200, res.text

    # Verify inactive in DB
    await set_super_admin_context(db_session, True)
    updated_sess = (
        await db_session.execute(select(UserSession).where(UserSession.id == sess_id))
    ).scalar_one()
    assert updated_sess.is_active is False

    # Verify audit log
    audit = (
        await db_session.execute(
            select(AccessAuditLog).where(
                AccessAuditLog.tenant_id == tenant_id,
                AccessAuditLog.event_type == "SESSION_REVOKED",
            )
        )
    ).scalar_one_or_none()
    assert audit is not None


@pytest.mark.anyio
async def test_revoke_all_sessions(client: AsyncClient, db_session: AsyncSession):
    """Scenario 3: Revoking all sessions invalidates all active tokens, bumps version, evicts cache."""
    top = await setup_test_facility(db_session, "RVKALL")
    tenant_id = top["tenant"].id
    admin_mem_id = top["admin_membership"].id
    admin_user_id = top["admin_user"].id
    admin_headers = make_auth_headers(admin_user_id, tenant_id, admin_mem_id)

    now = datetime.now(UTC)
    await set_super_admin_context(db_session, True)
    s1 = UserSession(
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    s2 = UserSession(
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        refresh_token_hash=f"hash_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
    )
    db_session.add_all([s1, s2])
    await db_session.commit()

    # Revoke all
    res = await client.post(
        f"/api/v1/lab/users/{admin_mem_id}/revoke-sessions",
        json={"keep_current": False},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["revoked_count"] >= 2

    # Verify all inactive in DB
    await set_super_admin_context(db_session, True)
    active_count = (
        await db_session.execute(
            select(func.count(UserSession.id)).where(
                UserSession.membership_id == admin_mem_id,
                UserSession.is_active.is_(True),
            )
        )
    ).scalar_one()
    assert active_count == 0


@pytest.mark.anyio
async def test_get_and_update_security_policy(client: AsyncClient, db_session: AsyncSession):
    """Scenario 4 & 5: Fetch default policy and update with custom TTL and MFA rules."""
    top = await setup_test_facility(db_session, "POL")
    tenant_id = top["tenant"].id
    admin_headers = make_auth_headers(top["admin_user"].id, tenant_id, top["admin_membership"].id)

    # 1. Fetch default policy
    get_res = await client.get("/api/v1/lab/security-policy", headers=admin_headers)
    assert get_res.status_code == 200, get_res.text
    default_pol = get_res.json()
    assert default_pol["invitation_ttl_hours"] == 72
    assert default_pol["mfa_enforced"] is False

    # 2. Update policy
    update_payload = {
        "mfa_enforced": True,
        "mfa_enforced_roles": ["LAB_ADMIN", "QUALITY_MANAGER"],
        "approval_required_for_new_users": True,
        "invitation_ttl_hours": 48,
        "max_active_sessions_per_user": 3,
        "session_idle_timeout_minutes": 30,
    }
    put_res = await client.put(
        "/api/v1/lab/security-policy", json=update_payload, headers=admin_headers
    )
    assert put_res.status_code == 200, put_res.text
    updated_pol = put_res.json()
    assert updated_pol["mfa_enforced"] is True
    assert "LAB_ADMIN" in updated_pol["mfa_enforced_roles"]
    assert updated_pol["invitation_ttl_hours"] == 48
    assert updated_pol["max_active_sessions_per_user"] == 3
    assert updated_pol["session_idle_timeout_minutes"] == 30

    # 3. Verify audit log
    await set_super_admin_context(db_session, True)
    audit = (
        await db_session.execute(
            select(AccessAuditLog).where(
                AccessAuditLog.tenant_id == tenant_id,
                AccessAuditLog.event_type == "SECURITY_POLICY_UPDATED",
            )
        )
    ).scalar_one_or_none()
    assert audit is not None


@pytest.mark.anyio
async def test_access_audit_logs_and_activity_logs(client: AsyncClient, db_session: AsyncSession):
    """Scenario 6 & 7: Query access audit logs and user activity trails scoped by tenant."""
    top = await setup_test_facility(db_session, "AUDTR")
    tenant_id = top["tenant"].id
    admin_mem_id = top["admin_membership"].id
    admin_user_id = top["admin_user"].id
    admin_headers = make_auth_headers(admin_user_id, tenant_id, admin_mem_id)

    # Insert an operational activity log
    await set_super_admin_context(db_session, True)
    act = UserActivityLog(
        tenant_id=tenant_id,
        membership_id=admin_mem_id,
        user_id=admin_user_id,
        actor_name="Facility Administrator",
        actor_employee_id="EMP-ADM-01",
        module="User Management",
        action="TEST_ACTION_EXECUTE",
        entity_type="LabSecurityPolicy",
        entity_id=str(tenant_id),
        details={"status": "VERIFIED"},
    )
    db_session.add(act)
    await db_session.commit()

    # 1. Query audit logs
    audit_res = await client.get("/api/v1/lab/audit-logs", headers=admin_headers)
    assert audit_res.status_code == 200, audit_res.text
    audit_data = audit_res.json()
    assert "logs" in audit_data

    # 2. Query activity logs
    act_res = await client.get(
        "/api/v1/lab/activity-logs?action=TEST_ACTION_EXECUTE", headers=admin_headers
    )
    assert act_res.status_code == 200, act_res.text
    act_data = act_res.json()
    assert act_data["total"] >= 1
    assert any(a["action"] == "TEST_ACTION_EXECUTE" for a in act_data["logs"])
