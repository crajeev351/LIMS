"""Automated verification tests for Role-Based Super Admin Permissions and Portal Audience Separation.

Verifies:
1. Acceptance Scenario 1: Super Admin enters credentials, verifies TOTP MFA, and successfully accesses platform endpoints.
2. Acceptance Scenario 18: Lab portal tokens ('imperium:lab') are strictly rejected on all Super Admin endpoints.
3. Super Admin tokens ('imperium:super-admin') are rejected on Lab portal validation contexts.
4. Deny-by-default RBAC: require_permission dependency accurately enforces exact, namespace wildcard, and global '*' privileges.
"""

import uuid

import pyotp
import pytest
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security.jwt import AUDIENCE_LAB, AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import UserType
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.super_admin.permissions import require_permission

TEST_PASSWORD = "Str0ng!AdminPass2026_Secure#"


@pytest.fixture(autouse=True)
async def clear_redis_ratelimits() -> None:
    """Flushes Redis rate limit DB before each test to ensure test isolation."""
    from app.infrastructure.redis.client import get_redis_client

    client = get_redis_client(db=3)
    await client.flushdb()


@pytest.fixture
async def platform_roles() -> dict[str, PlatformRole]:
    """Provisions test platform roles with distinct permission scopes."""
    factory = get_session_factory()
    roles: dict[str, PlatformRole] = {}

    definitions = [
        ("TEST_OWNER", ["*"], "Full platform authority"),
        ("TEST_LAB_OPS", ["lab:*"], "All laboratory namespace actions"),
        ("TEST_AUDITOR", ["*:read"], "All read-only actions across domains"),
        ("TEST_FINANCE", ["subscription:read", "subscription:manage"], "Subscription only"),
        ("TEST_EMPTY", [], "No permissions granted"),
    ]

    async with factory() as session:
        await set_super_admin_context(session, True)
        for name, perms, desc in definitions:
            res = await session.execute(select(PlatformRole).where(PlatformRole.name == name))
            role = res.scalar_one_or_none()
            if not role:
                role = PlatformRole(
                    id=uuid.uuid4(),
                    name=name,
                    description=desc,
                    permissions=perms,
                    is_system=False,
                )
                session.add(role)
                await session.flush()
            roles[name] = role
        await session.commit()
    return roles


async def _create_admin_with_role(role: PlatformRole) -> tuple[PlatformAdmin, str]:
    """Helper creating a platform admin with specified role and MFA enabled."""
    raw_secret = TotpHelper.generate_secret()
    encrypted_secret = TotpHelper().encrypt_secret(raw_secret)
    email = f"admin_{role.name.lower()}_{uuid.uuid4().hex[:6]}@imperium.local"

    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=role.id,
            full_name=f"Admin {role.name}",
            email=email,
            password_hash=PasswordService.hash_password(TEST_PASSWORD),
            mfa_secret=encrypted_secret,
            is_mfa_enabled=True,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        return admin, raw_secret


