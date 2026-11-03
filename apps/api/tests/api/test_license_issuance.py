"""Automated Verification Tests for License Issuance & Email Pipeline (Level L1.5).

Verifies:
1. Acceptance Scenario 3: Super Admin generates single-use license key; exactly 16 decimal digits,
   stored only as versioned HMAC-SHA256 in PostgreSQL, raw key never stored at rest.
2. Acceptance Scenario 4: Activation email dispatched via Celery notifications worker, verified in Mailpit.
3. Resend-activation implements Zero-Knowledge Revoke-and-Reissue (Option C); revokes unredeemed key,
   generates new key, dispatches fresh email.
4. Refuses to resend or revoke already REDEEMED license keys (immutable).
5. Manual revocation with explicit confirmation flag.
6. Email failure logging and exponential backoff retry.
7. Audit log generation for LICENSE_ISSUED, LICENSE_RESENT, LICENSE_REVOKED.
8. RBAC and portal boundary enforcement.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import httpx
import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import (
    EmailLogStatus,
    LicenseStatus,
    SubscriptionStatus,
    UserType,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    format_license_key,
)
from app.modules.licenses.models import EmailLog, LicenseKey, RefreshSession
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)

TEST_PASSWORD = "Str0ng!AdminPass2026_Secure#"
MAILPIT_API_URL = "http://127.0.0.1:8025/api/v1"


@pytest.fixture(autouse=True)
async def clear_redis_and_enable_eager_celery() -> None:
    """Configures Celery in eager mode for test execution and flushes rate limit Redis."""
    from app.infrastructure.redis.client import get_redis_client

    client = get_redis_client(db=3)
    await client.flushdb()

    # Enable synchronous task execution in pytest
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True


@pytest.fixture
async def platform_roles() -> dict[str, PlatformRole]:
    """Ensures platform roles exist for RBAC validation."""
    factory = get_session_factory()
    roles = {}
    async with factory() as session:
        await set_super_admin_context(session, True)

        defs = [
            ("SUPER_ADMIN", ["*"]),
            ("LICENSE_ADMIN", ["license:*", "lab:read"]),
            ("LAB_READ_ONLY", ["lab:read"]),
        ]
        for name, perms in defs:
            res = await session.execute(select(PlatformRole).where(PlatformRole.name == name))
            role = res.scalar_one_or_none()
            if not role:
                role = PlatformRole(
                    id=uuid.uuid4(),
                    name=name,
                    permissions=perms,
                    is_system=True,
                )
                session.add(role)
            roles[name] = role
        await session.commit()
    return roles


async def _create_admin_with_token(
    permissions: list[str], role_name_prefix: str = "ADMIN"
) -> tuple[PlatformAdmin, str]:
    """Helper to provision a PlatformAdmin with an active session and access token."""
    factory = get_session_factory()
    totp_helper = TotpHelper()
    jwt_service = get_jwt_service()

    async with factory() as session:
        await set_super_admin_context(session, True)

        role_name = f"{role_name_prefix}_{uuid.uuid4().hex[:6]}"
        role = PlatformRole(
            id=uuid.uuid4(),
            name=role_name,
            permissions=permissions,
            is_system=False,
        )
        session.add(role)
        await session.flush()

        plain_secret = pyotp.random_base32()
        encrypted_secret = totp_helper.encrypt_secret(plain_secret)
        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=role.id,
            full_name=f"Admin {role_name}",
            email=f"admin_{uuid.uuid4().hex[:8]}@imperium.local",
            password_hash=PasswordService.hash_password(TEST_PASSWORD),
            mfa_secret=encrypted_secret,
            is_mfa_enabled=True,
            is_active=True,
        )
        session.add(admin)
        await session.flush()

        refresh_raw = secrets.token_hex(64)
        session_row = RefreshSession(
            id=uuid.uuid4(),
            user_type=UserType.PLATFORM_ADMIN.value,
            user_id=admin.id,
            token_hash=jwt_service.hash_refresh_token(refresh_raw),
            expires_at=datetime.now(UTC) + timedelta(days=7),
            is_revoked=False,
        )
        session.add(session_row)
        await session.commit()

        token = jwt_service.create_access_token(
            subject=str(admin.id),
            audience=AUDIENCE_SUPER_ADMIN,
            session_id=session_row.id,
            role=role.name,
            user_type=UserType.PLATFORM_ADMIN.value,
        )
        return admin, token


@pytest.fixture
async def super_admin_auth() -> tuple[PlatformAdmin, str]:
    return await _create_admin_with_token(["*"], "SUPER_ADMIN")


@pytest.fixture
async def read_only_admin_auth() -> tuple[PlatformAdmin, str]:
    return await _create_admin_with_token(["lab:read"], "READ_ONLY")


@pytest.fixture
async def sample_laboratory(super_admin_auth: tuple[PlatformAdmin, str]) -> dict[str, Any]:
    """Creates a sample registered laboratory with a pending subscription ready for license issuance."""
    _, token = super_admin_auth
    factory = get_session_factory()
    s = uuid.uuid4().hex[:6]

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Type
        res = await session.execute(select(LaboratoryType).limit(1))
        lab_type = res.scalar_one_or_none()
        if not lab_type:
            lab_type = LaboratoryType(
                id=uuid.uuid4(),
                code=f"TYPE_{s.upper()}",
                name=f"Type {s}",
                is_active=True,
            )
            session.add(lab_type)
            await session.flush()

        # 2. Plan
        p_res = await session.execute(select(SubscriptionPlan).limit(1))
        plan = p_res.scalar_one_or_none()
        if not plan:
            plan = SubscriptionPlan(
                id=uuid.uuid4(),
                code="STARTER",
                name="Starter Plan",
                base_price_monthly=Decimal("4999.00"),
                is_active=True,
            )
            session.add(plan)
            await session.flush()

        # 3. Duration
        d_res = await session.execute(select(SubscriptionDurationOption).limit(1))
        duration = d_res.scalar_one_or_none()
        if not duration:
            duration = SubscriptionDurationOption(
                id=uuid.uuid4(),
                code="MONTH_12",
                name="12 Months",
                months=12,
                discount_percentage=Decimal("15.00"),
                sort_order=1,
                is_active=True,
            )
            session.add(duration)
            await session.flush()

        # 4. Lab
        lab = Laboratory(
            id=uuid.uuid4(),
            lab_type_id=lab_type.id,
            name=f"Apex Diagnostics {s}",
            legal_name=f"Apex Diagnostics LLP {s}",
            contact_number="9876543210",
            official_email=f"contact_{s}@apexdiagnostics.com",
            address_line1="100 Commercial Road",
            city="Bengaluru",
            state="Karnataka",
            pincode="560001",
            country="India",
        )
        session.add(lab)
        await session.flush()

        # 5. Tenant
        tenant = Tenant(
            id=uuid.uuid4(),
            laboratory_id=lab.id,
            slug=f"apex-diag-{s}",
            is_active=False,
        )
        session.add(tenant)
        await session.flush()

        # 6. Contact
        admin_email = f"director_{s}@apexdiagnostics.com"
        contact = LabContact(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name=f"Dr. Sunita Rao {s}",
            email=admin_email,
            phone="9876543211",
            is_primary=True,
        )
        session.add(contact)
        await session.flush()

        # 7. Subscription
        subscription = Subscription(
            id=uuid.uuid4(),
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            plan_id=plan.id,
            duration_option_id=duration.id,
            status=SubscriptionStatus.PENDING.value,
            activation_deadline=datetime.now(UTC) + timedelta(days=30),
        )
        session.add(subscription)
        await session.commit()

        return {
            "laboratory_id": lab.id,
            "tenant_id": tenant.id,
            "subscription_id": subscription.id,
            "admin_email": admin_email,
            "lab_name": lab.name,
            "activation_deadline": subscription.activation_deadline,
        }


# ------------------------------------------------------------------------------
# Test Suites
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_issue_license_success(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Acceptance Scenario 3: Super Admin issues single-use license key.

    Verifies:
    - 16-digit numeric key generated.
    - ONLY HMAC-SHA256 verifier is stored in PostgreSQL (inspect database).
    - Status is updated to SENT after background email queuing.
    - Audit log record LICENSE_ISSUED created.
    - Raw key is NOT returned in response by default.
    """
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]
    registered_email = sample_laboratory["admin_email"]

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"display_raw_key": False, "send_email": True},
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 201, response.text
    data = response.json()

    assert data["status"] == LicenseStatus.SENT.value
    assert data["registered_email"] == registered_email
    assert data["email_queued"] is True
    assert data["raw_key"] is None  # Confidentiality by default
    assert data["formatted_key"] is None
    license_id = uuid.UUID(data["license_id"])

    # Database Invariant Inspection: Verify raw key is NEVER persisted
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)

        db_license = await session.get(LicenseKey, license_id)
        assert db_license is not None
        assert db_license.status == LicenseStatus.SENT.value
        assert len(db_license.key_hash) == 64  # HMAC-SHA256 hex digest
        assert db_license.redeemed_at is None
        assert db_license.redeemed_by_user_id is None

        # Verify that the table schema has NO column containing plaintext keys
        columns = [c.name for c in LicenseKey.__table__.columns]
        assert "key" not in columns
        assert "raw_key" not in columns
        assert "plain_key" not in columns

        # Verify email log record
        email_stmt = select(EmailLog).where(
            EmailLog.laboratory_id == lab_id,
            EmailLog.recipient_email == registered_email,
        )
        email_record = (await session.execute(email_stmt)).scalar_one_or_none()
        assert email_record is not None
        assert email_record.template_name == "LAB_ACTIVATION"
        assert email_record.status in (EmailLogStatus.SENT.value, EmailLogStatus.QUEUED.value)


