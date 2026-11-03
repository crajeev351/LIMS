"""Integration and API tests for Super Admin authentication, MFA challenge/enrollment, and session lifecycles."""

import uuid

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.main import create_app
from app.modules.platform.models import PlatformAdmin, PlatformRole

TEST_PASSWORD = "Str0ng!AdminPass2026_Secure#"


@pytest.fixture(autouse=True)
async def clear_redis_ratelimits() -> None:
    """Flushes Redis rate limit DB before each test to ensure test isolation."""
    client = get_redis_client(db=3)
    await client.flushdb()


@pytest.fixture
async def test_super_admin_role() -> PlatformRole:
    """Ensures SUPER_ADMIN role exists in database."""
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        res = await session.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN"))
        role = res.scalar_one_or_none()
        if not role:
            role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                description="Unrestricted SaaS platform super administrator.",
                permissions=["*"],
                is_system=True,
            )
            session.add(role)
            await session.commit()
        return role


@pytest.fixture
async def unenrolled_admin(test_super_admin_role: PlatformRole) -> PlatformAdmin:
    """Creates a new platform admin who has NOT yet enrolled in MFA (is_mfa_enabled=False)."""
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        email = f"unenrolled_{uuid.uuid4().hex[:8]}@imperium.local"
        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=test_super_admin_role.id,
            full_name="Unenrolled Admin",
            email=email,
            password_hash=PasswordService.hash_password(TEST_PASSWORD),
            mfa_secret=None,
            is_mfa_enabled=False,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        return admin


@pytest.fixture
async def enrolled_admin(test_super_admin_role: PlatformRole) -> tuple[PlatformAdmin, str]:
    """Creates a platform admin with MFA already active (returns admin and raw Base32 secret)."""
    raw_secret = TotpHelper.generate_secret()
    encrypted_secret = TotpHelper().encrypt_secret(raw_secret)
    email = f"enrolled_{uuid.uuid4().hex[:8]}@imperium.local"

    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=test_super_admin_role.id,
            full_name="Enrolled Admin",
            email=email,
            password_hash=PasswordService.hash_password(TEST_PASSWORD),
            mfa_secret=encrypted_secret,
            is_mfa_enabled=True,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        return admin, raw_secret


@pytest.mark.asyncio
async def test_login_wrong_password_returns_generic_error(
    enrolled_admin: tuple[PlatformAdmin, str],
) -> None:
    """Verifies that wrong password returns generic 401 without leaking user existence."""
    admin, _ = enrolled_admin
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": "WrongPassword123!#"},
        )
        assert response.status_code == 401
        data = response.json()
        assert data["error"]["code"] == "UNAUTHORIZED"
        assert "Invalid email or password" in data["error"]["message"]


@pytest.mark.asyncio
async def test_login_unknown_email_returns_identical_generic_error() -> None:
    """Verifies that nonexistent email returns identical generic 401 error."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": "nonexistent.user.2026@imperium.local", "password": "AnyPassword123!#"},
        )
        assert response.status_code == 401
        data = response.json()
        assert data["error"]["code"] == "UNAUTHORIZED"
        assert "Invalid email or password" in data["error"]["message"]


@pytest.mark.asyncio
async def test_login_temporary_lockout_after_five_failed_attempts(
    enrolled_admin: tuple[PlatformAdmin, str],
) -> None:
    """Verifies that 5 consecutive failed attempts lock the account for 15 minutes."""
    admin, _ = enrolled_admin
    app = create_app()
    transport = ASGITransport(app=app)

    # Clear rate limit and lockout in Redis first
    redis = get_redis_client(db=3)
    await redis.delete(f"super_admin:failed_count:{admin.email}")
    await redis.delete(f"super_admin:lockout:{admin.email}")
    await redis.delete(f"ratelimit:super_admin:login:email:{admin.email}")

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Submit 5 failed attempts
        for _ in range(5):
            res = await client.post(
                "/api/v1/super-admin/auth/login",
                json={"email": admin.email, "password": "WrongPassword123!#"},
            )
            assert res.status_code == 401

        # 6th attempt must be rejected with 423 Locked
        res6 = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": TEST_PASSWORD},
        )
        assert res6.status_code == 423
        data = res6.json()
        assert data["error"]["code"] == "ACCOUNT_LOCKED"
        assert "temporarily locked" in data["error"]["message"].lower()

    # Clean up Redis
    await redis.delete(f"super_admin:lockout:{admin.email}")


@pytest.mark.asyncio
async def test_first_login_forces_mfa_enrollment(unenrolled_admin: PlatformAdmin) -> None:
    """Verifies that a newly created admin must enroll in MFA before accessing any APIs."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": unenrolled_admin.email, "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["mfa_required"] is True
        assert data["mfa_enrolled"] is False
        assert "mfa_token" in data
        assert "enrollment" in data["message"].lower()
        mfa_token = data["mfa_token"]

        # Attempting to access protected /me with this enrollment challenge token must fail with 401
        me_res = await client.get(
            "/api/v1/super-admin/auth/me",
            headers={"Authorization": f"Bearer {mfa_token}"},
        )
        assert me_res.status_code == 401