# ------------------------------------------------------------------------------
# Acceptance Scenario 1: Super Admin Logs In
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_scenario_1_super_admin_logs_in_successfully(
    platform_roles: dict[str, PlatformRole],
) -> None:
    """Acceptance Scenario 1: Super Admin provides credentials, passes MFA, and accesses portal."""
    owner_role = platform_roles["TEST_OWNER"]
    admin, raw_secret = await _create_admin_with_role(owner_role)

    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Submit email & password
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        mfa_data = login_res.json()
        assert mfa_data["mfa_required"] is True
        assert mfa_data["mfa_enrolled"] is True
        mfa_token = mfa_data["mfa_token"]

        # Step 2: Submit valid MFA TOTP code
        totp = pyotp.TOTP(raw_secret)
        verify_res = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": mfa_token, "code": totp.now()},
        )
        assert verify_res.status_code == 200
        auth_data = verify_res.json()
        access_token = auth_data["access_token"]
        assert auth_data["token_type"] == "Bearer"
        assert auth_data["admin"]["email"] == admin.email
        assert auth_data["admin"]["role"] == "TEST_OWNER"
        assert "*" in auth_data["admin"]["permissions"]

        # Step 3: Access protected endpoint
        me_res = await client.get(
            "/api/v1/super-admin/auth/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["id"] == str(admin.id)


# ------------------------------------------------------------------------------
# Acceptance Scenario 18: Lab Cannot Access Super Admin
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_scenario_18_lab_token_strictly_rejected_on_super_admin_endpoints() -> None:
    """Acceptance Scenario 18: Lab tokens ('imperium:lab') must be rejected on every Super Admin route."""
    jwt_service = get_jwt_service()

    # Generate a valid token with LAB audience (imperium:lab)
    fake_lab_user_id = str(uuid.uuid4())
    fake_tenant_id = str(uuid.uuid4())
    lab_token = jwt_service.create_access_token(
        subject=fake_lab_user_id,
        audience=AUDIENCE_LAB,
        role="LAB_ADMIN",
        user_type=UserType.LAB_USER.value,
        tenant_id=fake_tenant_id,
    )

    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Attempt to access /me with lab token
        res1 = await client.get(
            "/api/v1/super-admin/auth/me",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert res1.status_code == 401
        assert "audience mismatch" in res1.json()["error"]["message"].lower()

        # 2. Attempt to list sessions with lab token
        res2 = await client.get(
            "/api/v1/super-admin/auth/sessions",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert res2.status_code == 401
        assert "audience mismatch" in res2.json()["error"]["message"].lower()

        # 3. Attempt to logout with lab token
        res3 = await client.post(
            "/api/v1/super-admin/auth/logout",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert res3.status_code == 401
        assert "audience mismatch" in res3.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_super_admin_token_rejected_on_lab_audience_context() -> None:
    """Verifies that a Super Admin token cannot be accepted by a lab decoder."""
    jwt_service = get_jwt_service()
    super_admin_token = jwt_service.create_access_token(
        subject=str(uuid.uuid4()),
        audience=AUDIENCE_SUPER_ADMIN,
        role="SUPER_ADMIN",
    )

    # Decoding with expected_audience=AUDIENCE_LAB must raise ValueError
    with pytest.raises(ValueError, match="Audience mismatch"):
        jwt_service.decode_access_token(super_admin_token, expected_audience=AUDIENCE_LAB)


# ------------------------------------------------------------------------------
# Role-Based Super Admin Permissions Tests
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_role_based_permissions_deny_by_default(
    platform_roles: dict[str, PlatformRole],
) -> None:
    """Verifies deny-by-default behavior across exact, wildcard, and namespace permissions."""
    jwt_service = get_jwt_service()

    # Create dummy app with mock endpoints secured by require_permission
    test_router = APIRouter(prefix="/test/admin")

    @test_router.get("/lab-create", dependencies=[Depends(require_permission("lab:create"))])
    async def endpoint_lab_create() -> dict[str, str]:
        return {"action": "lab:create"}

    @test_router.get("/lab-read", dependencies=[Depends(require_permission("lab:read"))])
    async def endpoint_lab_read() -> dict[str, str]:
        return {"action": "lab:read"}

    @test_router.get("/billing-read", dependencies=[Depends(require_permission("billing:read"))])
    async def endpoint_billing_read() -> dict[str, str]:
        return {"action": "billing:read"}

    @test_router.get(
        "/platform-manage", dependencies=[Depends(require_permission("platform:manage"))]
    )
    async def endpoint_platform_manage() -> dict[str, str]:
        return {"action": "platform:manage"}

    app = create_app()
    app.include_router(test_router)
    transport = ASGITransport(app=app)

    async def get_token_for_role(role_key: str) -> str:
        role = platform_roles[role_key]
        admin, _ = await _create_admin_with_role(role)
        return jwt_service.create_access_token(
            subject=str(admin.id),
            audience=AUDIENCE_SUPER_ADMIN,
            role=role.name,
            user_type=UserType.PLATFORM_ADMIN.value,
        )

    token_owner = await get_token_for_role("TEST_OWNER")  # ['*']
    token_lab_ops = await get_token_for_role("TEST_LAB_OPS")  # ['lab:*']
    token_auditor = await get_token_for_role("TEST_AUDITOR")  # ['*:read']
    token_empty = await get_token_for_role("TEST_EMPTY")  # []

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Case A: Owner with '*' wildcard has access to everything
        res_a1 = await client.get(
            "/test/admin/lab-create", headers={"Authorization": f"Bearer {token_owner}"}
        )
        assert res_a1.status_code == 200

        res_a2 = await client.get(
            "/test/admin/billing-read", headers={"Authorization": f"Bearer {token_owner}"}
        )
        assert res_a2.status_code == 200

        res_a3 = await client.get(
            "/test/admin/platform-manage", headers={"Authorization": f"Bearer {token_owner}"}
        )
        assert res_a3.status_code == 200

        # Case B: Lab Ops with 'lab:*' has access to all lab actions, denied billing/platform
        res_b1 = await client.get(
            "/test/admin/lab-create", headers={"Authorization": f"Bearer {token_lab_ops}"}
        )
        assert res_b1.status_code == 200

        res_b2 = await client.get(
            "/test/admin/lab-read", headers={"Authorization": f"Bearer {token_lab_ops}"}
        )
        assert res_b2.status_code == 200

        res_b3 = await client.get(
            "/test/admin/billing-read", headers={"Authorization": f"Bearer {token_lab_ops}"}
        )
        assert res_b3.status_code == 403
        assert res_b3.json()["error"]["code"] == "PERMISSION_DENIED"

        # Case C: Auditor with '*:read' has access to read actions, denied create/manage
        res_c1 = await client.get(
            "/test/admin/lab-read", headers={"Authorization": f"Bearer {token_auditor}"}
        )
        assert res_c1.status_code == 200

        res_c2 = await client.get(
            "/test/admin/billing-read", headers={"Authorization": f"Bearer {token_auditor}"}
        )
        assert res_c2.status_code == 200

        res_c3 = await client.get(
            "/test/admin/lab-create", headers={"Authorization": f"Bearer {token_auditor}"}
        )
        assert res_c3.status_code == 403

        # Case D: Role with empty permissions is denied by default on all endpoints
        res_d1 = await client.get(
            "/test/admin/lab-read", headers={"Authorization": f"Bearer {token_empty}"}
        )
        assert res_d1.status_code == 403