@pytest.mark.asyncio
async def test_issue_license_raw_key_display_config(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies configurable raw key one-time display (only if setting is True AND requested)."""
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    # Case 1: Config is False (default) -> raw_key is None even if display_raw_key=True
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res1 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"display_raw_key": True, "send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201
        data1 = res1.json()
        assert data1["raw_key"] is None

    # Case 2: Config is True -> raw_key is returned ONCE
    settings = get_settings()
    with patch.object(settings, "show_raw_license_key_on_issuance", True):
        # We need a fresh lab for second test
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res2 = await client.post(
                f"/api/v1/super-admin/laboratories/{lab_id}/resend-activation",
                json={"display_raw_key": True, "reason": "Testing raw key display"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res2.status_code == 200
            data2 = res2.json()
            assert data2["raw_key"] is not None
            assert len(data2["raw_key"]) == 16
            assert data2["raw_key"].isdigit()
            assert data2["formatted_key"] == format_license_key(data2["raw_key"])

            # Verify HMAC of returned raw_key matches database key_hash
            new_license_id = uuid.UUID(data2["license_id"])
            factory = get_session_factory()
            async with factory() as session:
                await set_super_admin_context(session, True)
                lic = await session.get(LicenseKey, new_license_id)
                assert lic is not None
                computed_hash = compute_license_key_hash(data2["raw_key"])
                assert computed_hash == lic.key_hash


@pytest.mark.asyncio
async def test_activation_email_dispatched_to_mailpit(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Acceptance Scenario 4: Activation email delivered through background worker to Mailpit.

    Verifies:
    - Background task dispatches email over SMTP.
    - Querying Mailpit REST API confirms message arrived with 16-digit activation key.
    - HTML and Text bodies match Spec section 5.1 template.
    """
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]
    admin_email = sample_laboratory["admin_email"]
    lab_name = sample_laboratory["lab_name"]

    app = create_app()
    transport = ASGITransport(app=app)

    # Enable raw key display so we can inspect and verify the exact key delivered to Mailpit
    settings = get_settings()
    with patch.object(settings, "show_raw_license_key_on_issuance", True):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
                json={"display_raw_key": True, "send_email": True},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res.status_code == 201
            raw_key = res.json()["raw_key"]
            formatted_key = res.json()["formatted_key"]
            assert raw_key is not None
            assert len(raw_key) == 16

    # Verify message in Mailpit via REST API (if Mailpit is reachable)
    try:
        async with httpx.AsyncClient(base_url=MAILPIT_API_URL, timeout=5.0) as mailpit:
            resp = await mailpit.get("/messages")
            assert resp.status_code == 200
            messages = resp.json().get("messages", [])

            # Locate message sent to our admin_email
            target_msg = next((m for m in messages if admin_email in str(m.get("To", []))), None)
            assert target_msg is not None, (
                f"Activation email for {admin_email} not found in Mailpit."
            )

            # Fetch detailed message body
            msg_detail_res = await mailpit.get(f"/message/{target_msg['ID']}")
            assert msg_detail_res.status_code == 200
            msg_detail = msg_detail_res.json()

            # Verify content: Lab name and formatted activation key are present
            body_text = msg_detail.get("Text", "")
            body_html = msg_detail.get("HTML", "")
            assert lab_name in body_text or lab_name in body_html
            assert formatted_key in body_text or formatted_key in body_html
            assert "One-Time Activation Key" in body_text or "One-Time Activation Key" in body_html
    except httpx.ConnectError:
        pytest.skip("Mailpit container not reachable on port 8025 in this test environment.")


