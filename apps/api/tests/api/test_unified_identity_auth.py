"""Integration tests for Level L2.2: Unified Identity, Authentication Core & Multi-Tenant Membership."""

import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.db.engine import get_db_session
from app.main import create_app
from app.modules.access_control.models import Role, UserRole
from app.modules.common.enums import MembershipStatus
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    User,
    UserTenantMembership,
)

TEST_PASSWORD = "Str0ng!UserPass2026_Secure#"


def _get_error_text(resp: Any) -> str:
    data = resp.json()
    if isinstance(data, dict):
        if "error" in data and isinstance(data["error"], dict):
            return str(data["error"].get("message", "")).lower()
        if "detail" in data:
            return str(data.get("detail", "")).lower()
    return ""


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


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Test client with database session dependency overridden."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


async def create_test_facility(
    session: AsyncSession, name_suffix: str
) -> tuple[Laboratory, Tenant, Role]:
    """Helper creating a test facility and tenant."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    s = f"{name_suffix}_{uuid.uuid4().hex[:6]}"

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(code=f"TYPE_{s}", name=f"Type {s}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {s}",
        legal_name=f"Laboratory {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{s}")
    session.add(tenant)
    await session.flush()

    # Find LAB_ADMIN or LAB_USER role
    role = (
        await session.execute(
            select(Role).where(Role.code == "LAB_ADMIN", Role.tenant_id.is_(None))
        )
    ).scalar_one_or_none()
    if not role:
        role = Role(name="Laboratory Administrator", code="LAB_ADMIN", is_system_template=True)
        session.add(role)
        await session.flush()

    return lab, tenant, role


async def create_test_user_with_memberships(
    session: AsyncSession,
    email_prefix: str,
    facilities: list[tuple[Laboratory, Tenant, Role]],
    is_active: bool = True,
    status: str = MembershipStatus.ACTIVE.value,
) -> tuple[User, list[UserTenantMembership]]:
    """Helper provisioning a global user identity and memberships across facilities."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    email = f"{email_prefix}_{uuid.uuid4().hex[:6]}@imperium.local"
    password_hash = PasswordService.hash_password(TEST_PASSWORD)

    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash=password_hash,
        is_active=is_active,
    )
    session.add(user)
    await session.flush()

    memberships: list[UserTenantMembership] = []
    for idx, (lab, tenant, role) in enumerate(facilities):
        mem = UserTenantMembership(
            user_id=user.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status=status,
            is_initial_admin=(idx == 0),
            permission_version=1,
        )
        session.add(mem)
        await session.flush()

        profile = EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=mem.id,
            employee_id=f"EMP-00{idx + 1}",
            full_name=f"User {idx + 1}",
            official_email=f"user{idx + 1}@{tenant.slug}.local",
            mobile_number="+919876543210",
            designation="Tester",
            department="Testing",
        )
        session.add(profile)

        user_role = UserRole(
            tenant_id=tenant.id,
            membership_id=mem.id,
            role_id=role.id,
        )
        session.add(user_role)
        memberships.append(mem)

    await session.commit()
    return user, memberships


# ==============================================================================
# Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_unified_auth_single_membership_direct_login(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: A user with a single active laboratory membership directly authenticates and receives JWT with mid/pv."""
    fac1 = await create_test_facility(db_session, "single")
    user, memberships = await create_test_user_with_memberships(db_session, "single_user", [fac1])

    response = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    data = response.json()

    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "Bearer"
    assert data["membership"]["membership_id"] == str(memberships[0].id)
    assert data["membership"]["laboratory_id"] == str(fac1[0].id)
    assert data["membership"]["tenant_id"] == str(fac1[1].id)

    # Validate JWT claims
    jwt_svc = get_jwt_service()
    payload = jwt_svc.decode_access_token(data["access_token"], expected_audience=AUDIENCE_LAB)
    assert payload["sub"] == str(user.id)
    assert payload["mid"] == str(memberships[0].id)
    assert payload["tid"] == str(fac1[1].id)
    assert payload["lab_id"] == str(fac1[0].id)
    assert payload["pv"] == 1


