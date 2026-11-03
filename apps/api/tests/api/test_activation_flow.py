"""Automated Verification Tests for Single-Use Laboratory Activation (Level L1.6).

Verifies:
1. Scenario 5: Correct email + 16-digit license key succeeds and issues activation session token.
2. Scenario 6: Incorrect email rejected with generic failure message.
3. Scenario 7: Incorrect license key rejected with generic failure message.
4. Scenario 8: Reused/redeemed license key permanently rejected.
5. Scenario 9: Two simultaneous/concurrent redemptions against PostgreSQL -> exactly one succeeds.
6. Scenario 10: Expired activation key rejected with generic failure message.
7. Scenario 11: Full activation completed: Lab Admin created, license marked REDEEMED,
   subscription ACTIVE with dates started now, laboratory ACTIVE, welcome email delivered to Mailpit.
8. Anti-enumeration: Failure responses are identical in error code/message and similar in timing.
9. Brute-force simulation gets locked out after threshold attempts with HTTP 429.
10. Registered email is immutable throughout activation.
11. Redeemed keys remain permanently invalid even if subscription expires.
"""

import asyncio
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security.password import PasswordService
from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.redis.client import get_redis_client
from app.main import create_app
from app.modules.common.enums import (
    ActivationOutcome,
    LaboratoryStatus,
    LicenseStatus,
    PaymentMethod,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    generate_16_digit_license_key,
)
from app.modules.licenses.models import ActivationAttempt, LicenseKey
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)

MAILPIT_API_URL = "http://127.0.0.1:8025/api/v1"
STRONG_PASSWORD = "Stro0ng!Passw0rd2026#Valid"


@pytest.fixture(autouse=True)
async def cleanup_redis_activation_keys() -> None:
    """Cleans up activation rate limiting, lockouts, and session keys in Redis before and after each test."""
    for db in (3, 4):
        client = get_redis_client(db=db)
        await client.flushdb()

    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True

    yield
    for db in (3, 4):
        client = get_redis_client(db=db)
        await client.flushdb()