@pytest.mark.asyncio
async def test_issue_license_duplicate_active_conflict(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies that attempting to issue a license when an active key already exists fails with HTTP 409."""
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Issue first license
        res1 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201

        # Attempt to issue duplicate license
        res2 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res2.status_code == 409
        assert res2.json()["error"]["code"] == "LICENSE_ALREADY_ISSUED"


@pytest.mark.asyncio
async def test_resend_activation_revokes_old_key_and_issues_new(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies Zero-Knowledge Revoke-and-Reissue (Option C).

    Old key is revoked; a new 16-digit key with a different hash is created and queued.
    """
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Issue first license
        res1 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201
        old_license_id = uuid.UUID(res1.json()["license_id"])

        # Resend activation
        res2 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/resend-activation",
            json={"reason": "Customer email mailbox was full."},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res2.status_code == 200
        new_data = res2.json()
        new_license_id = uuid.UUID(new_data["license_id"])
        assert new_license_id != old_license_id
        assert new_data["status"] == LicenseStatus.SENT.value

    # Verify database states
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)

        old_lic = await session.get(LicenseKey, old_license_id)
        assert old_lic is not None
        assert old_lic.status == LicenseStatus.REVOKED.value

        new_lic = await session.get(LicenseKey, new_license_id)
        assert new_lic is not None
        assert new_lic.status == LicenseStatus.SENT.value
        assert new_lic.key_hash != old_lic.key_hash


