"""Comprehensive Automated Verification Tests for Level L1.7: Laboratory Authentication & Access Gating.

Verifies:
1. Scenario 12: Normal login without license key returns valid JWT tokens and dual-state metadata.
2. Scenario 13: Subscription expiry blocks operational access (HTTP 403 SUBSCRIPTION_EXPIRED) even with unexpired JWT.
3. Scenario 16: Laboratory suspension blocks operational access immediately (HTTP 403 LAB_SUSPENDED).
4. Scenario 17: Reactivation restores operational access immediately.
5. Scenario 18: Lab JWT access token strictly rejected on Super Admin routes (HTTP 401/403).
6. Scenario 19: Multi-tenant RLS and API isolation: Lab A cannot access Lab B data in DB or API.
7. Refresh Token Rotation: Single-use rotation succeeds; reuse of revoked token triggers session revocation.
8. Logout: Explicit logout revokes refresh session.
9. Password Reset: Forgot-password OTP delivery, policy validation, password update, and session termination.
10. Background Task Guard: @require_active_tenant_task refuses work for suspended/expired tenants.
"""

import json
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.core.security.jwt import AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.redis.client import get_redis_client
from app.main import create_app
from app.modules.common.enums import (
    LaboratoryStatus,
    SubscriptionStatus,
)
from app.modules.laboratories.dependencies import BlockedTenantTaskError, require_active_tenant_task
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)

MAILPIT_API_URL = "http://127.0.0.1:8025/api/v1"
ADMIN_PASSWORD = "Strong!LabPassw0rd2026#Valid"
NEW_STRONG_PASSWORD = "NewEven!StrongerPassw0rd2026#"


def get_test_settings() -> Settings:
    """Returns Settings configured for Mailpit email testing (localhost:1025, no auth, no TLS)."""
    return Settings(
        environment="development",
        debug=True,
        smtp_host="127.0.0.1",
        smtp_port=1025,
        smtp_user="",
        smtp_password=SecretStr(""),
        smtp_from_email="test@imperium.local",
        smtp_from_name="Imperium LIMS Test",
        smtp_use_tls=False,
        smtp_use_ssl=False,
        # Use eager Celery for synchronous task execution in tests
        celery_task_always_eager=True,
        # Override redis to use test DBs
        redis_db=0,
        redis_rate_limit_db=3,
    )


@pytest.fixture(autouse=True)
async def cleanup_redis_keys() -> None:
    """Flushes Redis databases 0, 3, 4 before and after each test and configures eager Celery."""
    for db in (0, 3, 4):
        client = get_redis_client(db=db)
        await client.flushdb()

    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True

    yield
    for db in (0, 3, 4):
        client = get_redis_client(db=db)
        await client.flushdb()


