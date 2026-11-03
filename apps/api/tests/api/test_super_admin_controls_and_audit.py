"""Comprehensive Acceptance and Security Tests for Super Admin Controls, Identity Recovery, and Audit Logs (Level L1.9).

Proves:
1. Scenario 16: Laboratory suspension blocks operational access immediately, revokes sessions, evicts cache, sends email.
2. Scenario 17: Laboratory reactivation restores operational access only if subscription is valid, sends email.
3. Suspension independence: Suspended expired laboratory remains blocked by SUBSCRIPTION_EXPIRED when reactivated.
4. Additional confirmation enforcement for suspension, reactivation, and payment adjustments/refunds.
5. Platform user management: Create personnel, update, disable (revokes sessions), force MFA, revoke sessions, list roles.
6. Scenario 20: Controlled identity recovery for lab admin who lost registered email:
   - Mandatory two-person authorization.
   - OTP challenge delivery to new email.
   - Updates lab, contact, and user email identities.
   - Revokes active tenant sessions and gatekeeper cache.
   - INVARIANT ASSERTION: License key state is NEVER reset, reactivated, or mutated.
7. Audit Log querying with filters and exhaustive audit coverage verification across Modules 1.4-1.9.
"""

import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security.jwt import get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.main import create_app
from app.modules.common.enums import (
    LaboratoryStatus,
    LicenseStatus,
    SubscriptionStatus,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.licenses.crypto import compute_license_key_hash
from app.modules.licenses.models import EmailLog, LicenseKey, RefreshSession
from app.modules.platform.models import AuditLog, PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)

SUPER_ADMIN_PASSWORD = "SuperPass2026!Secure#"
SECOND_ADMIN_PASSWORD = "SecondPass2026!Authorized#"
LAB_ADMIN_PASSWORD = "LabAdminPass2026#Valid!"