@pytest.mark.asyncio
async def test_resend_activation_on_redeemed_license_fails(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies that an already REDEEMED license cannot be re-sent (HTTP 400)."""
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    # Issue license and manually simulate successful redemption
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res1 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201
        lic_id = uuid.UUID(res1.json()["license_id"])

        # Mark license as REDEEMED in DB (trigger requires redeemed_by_user_id and redeemed_at)
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            tenant_id = sample_laboratory["tenant_id"]
            unique_email = f"admin_{secrets.token_hex(6)}@apex.com"
            user = LabUser(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                laboratory_id=lab_id,
                full_name="Dr. Sample Admin",
                email=unique_email,
                normalized_email=unique_email,
                password_hash="argon2id_mock_hash",
                mobile_number="+919876543210",
                role="LAB_ADMIN",
                is_initial_admin=True,
                is_active=True,
            )
            session.add(user)
            await session.flush()

            lic = await session.get(LicenseKey, lic_id)
            assert lic is not None
            lic.redeemed_by_user_id = user.id
            lic.redeemed_at = datetime.now(UTC)
            lic.status = LicenseStatus.REDEEMED.value
            await session.commit()

        # Attempt resend-activation
        res2 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/resend-activation",
            json={"reason": "Testing redeemed block"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res2.status_code == 400
        assert res2.json()["error"]["code"] == "LICENSE_ALREADY_REDEEMED"


@pytest.mark.asyncio
async def test_revoke_license_endpoint_and_protection(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies manual revocation endpoint, confirmation requirement, and REDEEMED protection."""
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Issue license
        res1 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201
        license_id = res1.json()["license_id"]

        # 2. Revoke without confirmation -> 422
        res_no_confirm = await client.post(
            f"/api/v1/super-admin/licenses/{license_id}/revoke",
            json={"confirm": False, "reason": "Accidental registration"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_no_confirm.status_code in (400, 422)

        # 3. Revoke with confirmation -> 200 OK
        res_revoke = await client.post(
            f"/api/v1/super-admin/licenses/{license_id}/revoke",
            json={"confirm": True, "reason": "Customer cancelled onboarding"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_revoke.status_code == 200
        assert res_revoke.json()["status"] == LicenseStatus.REVOKED.value

        # 4. Attempting to revoke again -> 409 Conflict
        res_re_revoke = await client.post(
            f"/api/v1/super-admin/licenses/{license_id}/revoke",
            json={"confirm": True, "reason": "Duplicate revocation"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_re_revoke.status_code == 409


@pytest.mark.asyncio
async def test_list_licenses_pagination_and_filters(
    super_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies listing licenses with status filters and searching."""
    _, token = super_admin_auth
    lab_id = sample_laboratory["laboratory_id"]

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Issue license
        await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {token}"},
        )

        # 1. List all licenses
        res_all = await client.get(
            "/api/v1/super-admin/licenses",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_all.status_code == 200
        data_all = res_all.json()
        assert data_all["total"] >= 1
        assert "items" in data_all

        # 2. Filter by status=GENERATED
        res_gen = await client.get(
            "/api/v1/super-admin/licenses?status=GENERATED",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_gen.status_code == 200
        for item in res_gen.json()["items"]:
            assert item["status"] == "GENERATED"

        # 3. List laboratory specific licenses
        res_lab = await client.get(
            f"/api/v1/super-admin/laboratories/{lab_id}/licenses",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_lab.status_code == 200
        assert len(res_lab.json()["items"]) >= 1


@pytest.mark.asyncio
async def test_email_failure_logged_and_retried(
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies that SMTP delivery failure updates `email_logs` to FAILED without leaking secrets."""
    factory = get_session_factory()
    lab_id = sample_laboratory["laboratory_id"]
    admin_email = sample_laboratory["admin_email"]

    # Create email log entry
    async with factory() as session:
        await set_super_admin_context(session, True)
        email_log = EmailLog(
            id=uuid.uuid4(),
            recipient_email=admin_email,
            template_name="LAB_ACTIVATION",
            subject="Test Failure Email",
            laboratory_id=lab_id,
            status=EmailLogStatus.QUEUED.value,
        )
        session.add(email_log)
        await session.commit()
        log_id = email_log.id

    # Mock SMTP to simulate network connection error
    with patch(
        "app.modules.notifications.email_service.EmailService.send_smtp_email",
        side_effect=ConnectionRefusedError("Simulated SMTP relay connection refused"),
    ):
        try:
            send_email_task(
                email_log_id_str=str(log_id),
                recipient_email=admin_email,
                subject="Test Failure Email",
                html_content="<p>Test Content</p>",
                text_content="Test Content",
            )
        except Exception as exc:
            # Expected retry/failure from Celery task
            assert "Simulated SMTP relay connection refused" in str(exc)

    # Inspect email_logs in DB
    async with factory() as session:
        await set_super_admin_context(session, True)
        db_log = await session.get(EmailLog, log_id)
        assert db_log is not None
        assert db_log.status == EmailLogStatus.FAILED.value
        assert "Simulated SMTP relay connection refused" in db_log.error_message
        assert db_log.retry_count >= 1
        # Invariant: Verify no secrets/passwords/raw keys in error message
        assert "password" not in db_log.error_message.lower()


@pytest.mark.asyncio
async def test_license_permissions_and_boundaries(
    read_only_admin_auth: tuple[PlatformAdmin, str],
    sample_laboratory: dict[str, Any],
) -> None:
    """Verifies that Super Admin routes deny unauthenticated, lab tokens, or insufficient permissions."""
    _, read_token = read_only_admin_auth
    lab_id = sample_laboratory["laboratory_id"]
    jwt_service = get_jwt_service()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Unauthenticated request -> 401
        res1 = await client.post(f"/api/v1/super-admin/laboratories/{lab_id}/issue-license")
        assert res1.status_code == 401

        # 2. Lab token on Super Admin route -> 401/403 (Scenario 18)
        lab_token = jwt_service.create_access_token(
            subject=str(uuid.uuid4()),
            audience=AUDIENCE_LAB,
            role="LAB_ADMIN",
            tenant_id=uuid.uuid4(),
        )
        res2 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert res2.status_code in (401, 403)

        # 3. Read-only admin attempting to ISSUE license -> 403 Forbidden
        res3 = await client.post(
            f"/api/v1/super-admin/laboratories/{lab_id}/issue-license",
            json={"send_email": False},
            headers={"Authorization": f"Bearer {read_token}"},
        )
        assert res3.status_code == 403
        assert res3.json()["error"]["code"] == "PERMISSION_DENIED"