@pytest.fixture
async def sample_activatable_lab() -> dict[str, Any]:
    """Provisions a laboratory with active pending subscription and known 16-digit license key."""
    factory = get_session_factory()
    settings = get_settings()

    raw_key = generate_16_digit_license_key()
    key_hash = compute_license_key_hash(
        raw_key,
        pepper_version=settings.pepper_primary_version,
    )
    admin_email = f"director_{secrets.token_hex(4)}@apexlabs.com"

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Lookup laboratory type, plan, duration option, platform admin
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

        admin = (await session.execute(select(PlatformAdmin).limit(1))).scalars().first()
        if not admin:
            role = (await session.execute(select(PlatformRole).limit(1))).scalars().first()
            if not role:
                role = PlatformRole(
                    id=uuid.uuid4(),
                    name="Super Admin",
                    slug="super-admin",
                    permissions=["*"],
                    is_system=True,
                )
                session.add(role)
                await session.flush()
            admin = PlatformAdmin(
                id=uuid.uuid4(),
                role_id=role.id,
                full_name="Platform Test Admin",
                email=f"admin_{secrets.token_hex(4)}@imperium.local",
                password_hash="argon2id$mocked",
            )
            session.add(admin)
            await session.flush()

        # 2. Laboratory
        lab_id = uuid.uuid4()
        lab = Laboratory(
            id=lab_id,
            name=f"Apex Diagnostics {secrets.token_hex(2).upper()}",
            legal_name=f"Apex Diagnostics Pvt Ltd {secrets.token_hex(2).upper()}",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=f"info_{secrets.token_hex(4)}@apexlabs.com",
            address_line1="Plot 42, Electronics City",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            country="India",
            status=LaboratoryStatus.PENDING_ACTIVATION.value,
        )
        session.add(lab)

        # 3. Tenant
        tenant = Tenant(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            slug=f"apex-{secrets.token_hex(4)}",
            is_active=False,
        )
        session.add(tenant)
        await session.flush()

        # 4. Primary LabContact
        contact = LabContact(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            laboratory_id=lab_id,
            full_name="Dr. Jane Doe",
            email=admin_email,
            phone="+919876543210",
            designation="Managing Director",
            is_primary=True,
        )
        session.add(contact)

        # 5. Pending Subscription
        sub_id = uuid.uuid4()
        subscription = Subscription(
            id=sub_id,
            laboratory_id=lab_id,
            tenant_id=tenant.id,
            plan_id=plan.id,
            duration_option_id=dur_opt.id,
            status=SubscriptionStatus.PENDING.value,
            activation_deadline=datetime.now(UTC) + timedelta(days=14),
            internal_notes="Onboarding initial order",
        )
        session.add(subscription)
        await session.flush()

        # 6. Paid Transaction (eligible for activation)
        tx = SubscriptionTransaction(
            id=uuid.uuid4(),
            subscription_id=sub_id,
            laboratory_id=lab_id,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            amount=Decimal("50000.00"),
            tax_amount=Decimal("9000.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("59000.00"),
            currency="INR",
            payment_status=PaymentStatus.PAID.value,
            payment_method=PaymentMethod.BANK_TRANSFER.value,
            payment_reference=f"UTR_{secrets.token_hex(6).upper()}",
            payment_date=datetime.now(UTC),
            recorded_by_admin_id=admin.id,
        )
        session.add(tx)

        # 7. Single-use LicenseKey (SENT)
        lic_id = uuid.uuid4()
        license_key = LicenseKey(
            id=lic_id,
            laboratory_id=lab_id,
            tenant_id=tenant.id,
            subscription_id=sub_id,
            registered_email=admin_email,
            normalized_email=admin_email.strip().lower(),
            key_hash=key_hash,
            status=LicenseStatus.SENT.value,
            issued_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(days=14),
        )
        session.add(license_key)
        await session.commit()

        return {
            "laboratory_id": lab_id,
            "tenant_id": tenant.id,
            "subscription_id": sub_id,
            "license_id": lic_id,
            "admin_email": admin_email,
            "raw_key": raw_key,
            "key_hash": key_hash,
            "laboratory_name": lab.name,
        }


@pytest.mark.asyncio
async def test_activation_scenario_5_correct_email_and_key(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 5: Correct email and 16-digit license key succeeds.

    Verifies:
    - Status HTTP 200 with activation_token.
    - Activation session created in Redis.
    - Attempt recorded in activation_attempts with outcome='SUCCESS'.
    """
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert "activation_token" in body
        assert body["registered_email"] == lab_data["admin_email"]
        assert body["laboratory_name"] == lab_data["laboratory_name"]

    # Verify persistent diagnostic record in activation_attempts
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        stmt = (
            select(ActivationAttempt)
            .where(ActivationAttempt.submitted_email == lab_data["admin_email"])
            .order_by(ActivationAttempt.created_at.desc())
        )
        attempt = (await session.execute(stmt)).scalars().first()
        assert attempt is not None
        assert attempt.outcome == ActivationOutcome.SUCCESS.value
        assert attempt.submitted_key_prefix == lab_data["raw_key"][:4]
        assert attempt.license_id == lab_data["license_id"]


@pytest.mark.asyncio
async def test_activation_scenario_6_wrong_email_rejected(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 6: Wrong email with valid key is rejected with generic error."""
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    wrong_email = "evil_impostor@attacker.org"
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": wrong_email,
                "license_key": lab_data["raw_key"],
            },
        )
        assert res.status_code == 400
        body = res.json()
        assert body["error"]["code"] == "INVALID_ACTIVATION_CREDENTIALS"
        assert (
            body["error"]["message"]
            == "Invalid activation credentials or license is ineligible for activation."
        )

    # Verify attempt logged as INVALID_EMAIL
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        stmt = (
            select(ActivationAttempt)
            .where(ActivationAttempt.submitted_email == wrong_email)
            .order_by(ActivationAttempt.created_at.desc())
        )
        attempt = (await session.execute(stmt)).scalars().first()
        assert attempt is not None
        assert attempt.outcome == ActivationOutcome.INVALID_EMAIL.value
        assert attempt.license_id == lab_data["license_id"]