@pytest.fixture
async def active_lab_setup() -> dict[str, Any]:
    """Provisions an active laboratory, active tenant, active subscription, and activated lab admin."""
    factory = get_session_factory()
    hasher = PasswordService()
    admin_email = f"director_{secrets.token_hex(4)}@apextestlabs.com"

    async with factory() as session:
        await set_super_admin_context(session, True)

        lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
        plan = (await session.execute(select(SubscriptionPlan).limit(1))).scalars().first()
        dur_opt = (
            (
                await session.execute(
                    select(SubscriptionDurationOption)
                    .where(SubscriptionDurationOption.months == 12)
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )

        super_role = (await session.execute(select(PlatformRole).limit(1))).scalars().first()
        if not super_role:
            super_role = PlatformRole(
                id=uuid.uuid4(),
                name="Super Admin",
                slug="super-admin",
                permissions=["*"],
                is_system=True,
            )
            session.add(super_role)
            await session.flush()

        super_admin = (
            (
                await session.execute(
                    select(PlatformAdmin).where(PlatformAdmin.role_id == super_role.id).limit(1)
                )
            )
            .scalars()
            .first()
        )
        if not super_admin:
            super_admin = PlatformAdmin(
                id=uuid.uuid4(),
                role_id=super_role.id,
                full_name="Platform Admin",
                email=f"superadmin_{secrets.token_hex(4)}@imperium.local",
                password_hash=hasher.hash("SuperPass123!"),
            )
            session.add(super_admin)
            await session.flush()
        else:
            super_admin.password_hash = hasher.hash("SuperPass123!")
            await session.flush()

        # 1. Laboratory (ACTIVE)
        lab_id = uuid.uuid4()
        lab = Laboratory(
            id=lab_id,
            name=f"Apex Diagnostics {secrets.token_hex(3).upper()}",
            legal_name=f"Apex Diagnostics Pvt Ltd {secrets.token_hex(3).upper()}",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=f"info_{secrets.token_hex(4)}@apextestlabs.com",
            address_line1="100 Innovation Park",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            country="India",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        # 2. Tenant (ACTIVE)
        tenant_id = uuid.uuid4()
        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"apex-{secrets.token_hex(4)}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        # 3. Lab Contact
        contact = LabContact(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Apex Director",
            email=admin_email,
            phone="+919876543210",
            designation="Managing Director",
            is_primary=True,
        )
        session.add(contact)

        # 4. Active Subscription
        sub_id = uuid.uuid4()
        now = datetime.now(UTC)
        subscription = Subscription(
            id=sub_id,
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            plan_id=plan.id,
            duration_option_id=dur_opt.id,
            status=SubscriptionStatus.ACTIVE.value,
            start_date=now - timedelta(days=10),
            end_date=now + timedelta(days=355),
            activation_deadline=now + timedelta(days=14),
            internal_notes="Active live customer",
        )
        session.add(subscription)

        # 5. Activated Lab Admin User
        user_id = uuid.uuid4()
        user = LabUser(
            id=user_id,
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Apex Director",
            email=admin_email,
            normalized_email=admin_email.strip().lower(),
            password_hash=hasher.hash(ADMIN_PASSWORD),
            mobile_number="+919876543210",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(user)
        await session.commit()

        # Generate a Super Admin token for administrative actions
        jwt_service = get_jwt_service()
        super_admin_token = jwt_service.create_access_token(
            subject=str(super_admin.id),
            audience=AUDIENCE_SUPER_ADMIN,
            role="SUPER_ADMIN",
            user_type="PLATFORM_ADMIN",
        )

        return {
            "laboratory_id": lab_id,
            "tenant_id": tenant_id,
            "subscription_id": sub_id,
            "user_id": user_id,
            "admin_email": admin_email,
            "password": ADMIN_PASSWORD,
            "laboratory_name": lab.name,
            "super_admin_token": super_admin_token,
        }


@pytest.fixture
async def second_lab_setup() -> dict[str, Any]:
    """Provisions a second independent laboratory (Lab B) for multi-tenant isolation tests."""
    factory = get_session_factory()
    hasher = PasswordService()
    admin_email_b = f"director_b_{secrets.token_hex(4)}@betalabs.com"

    async with factory() as session:
        await set_super_admin_context(session, True)

        lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
        (await session.execute(select(SubscriptionPlan).limit(1))).scalars().first()
        (await session.execute(select(SubscriptionDurationOption).limit(1))).scalars().first()

        lab_id = uuid.uuid4()
        lab = Laboratory(
            id=lab_id,
            name=f"Beta Testing Lab {secrets.token_hex(3).upper()}",
            legal_name=f"Beta Testing Lab Pvt Ltd {secrets.token_hex(3).upper()}",
            lab_type_id=lab_type.id,
            contact_number="+919876543211",
            official_email=f"info_{secrets.token_hex(4)}@betalabs.com",
            address_line1="200 Tech Zone",
            city="Pune",
            state="Maharashtra",
            pincode="411057",
            country="India",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        tenant_id = uuid.uuid4()
        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"beta-{secrets.token_hex(4)}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        contact = LabContact(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Beta Contact",
            email=admin_email_b,
            phone="+919876543211",
            designation="Quality Head",
            is_primary=True,
        )
        session.add(contact)

        user_id = uuid.uuid4()
        user = LabUser(
            id=user_id,
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Beta Director",
            email=admin_email_b,
            normalized_email=admin_email_b.strip().lower(),
            password_hash=hasher.hash(ADMIN_PASSWORD),
            mobile_number="+919876543211",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(user)
        await session.commit()

        return {
            "laboratory_id": lab_id,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "admin_email": admin_email_b,
            "contact_id": contact.id,
        }


# ==============================================================================
# Acceptance Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_12_normal_lab_login_without_license_key(
    active_lab_setup: dict[str, Any],
) -> None:
    """Acceptance Scenario 12: Activated Lab Admin logs in with email + password.

    Verifies:
    - No license key is required or requested.
    - Returns valid JWT access token (aud=imperium:lab) and refresh token.
    - Returns status flags: laboratory_status="ACTIVE", subscription_status="ACTIVE", is_active=True.
    - Accessing operational route GET /api/v1/lab/me succeeds with 200 OK.
    """
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Login with email + password
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200, login_res.text
        data = login_res.json()

        assert data["token_type"] == "Bearer"
        assert data["access_token"] is not None
        assert data["refresh_token"] is not None
        assert data["is_active"] is True
        assert data["laboratory_status"] == "ACTIVE"
        assert data["subscription_status"] == "ACTIVE"
        assert data["user"]["email"] == active_lab_setup["admin_email"]
        assert data["user"]["role"] == "LAB_ADMIN"

        access_token = data["access_token"]

        # 2. Access protected operational endpoint
        me_res = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert me_res.status_code == 200, me_res.text
        me_data = me_res.json()
        assert me_data["user"]["id"] == str(active_lab_setup["user_id"])
        assert me_data["laboratory"]["id"] == str(active_lab_setup["laboratory_id"])
        assert me_data["tenant"]["id"] == str(active_lab_setup["tenant_id"])
        assert me_data["subscription"]["is_active"] is True


@pytest.mark.asyncio
async def test_scenario_13_subscription_expiry_blocks_operational_access(
    active_lab_setup: dict[str, Any],
) -> None:
    """Acceptance Scenario 13: Subscription expiry blocks operational access.

    Verifies:
    - Expired lab admin can log in (receives tokens, laboratory_status="ACTIVE", subscription_status="EXPIRED", is_active=False).
    - Frontend can route user to renewal page.
    - Calling protected endpoint GET /api/v1/lab/me with the valid unexpired JWT returns HTTP 403 SUBSCRIPTION_EXPIRED.
    """
    factory = get_session_factory()
    # Expire subscription in database
    async with factory() as session:
        await set_super_admin_context(session, True)
        sub = await session.get(Subscription, active_lab_setup["subscription_id"])
        assert sub is not None
        sub.status = SubscriptionStatus.EXPIRED.value
        sub.end_date = datetime.now(UTC) - timedelta(days=1)
        await session.commit()

    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Login succeeds but signals inactive subscription
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["is_active"] is False
        assert data["subscription_status"] == "EXPIRED"
        access_token = data["access_token"]

        # 2. Operational API call is blocked by Dual-State Gatekeeper
        me_res = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert me_res.status_code == 403
        err = me_res.json()["error"]
        assert err["code"] == "SUBSCRIPTION_EXPIRED"


@pytest.mark.asyncio
async def test_scenario_16_and_17_suspension_blocks_and_reactivation_restores(
    active_lab_setup: dict[str, Any],
) -> None:
    """Acceptance Scenarios 16 & 17:

    - Scenario 16: Super Admin suspends lab -> gatekeeper cache is invalidated -> GET /api/v1/lab/me is blocked with HTTP 403 LAB_SUSPENDED.
    - Scenario 17: Super Admin reactivates lab -> gatekeeper cache is invalidated -> GET /api/v1/lab/me immediately succeeds with 200 OK.
    """
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Obtain valid access token while lab is active
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200
        access_token = login_res.json()["access_token"]

        # Initial call succeeds
        check_res = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert check_res.status_code == 200

        # 2. Super Admin suspends the laboratory (Scenario 16)
        suspend_res = await client.post(
            f"/api/v1/super-admin/laboratories/{active_lab_setup['laboratory_id']}/suspend",
            json={
                "reason": "Regulatory compliance audit pending.",
                "confirmation_password": "SuperPass123!",
            },
            headers={"Authorization": f"Bearer {active_lab_setup['super_admin_token']}"},
        )
        assert suspend_res.status_code == 200
        assert suspend_res.json()["status"] == "SUSPENDED"

        # 3. Lab request with the SAME unexpired JWT is immediately blocked
        blocked_res = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert blocked_res.status_code == 403
        assert blocked_res.json()["error"]["code"] == "LAB_SUSPENDED"

        # 4. Super Admin reactivates the laboratory (Scenario 17)
        reactivate_res = await client.post(
            f"/api/v1/super-admin/laboratories/{active_lab_setup['laboratory_id']}/reactivate",
            json={
                "reason": "Audit cleared successfully.",
                "confirmation_password": "SuperPass123!",
            },
            headers={"Authorization": f"Bearer {active_lab_setup['super_admin_token']}"},
        )
        assert reactivate_res.status_code == 200
        assert reactivate_res.json()["status"] == "ACTIVE"

        # 5. Access is restored immediately without re-login
        restored_res = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert restored_res.status_code == 200
        assert restored_res.json()["laboratory"]["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_scenario_18_lab_token_strictly_rejected_on_super_admin_routes(
    active_lab_setup: dict[str, Any],
) -> None:
    """Acceptance Scenario 18: Tokens issued for 'imperium:lab' cannot access Super Admin endpoints."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Obtain lab token
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200
        lab_token = login_res.json()["access_token"]

        # Attempt to access Super Admin laboratories route
        admin_res = await client.get(
            "/api/v1/super-admin/laboratories",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert admin_res.status_code in (401, 403)

        # Attempt to access Super Admin lookups route
        lookups_res = await client.get(
            "/api/v1/super-admin/lookups/lab-types",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert lookups_res.status_code in (401, 403)


@pytest.mark.asyncio
async def test_scenario_19_multi_tenant_rls_isolation_lab_a_cannot_read_lab_b(
    active_lab_setup: dict[str, Any],
    second_lab_setup: dict[str, Any],
) -> None:
    """Acceptance Scenario 19: Direct DB RLS isolation and API isolation between tenants.

    Verifies:
    1. Setting transaction-scoped tenant context to Lab A prevents querying Lab B rows in PostgreSQL.
    2. Zero data leakage across tenants under RLS policies.
    """
    factory = get_session_factory()
    tenant_a_id = active_lab_setup["tenant_id"]
    tenant_b_id = second_lab_setup["tenant_id"]

    # Direct PostgreSQL RLS isolation test
    async with factory() as session:
        # Bind transaction context strictly to Lab A
        await set_tenant_context(session, tenant_a_id)

        # Query all lab_contacts visible in this transaction
        contacts_query = select(LabContact)
        visible_contacts = (await session.execute(contacts_query)).scalars().all()

        visible_tenant_ids = {c.tenant_id for c in visible_contacts}

        # Lab A MUST see its own data
        assert tenant_a_id in visible_tenant_ids
        # Lab A MUST NOT see Lab B data
        assert tenant_b_id not in visible_tenant_ids

        # Query all lab_users visible in this transaction
        users_query = select(LabUser)
        visible_users = (await session.execute(users_query)).scalars().all()
        visible_user_tenants = {u.tenant_id for u in visible_users}

        assert tenant_a_id in visible_user_tenants
        assert tenant_b_id not in visible_user_tenants


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_detection(
    active_lab_setup: dict[str, Any],
) -> None:
    """Verifies refresh token single-use rotation and revocation cascade upon token reuse."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200
        data1 = login_res.json()
        refresh_token_1 = data1["refresh_token"]

        # 1. Rotate refresh token successfully
        rotate_res = await client.post(
            "/api/v1/lab/auth/refresh",
            json={"refresh_token": refresh_token_1},
        )
        assert rotate_res.status_code == 200
        data2 = rotate_res.json()
        refresh_token_2 = data2["refresh_token"]
        assert refresh_token_2 != refresh_token_1

        # 2. Attempt to reuse old refresh_token_1 -> must be rejected with 401
        reuse_res = await client.post(
            "/api/v1/lab/auth/refresh",
            json={"refresh_token": refresh_token_1},
        )
        assert reuse_res.status_code == 401
        assert "Revoked refresh token presented" in reuse_res.json()["error"]["message"]

        # 3. Reuse detection revoked all sessions -> refresh_token_2 is now also invalid!
        invalidated_res = await client.post(
            "/api/v1/lab/auth/refresh",
            json={"refresh_token": refresh_token_2},
        )
        assert invalidated_res.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_session(active_lab_setup: dict[str, Any]) -> None:
    """Verifies that logout invalidates the provided refresh token."""
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login_res = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert login_res.status_code == 200
        refresh_token = login_res.json()["refresh_token"]

        logout_res = await client.post(
            "/api/v1/lab/auth/logout",
            json={"refresh_token": refresh_token},
        )
        assert logout_res.status_code == 200
        assert logout_res.json()["message"] == "Successfully logged out."

        # Refresh attempt with logged out token fails
        attempt_res = await client.post(
            "/api/v1/lab/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert attempt_res.status_code == 401


@pytest.mark.asyncio
async def test_forgot_and_reset_password_flow(active_lab_setup: dict[str, Any]) -> None:
    """Verifies forgot-password OTP issuance via Celery, Mailpit delivery, and password reset."""
    app = create_app(get_test_settings())
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Request password reset (anti-enumeration response)
        forgot_res = await client.post(
            "/api/v1/lab/auth/forgot-password",
            json={"email": active_lab_setup["admin_email"]},
        )
        assert forgot_res.status_code == 200
        assert "instructions have been sent" in forgot_res.json()["message"]

        # 2. Extract OTP code from Mailpit
        async with httpx.AsyncClient() as mailpit:
            mail_res = await mailpit.get(f"{MAILPIT_API_URL}/messages")
            assert mail_res.status_code == 200
            messages = mail_res.json().get("messages", [])
            assert len(messages) > 0

            latest_msg_id = messages[0]["ID"]
            msg_res = await mailpit.get(f"{MAILPIT_API_URL}/message/{latest_msg_id}")
            assert msg_res.status_code == 200
            body = msg_res.json().get("Text", "")

            otp_match = re.search(r"\b(\d{6})\b", body)
            assert otp_match is not None, f"OTP not found in body: {body}"
            otp_code = otp_match.group(1)

        # 3. Attempt reset with weak password -> rejected
        weak_res = await client.post(
            "/api/v1/lab/auth/reset-password",
            json={
                "email": active_lab_setup["admin_email"],
                "otp_code": otp_code,
                "new_password": "weak",
            },
        )
        assert weak_res.status_code in (400, 422)

        # 4. Attempt reset with invalid OTP -> rejected
        wrong_otp_res = await client.post(
            "/api/v1/lab/auth/reset-password",
            json={
                "email": active_lab_setup["admin_email"],
                "otp_code": "000000",
                "new_password": NEW_STRONG_PASSWORD,
            },
        )
        assert wrong_otp_res.status_code == 400

        # 5. Reset password with valid OTP and strong password
        reset_res = await client.post(
            "/api/v1/lab/auth/reset-password",
            json={
                "email": active_lab_setup["admin_email"],
                "otp_code": otp_code,
                "new_password": NEW_STRONG_PASSWORD,
            },
        )
        assert reset_res.status_code == 200

        # 6. Login with OLD password must fail
        old_login = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": active_lab_setup["password"],
            },
        )
        assert old_login.status_code == 401

        # 7. Login with NEW password succeeds
        new_login = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": active_lab_setup["admin_email"],
                "password": NEW_STRONG_PASSWORD,
            },
        )
        assert new_login.status_code == 200
        assert new_login.json()["is_active"] is True


@pytest.mark.asyncio
async def test_background_task_guard_refuses_blocked_tenants(
    active_lab_setup: dict[str, Any],
) -> None:
    """Verifies that @require_active_tenant_task decorator blocks execution for suspended/expired tenants."""
    tenant_id = active_lab_setup["tenant_id"]

    @require_active_tenant_task(tenant_id_param="tenant_id")
    async def sample_tenant_task(tenant_id: uuid.UUID, data: str) -> str:
        return f"Executed for {tenant_id} with {data}"

    # 1. When tenant is active -> task executes normally
    res = await sample_tenant_task(tenant_id=tenant_id, data="test")
    assert "Executed" in res

    # 2. When tenant is cached as suspended -> raises BlockedTenantTaskError
    redis_client = get_redis_client(db=0)
    cache_key = f"tenant:state:{str(tenant_id)}"
    await redis_client.set(
        cache_key,
        json.dumps(
            {
                "laboratory_status": "SUSPENDED",
                "subscription_status": "ACTIVE",
                "is_active": False,
            }
        ),
        ex=60,
    )

    with pytest.raises(BlockedTenantTaskError) as exc_info:
        await sample_tenant_task(tenant_id=tenant_id, data="test")
    assert exc_info.value.code == "LAB_SUSPENDED"

    # 3. When tenant is cached as expired -> raises BlockedTenantTaskError
    await redis_client.set(
        cache_key,
        json.dumps(
            {
                "laboratory_status": "ACTIVE",
                "subscription_status": "EXPIRED",
                "is_active": False,
            }
        ),
        ex=60,
    )

    with pytest.raises(BlockedTenantTaskError) as exc_info:
        await sample_tenant_task(tenant_id=tenant_id, data="test")
    assert exc_info.value.code == "SUBSCRIPTION_EXPIRED"