@pytest.mark.asyncio
async def test_full_mfa_enrollment_and_verification_flow(unenrolled_admin: PlatformAdmin) -> None:
    """Tests the full enrollment lifecycle: login -> enroll -> invalid code -> valid code -> tokens."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Login
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": unenrolled_admin.email, "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        mfa_token = login_res.json()["mfa_token"]

        # Step 2: Request MFA Enrollment credentials
        enroll_res = await client.post(
            "/api/v1/super-admin/auth/mfa/enroll",
            headers={"Authorization": f"Bearer {mfa_token}"},
        )
        assert enroll_res.status_code == 200
        enroll_data = enroll_res.json()
        secret = enroll_data["secret"]
        assert "otpauth://" in enroll_data["provisioning_uri"]
        assert len(enroll_data["recovery_codes"]) == 10

        # Step 3: Verify with invalid 6-digit code
        bad_verify = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": mfa_token, "code": "000000"},
        )
        assert bad_verify.status_code == 400
        assert bad_verify.json()["error"]["code"] == "INVALID_MFA_CODE"

        # Step 4: Verify with valid TOTP code
        totp = pyotp.TOTP(secret)
        valid_code = totp.now()

        good_verify = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": mfa_token, "code": valid_code},
        )
        assert good_verify.status_code == 200
        auth_data = good_verify.json()
        assert "access_token" in auth_data
        assert "refresh_token" in auth_data
        assert auth_data["admin"]["email"] == unenrolled_admin.email
        assert auth_data["admin"]["role"] == "SUPER_ADMIN"

        # Step 5: Verify the newly issued access token grants access to /me
        me_res = await client.get(
            "/api/v1/super-admin/auth/me",
            headers={"Authorization": f"Bearer {auth_data['access_token']}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["email"] == unenrolled_admin.email

        # Step 6: Verify database state was updated
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            db_admin = await session.get(PlatformAdmin, unenrolled_admin.id)
            assert db_admin is not None
            assert db_admin.is_mfa_enabled is True
            assert db_admin.mfa_secret is not None
            # Secret must be encrypted with AES-256-GCM (not plaintext Base32)
            assert db_admin.mfa_secret != secret


@pytest.mark.asyncio
async def test_subsequent_login_with_active_mfa(enrolled_admin: tuple[PlatformAdmin, str]) -> None:
    """Verifies standard login flow when MFA is already configured."""
    admin, raw_secret = enrolled_admin
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Submit credentials
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["mfa_required"] is True
        assert data["mfa_enrolled"] is True
        mfa_token = data["mfa_token"]

        # Step 2: Submit valid TOTP
        totp = pyotp.TOTP(raw_secret)
        code = totp.now()

        verify_res = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": mfa_token, "code": code},
        )
        assert verify_res.status_code == 200
        auth_data = verify_res.json()
        assert "access_token" in auth_data
        assert "refresh_token" in auth_data


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_family_invalidation(
    enrolled_admin: tuple[PlatformAdmin, str],
) -> None:
    """Verifies refresh token rotation and immediate invalidation on token reuse."""
    admin, raw_secret = enrolled_admin
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Login and get initial refresh token
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": TEST_PASSWORD},
        )
        mfa_token = login_res.json()["mfa_token"]
        totp = pyotp.TOTP(raw_secret)
        verify_res = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": mfa_token, "code": totp.now()},
        )
        tokens = verify_res.json()
        first_refresh = tokens["refresh_token"]

        # 2. Refresh token rotation: first refresh should succeed
        refresh_res_1 = await client.post(
            "/api/v1/super-admin/auth/refresh",
            json={"refresh_token": first_refresh},
        )
        assert refresh_res_1.status_code == 200
        new_tokens = refresh_res_1.json()
        second_refresh = new_tokens["refresh_token"]
        assert second_refresh != first_refresh

        # 3. REUSE DETECTED: presenting the first_refresh token again must fail and revoke all sessions
        reuse_res = await client.post(
            "/api/v1/super-admin/auth/refresh",
            json={"refresh_token": first_refresh},
        )
        assert reuse_res.status_code == 401
        assert "reuse detected" in reuse_res.json()["error"]["message"].lower()

        # 4. The entire session family is now revoked: second_refresh should also be rejected
        refresh_res_2 = await client.post(
            "/api/v1/super-admin/auth/refresh",
            json={"refresh_token": second_refresh},
        )
        assert refresh_res_2.status_code == 401


@pytest.mark.asyncio
async def test_logout_and_session_listing(enrolled_admin: tuple[PlatformAdmin, str]) -> None:
    """Verifies listing active sessions, specific session revocation, and logout."""
    admin, raw_secret = enrolled_admin
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Login
        login_res = await client.post(
            "/api/v1/super-admin/auth/login",
            json={"email": admin.email, "password": TEST_PASSWORD},
        )
        verify_res = await client.post(
            "/api/v1/super-admin/auth/mfa/verify",
            json={"mfa_token": login_res.json()["mfa_token"], "code": pyotp.TOTP(raw_secret).now()},
        )
        tokens = verify_res.json()
        auth_header = {"Authorization": f"Bearer {tokens['access_token']}"}

        # List sessions
        sessions_res = await client.get("/api/v1/super-admin/auth/sessions", headers=auth_header)
        assert sessions_res.status_code == 200
        sessions_data = sessions_res.json()
        assert sessions_data["total"] >= 1
        current_session = [s for s in sessions_data["sessions"] if s["is_current"]][0]
        assert current_session["is_current"] is True

        # Logout
        logout_res = await client.post("/api/v1/super-admin/auth/logout", headers=auth_header)
        assert logout_res.status_code == 200

        # After logout, authenticated request with revoked session token fails
        after_logout = await client.get("/api/v1/super-admin/auth/me", headers=auth_header)
        assert after_logout.status_code == 401
        assert "revoked" in after_logout.json()["error"]["message"].lower()