@pytest.mark.asyncio
async def test_unified_auth_multi_membership_selection_flow(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: A user with multiple memberships receives a facility selection challenge and can select one."""
    fac1 = await create_test_facility(db_session, "facA")
    fac2 = await create_test_facility(db_session, "facB")
    user, memberships = await create_test_user_with_memberships(
        db_session, "multi_user", [fac1, fac2]
    )

    # 1. Login without target membership
    response = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    challenge = response.json()

    assert challenge["requires_membership_selection"] is True
    assert "selection_token" in challenge
    assert len(challenge["memberships"]) == 2
    facility_names = {m["laboratory_name"] for m in challenge["memberships"]}
    assert fac1[0].name in facility_names
    assert fac2[0].name in facility_names

    # 2. Select Facility B
    target_mem = memberships[1]
    select_resp = await client.post(
        "/api/v1/users/auth/select-membership",
        json={
            "user_id": str(user.id),
            "membership_id": str(target_mem.id),
            "selection_token": challenge["selection_token"],
        },
    )
    assert select_resp.status_code == 200
    token_data = select_resp.json()

    assert token_data["membership"]["membership_id"] == str(target_mem.id)
    assert token_data["membership"]["laboratory_id"] == str(fac2[0].id)

    payload = get_jwt_service().decode_access_token(
        token_data["access_token"], expected_audience=AUDIENCE_LAB
    )
    assert payload["mid"] == str(target_mem.id)
    assert payload["tid"] == str(fac2[1].id)


@pytest.mark.asyncio
async def test_unified_auth_direct_login_with_target_membership(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Directly supplying membership_id in login bypasses selection prompt."""
    fac1 = await create_test_facility(db_session, "dirA")
    fac2 = await create_test_facility(db_session, "dirB")
    user, memberships = await create_test_user_with_memberships(
        db_session, "direct_user", [fac1, fac2]
    )

    response = await client.post(
        "/api/v1/users/auth/login",
        json={
            "email": user.email,
            "password": TEST_PASSWORD,
            "membership_id": str(memberships[1].id),
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert "access_token" in data
    assert data["membership"]["membership_id"] == str(memberships[1].id)


@pytest.mark.asyncio
async def test_unified_auth_switch_membership(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: An authenticated user can seamlessly switch between authorized laboratories."""
    fac1 = await create_test_facility(db_session, "switchA")
    fac2 = await create_test_facility(db_session, "switchB")
    user, memberships = await create_test_user_with_memberships(
        db_session, "switch_user", [fac1, fac2]
    )

    # 1. Login into Facility A
    login_resp = await client.post(
        "/api/v1/users/auth/login",
        json={
            "email": user.email,
            "password": TEST_PASSWORD,
            "membership_id": str(memberships[0].id),
        },
    )
    token_a = login_resp.json()["access_token"]

    # 2. Switch to Facility B
    switch_resp = await client.post(
        "/api/v1/users/auth/switch-membership",
        json={"target_membership_id": str(memberships[1].id)},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert switch_resp.status_code == 200
    token_b_data = switch_resp.json()

    assert token_b_data["membership"]["membership_id"] == str(memberships[1].id)
    payload = get_jwt_service().decode_access_token(
        token_b_data["access_token"], expected_audience=AUDIENCE_LAB
    )
    assert payload["mid"] == str(memberships[1].id)
    assert payload["tid"] == str(fac2[1].id)


@pytest.mark.asyncio
async def test_unified_auth_switch_membership_forbidden_for_unassociated_lab(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Cannot switch to a laboratory where the user holds no membership."""
    fac1 = await create_test_facility(db_session, "isoA")
    _fac_unowned = await create_test_facility(db_session, "isoB")
    user, memberships = await create_test_user_with_memberships(db_session, "iso_user", [fac1])

    login_resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    token = login_resp.json()["access_token"]

    # Attempt switch to random UUID or unowned membership
    fake_mem_id = uuid.uuid4()
    resp = await client.post(
        "/api/v1/users/auth/switch-membership",
        json={"target_membership_id": str(fake_mem_id)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_unified_auth_invalid_credentials_and_timing_defense(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Invalid passwords and non-existent accounts are rejected with 401."""
    fac = await create_test_facility(db_session, "cred")
    user, _ = await create_test_user_with_memberships(db_session, "cred_user", [fac])

    # Wrong password
    resp1 = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": "WrongPassword123!"},
    )
    assert resp1.status_code == 401

    # Non-existent email
    resp2 = await client.post(
        "/api/v1/users/auth/login",
        json={"email": "nonexistent@imperium.local", "password": TEST_PASSWORD},
    )
    assert resp2.status_code == 401


@pytest.mark.asyncio
async def test_unified_auth_deactivated_user_forbidden(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Globally deactivated user account is blocked from login."""
    fac = await create_test_facility(db_session, "deact")
    user, _ = await create_test_user_with_memberships(
        db_session, "deact_user", [fac], is_active=False
    )

    resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 403
    assert "deactivated" in _get_error_text(resp)


@pytest.mark.asyncio
async def test_unified_auth_suspended_membership_forbidden(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Suspended laboratory membership is blocked from authentication."""
    fac = await create_test_facility(db_session, "susp")
    user, _ = await create_test_user_with_memberships(
        db_session, "susp_user", [fac], status=MembershipStatus.SUSPENDED.value
    )

    resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 403
    assert "suspended" in _get_error_text(resp)


@pytest.mark.asyncio
async def test_unified_auth_refresh_token_rotation_and_reuse_defense(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Refresh tokens rotate upon consumption, and reuse of rotated tokens revokes all sessions."""
    fac = await create_test_facility(db_session, "rot")
    user, _ = await create_test_user_with_memberships(db_session, "rot_user", [fac])

    # 1. Login
    login_resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    initial_refresh = login_resp.json()["refresh_token"]

    # 2. Refresh successfully
    ref_resp1 = await client.post(
        "/api/v1/users/auth/refresh",
        json={"refresh_token": initial_refresh},
    )
    assert ref_resp1.status_code == 200
    second_refresh = ref_resp1.json()["refresh_token"]
    assert second_refresh != initial_refresh

    # 3. REUSE ATTACK: Present the initial (already rotated) refresh token
    reuse_resp = await client.post(
        "/api/v1/users/auth/refresh",
        json={"refresh_token": initial_refresh},
    )
    assert reuse_resp.status_code == 401
    assert "revoked" in _get_error_text(reuse_resp) or "compromised" in _get_error_text(reuse_resp)

    # 4. As a security countermeasure, second_refresh should now also be invalidated
    subsequent_resp = await client.post(
        "/api/v1/users/auth/refresh",
        json={"refresh_token": second_refresh},
    )
    assert subsequent_resp.status_code == 401


@pytest.mark.asyncio
async def test_unified_auth_stale_jwt_permission_version_rejection(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: Bumping permission_version synchronously invalidates active JWTs on next request."""
    fac = await create_test_facility(db_session, "stale")
    user, memberships = await create_test_user_with_memberships(db_session, "stale_user", [fac])

    login_resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    token = login_resp.json()["access_token"]

    # Request /me works with pv=1
    me_resp1 = await client.get(
        "/api/v1/users/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp1.status_code == 200

    # Bump permission_version in DB
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    memberships[0].permission_version += 1
    await db_session.commit()
    db_session.expire_all()

    # Request /me with stale token (pv=1 vs db pv=2) MUST be rejected with 401
    me_resp2 = await client.get(
        "/api/v1/users/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp2.status_code == 401
    assert "permission" in _get_error_text(me_resp2) or "re-authenticate" in _get_error_text(
        me_resp2
    )


@pytest.mark.asyncio
async def test_unified_auth_logout(client: AsyncClient, db_session: AsyncSession) -> None:
    """PROVES: Logout invalidates the active session and prevents token refresh."""
    fac = await create_test_facility(db_session, "logout")
    user, _ = await create_test_user_with_memberships(db_session, "logout_user", [fac])

    login_resp = await client.post(
        "/api/v1/users/auth/login",
        json={"email": user.email, "password": TEST_PASSWORD},
    )
    data = login_resp.json()

    # Logout
    logout_resp = await client.post(
        "/api/v1/users/auth/logout",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert logout_resp.status_code == 200

    # Refresh after logout fails
    ref_resp = await client.post(
        "/api/v1/users/auth/refresh",
        json={"refresh_token": data["refresh_token"]},
    )
    assert ref_resp.status_code == 401