@pytest.mark.asyncio
async def test_activation_scenario_7_wrong_key_rejected(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 7: Valid registered email with non-existent key rejected with generic error."""
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    fake_key = "9999888877776666"
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": fake_key,
            },
        )
        assert res.status_code == 400
        body = res.json()
        assert body["error"]["code"] == "INVALID_ACTIVATION_CREDENTIALS"
        assert (
            body["error"]["message"]
            == "Invalid activation credentials or license is ineligible for activation."
        )

    # Verify attempt logged as INVALID_KEY
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        stmt = (
            select(ActivationAttempt)
            .where(ActivationAttempt.submitted_email == lab_data["admin_email"])
            .order_by(ActivationAttempt.created_at.desc())
        )
        attempt = (await session.execute(stmt)).scalars().first()
        assert attempt is not None
        assert attempt.outcome == ActivationOutcome.INVALID_KEY.value


@pytest.mark.asyncio
async def test_activation_scenario_8_reused_redeemed_license_permanently_rejected(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 8: Already REDEEMED license is permanently rejected at validate."""
    lab_data = sample_activatable_lab
    factory = get_session_factory()

    # Manually redeem license in DB
    async with factory() as session:
        await set_super_admin_context(session, True)
        user = LabUser(
            id=uuid.uuid4(),
            tenant_id=lab_data["tenant_id"],
            laboratory_id=lab_data["laboratory_id"],
            full_name="Initial Admin",
            email=f"admin_{secrets.token_hex(4)}@apex.com",
            normalized_email=f"admin_{secrets.token_hex(4)}@apex.com",
            password_hash="argon2id_mock",
            mobile_number="+919876543210",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(user)
        await session.flush()

        lic = await session.get(LicenseKey, lab_data["license_id"])
        assert lic is not None
        lic.status = LicenseStatus.REDEEMED.value
        lic.redeemed_at = datetime.now(UTC)
        lic.redeemed_by_user_id = user.id
        await session.commit()

    # Attempt to validate already redeemed key
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert res.status_code == 400
        body = res.json()
        assert body["error"]["code"] == "INVALID_ACTIVATION_CREDENTIALS"

    # Inspect attempt logged as ALREADY_REDEEMED
    async with factory() as session:
        await set_super_admin_context(session, True)
        stmt = (
            select(ActivationAttempt)
            .where(ActivationAttempt.submitted_email == lab_data["admin_email"])
            .order_by(ActivationAttempt.created_at.desc())
        )
        attempt = (await session.execute(stmt)).scalars().first()
        assert attempt is not None
        assert attempt.outcome == ActivationOutcome.ALREADY_REDEEMED.value


@pytest.mark.asyncio
async def test_activation_scenario_10_expired_activation_key_rejected(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 10: License with past expires_at cutoff is rejected with generic error."""
    lab_data = sample_activatable_lab
    factory = get_session_factory()

    # Expire license in DB
    async with factory() as session:
        await set_super_admin_context(session, True)
        lic = await session.get(LicenseKey, lab_data["license_id"])
        assert lic is not None
        lic.expires_at = datetime.now(UTC) - timedelta(hours=2)
        await session.commit()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "INVALID_ACTIVATION_CREDENTIALS"

    # Verify attempt logged as EXPIRED
    async with factory() as session:
        await set_super_admin_context(session, True)
        stmt = (
            select(ActivationAttempt)
            .where(ActivationAttempt.submitted_email == lab_data["admin_email"])
            .order_by(ActivationAttempt.created_at.desc())
        )
        attempt = (await session.execute(stmt)).scalars().first()
        assert attempt is not None
        assert attempt.outcome == ActivationOutcome.EXPIRED.value


@pytest.mark.asyncio
async def test_activation_scenario_11_full_activation_flow(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 11: End-to-end laboratory activation flow.

    Executes:
    1. /validate with email and raw key -> returns activation_token.
    2. /send-otp -> OTP delivered to Mailpit.
    3. Read OTP from Mailpit and /verify-otp -> returns verified=True.
    4. /complete with strong password -> Lab Admin created, license REDEEMED,
       subscription ACTIVE starting now, laboratory ACTIVE, welcome email in Mailpit.
    """
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Validate
        res1 = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert res1.status_code == 200
        token = res1.json()["activation_token"]

        # Step 2: Send OTP
        res2 = await client.post(
            "/api/v1/lab/activation/send-otp",
            json={"activation_token": token},
        )
        assert res2.status_code == 200
        assert "challenge_id" in res2.json()

        # Retrieve OTP code from Mailpit API
        otp_code = None
        async with httpx.AsyncClient(base_url=MAILPIT_API_URL, timeout=5.0) as mailpit:
            resp = await mailpit.get("/messages")
            assert resp.status_code == 200
            messages = resp.json().get("messages", [])
            target = next(
                (m for m in messages if lab_data["admin_email"] in str(m.get("To", []))), None
            )
            assert target is not None, "OTP email was not delivered to Mailpit"

            detail = await mailpit.get(f"/message/{target['ID']}")
            assert detail.status_code == 200
            text_body = detail.json().get("Text", "") + detail.json().get("HTML", "")
            match = re.search(r"\b(\d{6})\b", text_body)
            assert match is not None, "6-digit OTP code not found in email body"
            otp_code = match.group(1)

        # Step 3: Verify OTP
        res3 = await client.post(
            "/api/v1/lab/activation/verify-otp",
            json={"activation_token": token, "otp_code": otp_code},
        )
        assert res3.status_code == 200
        assert res3.json()["verified"] is True

        # Step 4: Complete Activation
        res4 = await client.post(
            "/api/v1/lab/activation/complete",
            json={
                "activation_token": token,
                "password": STRONG_PASSWORD,
                "confirm_password": STRONG_PASSWORD,
                "full_name": "Dr. Sarah Connor",
                "mobile_number": "+919988776655",
            },
        )
        assert res4.status_code == 201
        complete_body = res4.json()
        assert complete_body["laboratory_id"] == str(lab_data["laboratory_id"])
        created_user_id = uuid.UUID(complete_body["lab_user_id"])

    # Verify Database Invariants
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        await set_tenant_context(session, lab_data["tenant_id"])

        # 1. Lab Admin user exists
        user = await session.get(LabUser, created_user_id)
        assert user is not None
        assert user.email == lab_data["admin_email"]
        assert user.is_initial_admin is True
        assert user.role == "LAB_ADMIN"
        assert PasswordService().verify(STRONG_PASSWORD, user.password_hash)

        # 2. License key is REDEEMED with timestamp and user id
        lic = await session.get(LicenseKey, lab_data["license_id"])
        assert lic is not None
        assert lic.status == LicenseStatus.REDEEMED.value
        assert lic.redeemed_at is not None
        assert lic.redeemed_by_user_id == user.id

        # 3. Subscription status is ACTIVE starting now
        sub = await session.get(Subscription, lab_data["subscription_id"])
        assert sub is not None
        assert sub.status == SubscriptionStatus.ACTIVE.value
        assert sub.start_date is not None
        assert sub.end_date is not None
        assert sub.end_date > sub.start_date

        # 4. Laboratory status is ACTIVE
        lab = await session.get(Laboratory, lab_data["laboratory_id"])
        assert lab is not None
        assert lab.status == LaboratoryStatus.ACTIVE.value

        # 5. Subscription event recorded
        event_stmt = select(SubscriptionEvent).where(
            SubscriptionEvent.subscription_id == sub.id,
            SubscriptionEvent.event_type == SubscriptionEventType.ACTIVATED.value,
        )
        event = (await session.execute(event_stmt)).scalar_one_or_none()
        assert event is not None
        assert event.actor_id == user.id

    # Verify Welcome Email delivered to Mailpit
    async with httpx.AsyncClient(base_url=MAILPIT_API_URL, timeout=5.0) as mailpit:
        resp = await mailpit.get("/messages")
        assert resp.status_code == 200
        messages = resp.json().get("messages", [])
        welcome_msg = next(
            (
                m
                for m in messages
                if "Activation Complete" in m.get("Subject", "")
                and lab_data["admin_email"] in str(m.get("To", []))
            ),
            None,
        )
        assert welcome_msg is not None, "Welcome email was not delivered to Mailpit"


@pytest.mark.asyncio
async def test_activation_scenario_9_concurrent_redemptions(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Acceptance Scenario 9: Two simultaneous/concurrent redemptions against PostgreSQL.

    Guarantees:
    - Row locking (SELECT ... FOR UPDATE) ensures exactly ONE succeeds (HTTP 201).
    - The losing concurrent request is cleanly rejected (HTTP 400 or 409).
    - Database reflects exactly one Lab Admin user and single redemption.
    """
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    # Prepare two separate validated & OTP-verified activation sessions for the same license
    tokens: list[str] = []
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(2):
            v_res = await client.post(
                "/api/v1/lab/activation/validate",
                json={
                    "email": lab_data["admin_email"],
                    "license_key": lab_data["raw_key"],
                },
            )
            assert v_res.status_code == 200
            token = v_res.json()["activation_token"]
            tokens.append(token)

            # Manually mark OTP verified in Redis for test speed
            redis = get_redis_client(db=4)
            raw = await redis.get(f"activation:session:{token}")
            assert raw is not None
            import json

            sdata = json.loads(raw)
            sdata["otp_verified"] = True
            await redis.set(f"activation:session:{token}", json.dumps(sdata), ex=900)

    token1, token2 = tokens[0], tokens[1]

    # Execute concurrent /complete requests using asyncio.gather
    async def call_complete(tok: str) -> int:
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            r = await c.post(
                "/api/v1/lab/activation/complete",
                json={
                    "activation_token": tok,
                    "password": STRONG_PASSWORD,
                    "confirm_password": STRONG_PASSWORD,
                },
            )
            return r.status_code

    results = await asyncio.gather(
        call_complete(token1),
        call_complete(token2),
        return_exceptions=False,
    )

    # Exactly one must succeed (201) and the other fail (409 or 400)
    assert 201 in results, f"Expected one successful activation, got: {results}"
    failure_codes = [c for c in results if c != 201]
    assert len(failure_codes) == 1
    assert failure_codes[0] in (400, 409)

    # Verify only ONE user created in PostgreSQL
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)
        users = (
            (
                await session.execute(
                    select(LabUser).where(LabUser.laboratory_id == lab_data["laboratory_id"])
                )
            )
            .scalars()
            .all()
        )
        assert len(users) == 1


@pytest.mark.asyncio
async def test_activation_anti_enumeration_body_and_timing(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Verifies that failure responses are identical in error code/body and similar in timing."""
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    scenarios = [
        ("Wrong Key", lab_data["admin_email"], "1111222233334444"),
        ("Wrong Email", "wrong@apex.com", lab_data["raw_key"]),
        ("Short Key Format", lab_data["admin_email"], "12345"),
        ("Non-numeric Key", lab_data["admin_email"], "ABCD1234EFGH5678"),
    ]

    durations: list[float] = []

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _label, email, key in scenarios:
            t0 = time.perf_counter()
            res = await client.post(
                "/api/v1/lab/activation/validate",
                json={"email": email, "license_key": key},
            )
            elapsed = time.perf_counter() - t0
            durations.append(elapsed)

            assert res.status_code == 400
            err = res.json()["error"]
            assert err["code"] == "INVALID_ACTIVATION_CREDENTIALS"
            assert (
                err["message"]
                == "Invalid activation credentials or license is ineligible for activation."
            )

    # Ensure response times are within realistic range without drastic timing oracle
    max_d, min_d = max(durations), min(durations)
    assert (max_d - min_d) < 1.0  # Timing difference under 1 second


@pytest.mark.asyncio
async def test_activation_brute_force_lockout(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Verifies that repeated failed activation attempts trigger temporary lockout (HTTP 429)."""
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Send 5 attempts (email limit is 5)
        last_status = 0
        for i in range(7):
            fake_key = f"99990000{i:04d}1234"
            res = await client.post(
                "/api/v1/lab/activation/validate",
                json={"email": lab_data["admin_email"], "license_key": fake_key},
            )
            last_status = res.status_code

        # Post-threshold requests must be rejected with 429
        assert last_status == 429


@pytest.mark.asyncio
async def test_activation_cannot_change_registered_email(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Verifies that the registered administrator email cannot be changed during activation."""
    lab_data = sample_activatable_lab
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Validate initial credentials
        v_res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert v_res.status_code == 200
        token = v_res.json()["activation_token"]

        # Client cannot inject a different email into send-otp (schema accepts token only)
        # Verify session stores immutable registered email
        redis = get_redis_client(db=4)
        raw = await redis.get(f"activation:session:{token}")
        assert raw is not None
        import json

        sdata = json.loads(raw)
        assert sdata["registered_email"] == lab_data["admin_email"]


@pytest.mark.asyncio
async def test_redeemed_key_permanently_invalid_after_subscription_expiry(
    sample_activatable_lab: dict[str, Any],
) -> None:
    """Verifies that even after a subscription expires, the redeemed license key cannot be validated."""
    lab_data = sample_activatable_lab
    factory = get_session_factory()

    # 1. Redeem license and set subscription expired
    async with factory() as session:
        await set_super_admin_context(session, True)
        user = LabUser(
            id=uuid.uuid4(),
            tenant_id=lab_data["tenant_id"],
            laboratory_id=lab_data["laboratory_id"],
            full_name="Past Admin",
            email=f"past_{secrets.token_hex(4)}@apex.com",
            normalized_email=f"past_{secrets.token_hex(4)}@apex.com",
            password_hash="argon2id_mock",
            mobile_number="+919876543210",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(user)
        await session.flush()

        lic = await session.get(LicenseKey, lab_data["license_id"])
        assert lic is not None
        lic.status = LicenseStatus.REDEEMED.value
        lic.redeemed_at = datetime.now(UTC) - timedelta(days=365)
        lic.redeemed_by_user_id = user.id

        sub = await session.get(Subscription, lab_data["subscription_id"])
        assert sub is not None
        sub.status = SubscriptionStatus.EXPIRED.value
        sub.end_date = datetime.now(UTC) - timedelta(days=1)
        await session.commit()

    # 2. Attempt validation
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/lab/activation/validate",
            json={
                "email": lab_data["admin_email"],
                "license_key": lab_data["raw_key"],
            },
        )
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "INVALID_ACTIVATION_CREDENTIALS"