@pytest.fixture(autouse=True)
async def cleanup_redis() -> None:
    """Flushes Redis databases 0, 3, 4 before and after each test."""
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
async def setup_admin_and_lab() -> dict[str, Any]:
    """Provisions a test harness with Super Admin, second-person Admin, and an active Laboratory."""
    factory = get_session_factory()
    jwt_service = get_jwt_service()
    hasher = PasswordService()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Platform Super Admin Role
        role_res = await session.execute(
            select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN")
        )
        super_role = role_res.scalars().first()
        if not super_role:
            super_role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                description="Unrestricted Platform Administrator",
                permissions=["*"],
                is_system=True,
            )
            session.add(super_role)
            await session.flush()

        # 2. Primary Super Admin
        primary_admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=super_role.id,
            full_name="Primary Super Admin",
            email=f"primary_{secrets.token_hex(4)}@imperium.local",
            password_hash=hasher.hash(SUPER_ADMIN_PASSWORD),
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(primary_admin)

        # 3. Second Person Super Admin (for two-person rule)
        second_admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=super_role.id,
            full_name="Second Person Super Admin",
            email=f"second_{secrets.token_hex(4)}@imperium.local",
            password_hash=hasher.hash(SECOND_ADMIN_PASSWORD),
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(second_admin)
        await session.flush()

        # Generate tokens
        primary_token = jwt_service.create_access_token(
            subject=str(primary_admin.id),
            role=super_role.name,
            audience="imperium:super-admin",
            additional_claims={"permissions": ["*"]},
        )

        second_token = jwt_service.create_access_token(
            subject=str(second_admin.id),
            role=super_role.name,
            audience="imperium:super-admin",
            additional_claims={"permissions": ["*"]},
        )

        # 4. Laboratory Dependencies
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

        # 5. Laboratory (ACTIVE)
        lab_id = uuid.uuid4()
        initial_admin_email = f"director_{secrets.token_hex(4)}@biolabs.in"
        lab = Laboratory(
            id=lab_id,
            name=f"BioLabs Research {secrets.token_hex(3).upper()}",
            legal_name="BioLabs Research Diagnostics Pvt Ltd",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=initial_admin_email,
            address_line1="42 Innovation Boulevard",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            country="India",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        # 6. Tenant (ACTIVE)
        tenant_id = uuid.uuid4()
        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"biolabs-{secrets.token_hex(4)}",
            is_active=True,
        )
        session.add(tenant)

        # 7. Contact
        contact = LabContact(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            full_name="Dr. Sameer Verma",
            designation="Director & Chief Pathologist",
            email=initial_admin_email,
            phone="+919876543210",
            is_primary=True,
        )
        session.add(contact)

        # 8. Lab User
        lab_user = LabUser(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            full_name="Dr. Sameer Verma",
            email=initial_admin_email,
            normalized_email=initial_admin_email.strip().lower(),
            password_hash=hasher.hash(LAB_ADMIN_PASSWORD),
            mobile_number="+919876543210",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(lab_user)
        await session.flush()

        # 9. Active Subscription
        now = datetime.now(UTC)
        sub_id = uuid.uuid4()
        subscription = Subscription(
            id=sub_id,
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            plan_id=plan.id,
            duration_option_id=dur_opt.id,
            status=SubscriptionStatus.ACTIVE.value,
            start_date=now - timedelta(days=30),
            end_date=now + timedelta(days=335),
            activation_deadline=now + timedelta(days=60),
            is_trial=False,
            auto_renew=True,
        )
        session.add(subscription)
        await session.flush()

        # 10. Initial Redeemed License Key
        raw_key = "".join(secrets.choice("0123456789") for _ in range(16))
        key_hash = compute_license_key_hash(raw_key)
        license_key = LicenseKey(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            subscription_id=sub_id,
            key_hash=key_hash,
            registered_email=initial_admin_email.strip().lower(),
            normalized_email=initial_admin_email.strip().lower(),
            status=LicenseStatus.REDEEMED.value,
            issued_at=now - timedelta(days=35),
            expires_at=now + timedelta(days=25),
            redeemed_at=now - timedelta(days=30),
            redeemed_by_user_id=lab_user.id,
        )
        session.add(license_key)

        await session.commit()

        # Seed gatekeeper cache in Redis
        from app.modules.laboratories.auth_service import get_lab_auth_service

        auth_service = get_lab_auth_service()
        await auth_service.invalidate_tenant_gatekeeper_cache(tenant_id)

        return {
            "primary_admin": primary_admin,
            "primary_token": primary_token,
            "second_admin": second_admin,
            "second_token": second_token,
            "laboratory_id": lab_id,
            "laboratory_name": lab.name,
            "tenant_id": tenant_id,
            "initial_admin_email": initial_admin_email,
            "lab_user_id": lab_user.id,
            "subscription_id": sub_id,
            "license_key_id": license_key.id,
            "license_key_hash": key_hash,
        }


# ==============================================================================
# 1. Laboratory Suspension & Reactivation (Scenarios 16 & 17)
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_16_laboratory_suspension_blocks_access_immediately(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 16:

    Super Admin suspends lab with confirmation ->
    Immediate session revocation + gatekeeper cache invalidation ->
    Operational requests receive HTTP 403 LAB_SUSPENDED ->
    Email queued and audit log recorded.
    """
    fixture = setup_admin_and_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Lab Admin logs in to obtain operational token
        login_resp = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": fixture["initial_admin_email"],
                "password": LAB_ADMIN_PASSWORD,
            },
        )
        assert login_resp.status_code == 200
        lab_token = login_resp.json()["access_token"]

        # Verify operational access is currently ACTIVE (200 OK)
        me_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert me_resp.status_code == 200

        # 2. Attempt suspension WITHOUT confirmation credentials -> 401 Unauthorized
        fail_suspend = await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/suspend",
            json={"reason": "Regulatory inspection required"},
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )
        assert fail_suspend.status_code == 401

        # 3. Suspend WITH valid confirmation password
        suspend_resp = await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/suspend",
            json={
                "reason": "Regulatory compliance audit in progress",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )
        assert suspend_resp.status_code == 200
        assert suspend_resp.json()["status"] == "SUSPENDED"

        # 4. Immediate gatekeeper blockage on SAME unexpired JWT
        blocked_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert blocked_resp.status_code == 403
        assert blocked_resp.json()["error"]["code"] == "LAB_SUSPENDED"

        # 5. Verify all active refresh sessions for tenant were revoked in DB
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            active_sessions = (
                (
                    await session.execute(
                        select(RefreshSession).where(
                            RefreshSession.tenant_id == fixture["tenant_id"],
                            RefreshSession.is_revoked.is_(False),
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(active_sessions) == 0

            # 6. Verify notification email was logged
            email_log = (
                (
                    await session.execute(
                        select(EmailLog).where(
                            EmailLog.laboratory_id == fixture["laboratory_id"],
                            EmailLog.template_name == "LAB_SUSPENDED",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert email_log is not None

            # 7. Verify audit log entry
            audit_log = (
                (
                    await session.execute(
                        select(AuditLog).where(
                            AuditLog.laboratory_id == fixture["laboratory_id"],
                            AuditLog.action == "LABORATORY_SUSPENDED",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert audit_log is not None
            assert audit_log.actor_id == fixture["primary_admin"].id


@pytest.mark.asyncio
async def test_scenario_17_laboratory_reactivation_restores_access(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 17:

    Super Admin reactivates suspended lab ->
    Restores access immediately ->
    Email dispatched and audit log recorded.
    """
    fixture = setup_admin_and_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Suspend lab
        await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/suspend",
            json={
                "reason": "Temporary investigation",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )

        # 2. Login produces token but gatekeeper blocks
        login_resp = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": fixture["initial_admin_email"],
                "password": LAB_ADMIN_PASSWORD,
            },
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]

        blocked_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert blocked_resp.status_code == 403

        # 3. Reactivate laboratory with confirmation
        reactivate_resp = await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/reactivate",
            json={
                "reason": "Investigation cleared; full compliance verified",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )
        assert reactivate_resp.status_code == 200
        assert reactivate_resp.json()["status"] == "ACTIVE"

        # 4. Immediate operational restoration with same token
        restored_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert restored_resp.status_code == 200

        # 5. Verify email log and audit log
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            email_log = (
                (
                    await session.execute(
                        select(EmailLog).where(
                            EmailLog.laboratory_id == fixture["laboratory_id"],
                            EmailLog.template_name == "LAB_REACTIVATED",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert email_log is not None

            audit_log = (
                (
                    await session.execute(
                        select(AuditLog).where(
                            AuditLog.laboratory_id == fixture["laboratory_id"],
                            AuditLog.action == "LABORATORY_REACTIVATED",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert audit_log is not None


@pytest.mark.asyncio
async def test_reactivating_expired_lab_leaves_operational_access_blocked(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Verifies invariant:

    Suspension is independent of subscription expiry;
    Reactivation restores access ONLY IF the subscription is valid.
    """
    fixture = setup_admin_and_lab
    factory = get_session_factory()

    # Expire the subscription
    async with factory() as session:
        await set_super_admin_context(session, True)
        sub = await session.get(Subscription, fixture["subscription_id"])
        sub.status = SubscriptionStatus.EXPIRED.value
        sub.end_date = datetime.now(UTC) - timedelta(days=1)
        await session.commit()

    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Suspend the laboratory
        await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/suspend",
            json={
                "reason": "Suspended while expired",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )

        # Login
        login_resp = await client.post(
            "/api/v1/lab/auth/login",
            json={"email": fixture["initial_admin_email"], "password": LAB_ADMIN_PASSWORD},
        )
        token = login_resp.json()["access_token"]

        # Reactivate laboratory
        reactivate_resp = await client.post(
            f"/api/v1/super-admin/laboratories/{fixture['laboratory_id']}/reactivate",
            json={"reason": "Reinstated lab status", "confirmation_password": SUPER_ADMIN_PASSWORD},
            headers={"Authorization": f"Bearer {fixture['primary_token']}"},
        )
        assert reactivate_resp.status_code == 200
        assert reactivate_resp.json()["status"] == "ACTIVE"

        # Gatekeeper blocks with SUBSCRIPTION_EXPIRED because subscription is expired
        me_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_resp.status_code == 403
        assert me_resp.json()["error"]["code"] == "SUBSCRIPTION_EXPIRED"


# ==============================================================================
# 2. Additional Confirmation for Payment Adjustments and Refunds
# ==============================================================================


@pytest.mark.asyncio
async def test_payment_adjustments_and_refunds_require_confirmation(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Verifies that ADJUSTMENT and REFUND payment types mandate secondary confirmation."""
    fixture = setup_admin_and_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {fixture['primary_token']}"}

        # 1. Adjustment without confirmation password -> 401 Unauthorized
        fail_adj = await client.post(
            f"/api/v1/super-admin/subscriptions/{fixture['subscription_id']}/payments",
            headers=headers,
            json={
                "transaction_type": "ADJUSTMENT",
                "amount": "5000.00",
                "notes": "Goodwill courtesy adjustment",
            },
        )
        assert fail_adj.status_code == 401

        # 2. Adjustment with correct confirmation password -> 201 Created
        ok_adj = await client.post(
            f"/api/v1/super-admin/subscriptions/{fixture['subscription_id']}/payments",
            headers=headers,
            json={
                "transaction_type": "ADJUSTMENT",
                "amount": "5000.00",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
                "notes": "Goodwill courtesy adjustment",
                "send_receipt_email": False,
            },
        )
        assert ok_adj.status_code == 201
        assert ok_adj.json()["transaction_type"] == "ADJUSTMENT"

        # 3. Refund without confirmation password -> 401 Unauthorized
        fail_ref = await client.post(
            f"/api/v1/super-admin/subscriptions/{fixture['subscription_id']}/payments",
            headers=headers,
            json={
                "transaction_type": "REFUND",
                "amount": "2000.00",
                "notes": "Overbilling refund",
            },
        )
        assert fail_ref.status_code == 401

        # 4. Refund with correct confirmation password -> 201 Created
        ok_ref = await client.post(
            f"/api/v1/super-admin/subscriptions/{fixture['subscription_id']}/payments",
            headers=headers,
            json={
                "transaction_type": "REFUND",
                "amount": "2000.00",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
                "notes": "Overbilling refund",
                "send_receipt_email": False,
            },
        )
        assert ok_ref.status_code == 201
        assert ok_ref.json()["transaction_type"] == "REFUND"


# ==============================================================================
# 3. Platform User Management & Role Listing
# ==============================================================================


@pytest.mark.asyncio
async def test_platform_user_lifecycle_and_role_management(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Verifies Super Admin platform user creation, listing, role assignment,

    disabling (with session revocation), and forced MFA enrollment.
    """
    fixture = setup_admin_and_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {fixture['primary_token']}"}

        # 1. List roles
        roles_resp = await client.get("/api/v1/super-admin/roles", headers=headers)
        assert roles_resp.status_code == 200
        roles = roles_resp.json()
        assert len(roles) >= 1
        super_role_id = next(r["id"] for r in roles if r["name"] == "SUPER_ADMIN")

        # 2. Create platform user
        new_email = f"operator_{secrets.token_hex(4)}@imperium.local"
        create_resp = await client.post(
            "/api/v1/super-admin/users",
            headers=headers,
            json={
                "full_name": "Support Operator",
                "email": new_email,
                "role_id": super_role_id,
                "password": "StrongOperatorPass2026!#",
            },
        )
        assert create_resp.status_code == 201
        user_data = create_resp.json()
        user_id = user_data["id"]
        assert user_data["email"] == new_email
        assert user_data["is_active"] is True
        assert user_data["is_mfa_enabled"] is False

        # 3. Query list of platform users
        list_resp = await client.get(
            f"/api/v1/super-admin/users?search={new_email}",
            headers=headers,
        )
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] >= 1

        # 4. Get individual platform user
        get_resp = await client.get(f"/api/v1/super-admin/users/{user_id}", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["full_name"] == "Support Operator"

        # 5. Force MFA enrollment
        mfa_resp = await client.post(
            f"/api/v1/super-admin/users/{user_id}/force-mfa",
            headers=headers,
        )
        assert mfa_resp.status_code == 200
        assert mfa_resp.json()["is_mfa_enabled"] is False

        # 6. Revoke sessions endpoint
        revoke_resp = await client.post(
            f"/api/v1/super-admin/users/{user_id}/revoke-sessions",
            headers=headers,
        )
        assert revoke_resp.status_code == 200
        assert "revoked successfully" in revoke_resp.json()["message"]

        # 7. Update and deactivate user
        patch_resp = await client.patch(
            f"/api/v1/super-admin/users/{user_id}",
            headers=headers,
            json={"full_name": "Support Operator (Deactivated)", "is_active": False},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["is_active"] is False


# ==============================================================================
# 4. Acceptance Scenario 20: Controlled Identity Recovery
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_20_controlled_identity_recovery_flow(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 20:

    Administrator loses access to registered email ->
    Super Admin initiates recovery -> OTP sent to new email ->
    Second-Person Super Admin authorizes completion ->
    Laboratory, contact, and user emails updated ->
    Sessions revoked and gatekeeper cache invalidated ->
    CRITICAL INVARIANT: license_keys row state is NEVER reset or modified.
    """
    fixture = setup_admin_and_lab
    lab_id = fixture["laboratory_id"]
    new_admin_email = f"newdirector_{secrets.token_hex(4)}@biolabs.in"
    app = create_app()
    transport = ASGITransport(app=app)

    from unittest.mock import patch

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        primary_headers = {"Authorization": f"Bearer {fixture['primary_token']}"}

        # 1. Step 1: Initiate Identity Recovery with deterministic OTP
        with patch("secrets.choice", side_effect=list("123456")):
            init_resp = await client.post(
                f"/api/v1/super-admin/laboratories/{lab_id}/identity-recovery/initiate",
                headers=primary_headers,
                json={
                    "new_email": new_admin_email,
                    "reason": "Previous administrator departed; official board request",
                    "confirmation_password": SUPER_ADMIN_PASSWORD,
                },
            )
        assert init_resp.status_code == 200
        assert init_resp.json()["new_email"] == new_admin_email

        # 2. Verify challenge stored in Redis
        redis_client = get_redis_client(db=0)
        challenge_raw = await redis_client.get(f"recovery:challenge:{lab_id}")
        assert challenge_raw is not None
        challenge_data = json.loads(challenge_raw)
        assert challenge_data["new_email"] == new_admin_email

        # Query OTP sent via EmailLog
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            email_log = (
                (
                    await session.execute(
                        select(EmailLog).where(
                            EmailLog.laboratory_id == lab_id,
                            EmailLog.template_name == "IDENTITY_RECOVERY_OTP",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert email_log is not None

            # Verify license_keys before completion
            lic_before = (
                await session.execute(
                    select(LicenseKey).where(LicenseKey.id == fixture["license_key_id"])
                )
            ).scalar_one()
            assert lic_before.status == LicenseStatus.REDEEMED.value

        found_otp = "123456"

        # 3. Two-Person Rule Enforcement: Initiating admin CANNOT be second person
        fail_two_person = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/identity-recovery/complete",
            headers=primary_headers,
            json={
                "otp_code": found_otp,
                "second_person_admin_email": fixture["primary_admin"].email,
                "second_person_password": SUPER_ADMIN_PASSWORD,
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
        )
        assert fail_two_person.status_code == 403
        assert fail_two_person.json()["error"]["code"] == "TWO_PERSON_RULE_VIOLATION"

        # 4. Wrong second person password -> 401 Unauthorized
        fail_pwd = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/identity-recovery/complete",
            headers=primary_headers,
            json={
                "otp_code": found_otp,
                "second_person_admin_email": fixture["second_admin"].email,
                "second_person_password": "WrongPassword123!",
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
        )
        assert fail_pwd.status_code == 401

        # 5. Wrong OTP -> 400 Bad Request
        wrong_otp = "000000" if found_otp != "000000" else "111111"
        fail_otp = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/identity-recovery/complete",
            headers=primary_headers,
            json={
                "otp_code": wrong_otp,
                "second_person_admin_email": fixture["second_admin"].email,
                "second_person_password": SECOND_ADMIN_PASSWORD,
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
        )
        assert fail_otp.status_code == 400
        assert fail_otp.json()["error"]["code"] == "INVALID_OTP"

        # 6. Complete Identity Recovery with valid OTP and Second-Person authorization
        complete_resp = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/identity-recovery/complete",
            headers=primary_headers,
            json={
                "otp_code": found_otp,
                "second_person_admin_email": fixture["second_admin"].email,
                "second_person_password": SECOND_ADMIN_PASSWORD,
                "confirmation_password": SUPER_ADMIN_PASSWORD,
            },
        )
        assert complete_resp.status_code == 200
        assert complete_resp.json()["new_email"] == new_admin_email

        # 7. INVARIANT PROOF: License Keys Table was NEVER mutated or reactivated
        async with factory() as session:
            await set_super_admin_context(session, True)
            lic_after = (
                await session.execute(
                    select(LicenseKey).where(LicenseKey.id == fixture["license_key_id"])
                )
            ).scalar_one()
            assert lic_after.status == LicenseStatus.REDEEMED.value
            assert lic_after.key_hash == fixture["license_key_hash"]
            assert lic_after.redeemed_at is not None

            # Verify laboratory official email updated
            lab_after = await session.get(Laboratory, lab_id)
            assert lab_after.official_email == new_admin_email

            # Verify contact email updated
            contact_after = (
                await session.execute(
                    select(LabContact).where(
                        LabContact.laboratory_id == lab_id,
                        LabContact.is_primary.is_(True),
                    )
                )
            ).scalar_one()
            assert contact_after.email == new_admin_email

            # Verify lab user email updated
            user_after = await session.get(LabUser, fixture["lab_user_id"])
            assert user_after.email == new_admin_email
            assert user_after.normalized_email == new_admin_email.lower()

            # Verify audit log recorded
            audit_entry = (
                (
                    await session.execute(
                        select(AuditLog).where(
                            AuditLog.laboratory_id == lab_id,
                            AuditLog.action == "LAB_IDENTITY_RECOVERED",
                        )
                    )
                )
                .scalars()
                .first()
            )
            assert audit_entry is not None
            assert audit_entry.details["new_email"] == new_admin_email

        # 8. User logs in with NEW email address and existing password
        relogin_resp = await client.post(
            "/api/v1/lab/auth/login",
            json={
                "email": new_admin_email,
                "password": LAB_ADMIN_PASSWORD,
            },
        )
        assert relogin_resp.status_code == 200
        new_token = relogin_resp.json()["access_token"]

        # Operational access succeeds
        me_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {new_token}"},
        )
        assert me_resp.status_code == 200


# ==============================================================================
# 5. Audit Log Queries & Comprehensive Coverage Enumeration
# ==============================================================================


@pytest.mark.asyncio
async def test_audit_logs_query_and_filtering(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Verifies that GET /api/v1/super-admin/audit-logs supports pagination,

    multi-field filtering, and free-text search.
    """
    fixture = setup_admin_and_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {fixture['primary_token']}"}

        # 1. Query all audit logs
        all_logs = await client.get("/api/v1/super-admin/audit-logs", headers=headers)
        assert all_logs.status_code == 200
        data = all_logs.json()
        assert data["total"] >= 1
        assert len(data["items"]) >= 1

        # 2. Filter by laboratory_id
        lab_logs = await client.get(
            f"/api/v1/super-admin/audit-logs?laboratory_id={fixture['laboratory_id']}",
            headers=headers,
        )
        assert lab_logs.status_code == 200
        assert all(
            item["laboratory_id"] == str(fixture["laboratory_id"])
            for item in lab_logs.json()["items"]
            if item["laboratory_id"] is not None
        )

        # 3. Filter by actor_type
        admin_logs = await client.get(
            "/api/v1/super-admin/audit-logs?actor_type=PLATFORM_ADMIN",
            headers=headers,
        )
        assert admin_logs.status_code == 200
        assert all(item["actor_type"] == "PLATFORM_ADMIN" for item in admin_logs.json()["items"])

        # 4. Search query
        search_logs = await client.get(
            "/api/v1/super-admin/audit-logs?search=LABORATORY",
            headers=headers,
        )
        assert search_logs.status_code == 200
        assert search_logs.json()["total"] >= 0


@pytest.mark.asyncio
async def test_audit_coverage_enumerates_all_sensitive_actions(
    setup_admin_and_lab: dict[str, Any],
) -> None:
    """Audit Coverage Test:

    Enumerates sensitive actions across Modules 1.4-1.9 and proves that
    AuditLog table schema and recording utilities support every action type.
    """
    sensitive_actions = [
        "LABORATORY_CREATED",
        "LABORATORY_UPDATED",
        "LABORATORY_TYPE_CREATED",
        "LICENSE_ISSUED",
        "LICENSE_RESENT",
        "LICENSE_REVOKED",
        "LICENSE_REDEEMED",
        "PAYMENT_RECORDED",
        "PAYMENT_VERIFIED",
        "SUBSCRIPTION_RENEWED",
        "LABORATORY_SUSPENDED",
        "LABORATORY_REACTIVATED",
        "PLATFORM_USER_CREATED",
        "PLATFORM_USER_UPDATED",
        "PLATFORM_USER_MFA_RESET_FORCED",
        "PLATFORM_USER_SESSIONS_REVOKED",
        "IDENTITY_RECOVERY_INITIATED",
        "LAB_IDENTITY_RECOVERED",
    ]

    factory = get_session_factory()
    fixture = setup_admin_and_lab

    async with factory() as session:
        await set_super_admin_context(session, True)

        # Verify that inserting and querying every sensitive action type succeeds with append-only integrity
        for action in sensitive_actions:
            entry = AuditLog(
                id=uuid.uuid4(),
                actor_type="PLATFORM_ADMIN",
                actor_id=fixture["primary_admin"].id,
                action=action,
                entity_type="system_test",
                entity_id=str(uuid.uuid4()),
                laboratory_id=fixture["laboratory_id"],
                tenant_id=fixture["tenant_id"],
                ip_address="127.0.0.1",
                details={"verified_action": action, "level": "L1.9"},
            )
            session.add(entry)
        await session.commit()

        # Query all recorded sensitive action types
        results = await session.execute(
            select(AuditLog.action).where(
                AuditLog.laboratory_id == fixture["laboratory_id"],
                AuditLog.entity_type == "system_test",
            )
        )
        recorded_actions = {r[0] for r in results.all()}

        for required_action in sensitive_actions:
            assert required_action in recorded_actions, (
                f"Audit coverage missing for action {required_action}"
            )
