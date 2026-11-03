"""Acceptance & Integration Tests for Level L1.8 — Subscription and Payment Management.

Covers:
- Scenario 14: Payment recorded (full/partial), ledger updated, derived status computed,
  receipt stored in private object storage, email dispatched, unique payment reference enforced.
- Payment verification workflow (PENDING -> PAID).
- Scenario 15: Subscription renewed (active vs expired branches), date arithmetic,
  tenant identity and data preserved, gatekeeper cache evicted, credit terms override audited.
- Strict non-cascading delete enforcement on financial ledger (ondelete="RESTRICT").
- Listing with multi-criteria filtering, event history timeline, and CSV export.
"""

import csv
import io
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security.jwt import AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.celery.app import celery_app
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.main import create_app
from app.modules.common.enums import (
    LaboratoryStatus,
    PaymentMethod,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.platform.models import AuditLog, PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)


@pytest.fixture(autouse=True)
async def cleanup_redis_and_celery() -> None:
    """Configures eager Celery execution and flushes test Redis instances."""
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True

    for db_num in (0, 3, 4):
        client = get_redis_client(db=db_num)
        await client.flushdb()

    yield

    for db_num in (0, 3, 4):
        client = get_redis_client(db=db_num)
        await client.flushdb()


@pytest.fixture
async def subscription_test_fixture() -> dict[str, Any]:
    """Sets up an initial testing laboratory with subscription commitments and super admin credentials."""
    factory = get_session_factory()
    hasher = PasswordService()
    jwt_service = get_jwt_service()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Platform Role & Super Admin
        role = (
            await session.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN"))
        ).scalar_one_or_none()
        if not role:
            role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                permissions=["*"],
                is_system=True,
            )
            session.add(role)
            await session.flush()

        admin = (
            (
                await session.execute(
                    select(PlatformAdmin).where(PlatformAdmin.role_id == role.id).limit(1)
                )
            )
            .scalars()
            .first()
        )
        if not admin:
            admin = PlatformAdmin(
                id=uuid.uuid4(),
                role_id=role.id,
                full_name="Master Platform Admin",
                email=f"admin_{secrets.token_hex(4)}@imperium.local",
                password_hash=hasher.hash("SuperPass2026!Valid#"),
            )
            session.add(admin)
            await session.flush()

        super_token = jwt_service.create_access_token(
            subject=str(admin.id),
            audience=AUDIENCE_SUPER_ADMIN,
            role="SUPER_ADMIN",
            user_type="PLATFORM_ADMIN",
        )

        # 2. Lookups
        lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
        plan = (await session.execute(select(SubscriptionPlan).limit(1))).scalars().first()
        dur_12 = (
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
        dur_1 = (
            (
                await session.execute(
                    select(SubscriptionDurationOption)
                    .where(SubscriptionDurationOption.months == 1)
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )

        # 3. Laboratory
        lab_id = uuid.uuid4()
        lab = Laboratory(
            id=lab_id,
            name=f"Zenith Labs {secrets.token_hex(3).upper()}",
            legal_name=f"Zenith Testing Laboratories Pvt Ltd {secrets.token_hex(3).upper()}",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=f"admin_{secrets.token_hex(4)}@zenithlabs.in",
            gst_number="29ABCDE1234F1Z5",
            pan_number="ABCDE1234F",
            address_line1="Phase 2 Tech Park",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        # 4. Tenant
        tenant_id = uuid.uuid4()
        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"zenith-{secrets.token_hex(4)}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        # 5. Lab Contact
        contact = LabContact(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Zenith Director",
            email=lab.official_email,
            phone="+919876543210",
            is_primary=True,
        )
        session.add(contact)

        # 6. Lab User (Lab Admin)
        user = LabUser(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Dr. Zenith Director",
            email=lab.official_email,
            normalized_email=lab.official_email.strip().lower(),
            password_hash=hasher.hash("InitialPass123!"),
            mobile_number="+919876543210",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
        )
        session.add(user)

        # 7. Subscription (ACTIVE initially)
        now = datetime.now(UTC)
        sub_id = uuid.uuid4()
        subscription = Subscription(
            id=sub_id,
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            plan_id=plan.id,
            duration_option_id=dur_12.id,
            status=SubscriptionStatus.ACTIVE.value,
            start_date=now - timedelta(days=30),
            end_date=now + timedelta(days=335),
            activation_deadline=now + timedelta(days=14),
            internal_notes="Seeded test customer subscription",
        )
        session.add(subscription)

        # 8. Initial Billing Transaction (Billed obligation, unpaid initially)
        init_tx = SubscriptionTransaction(
            id=uuid.uuid4(),
            subscription_id=sub_id,
            laboratory_id=lab_id,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            amount=Decimal("10000.00"),
            tax_amount=Decimal("1800.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("11800.00"),
            currency="INR",
            payment_status=PaymentStatus.PENDING.value,
            payment_method=PaymentMethod.BANK_TRANSFER.value,
            payment_reference=f"UTR-{secrets.token_hex(4).upper()}",
            recorded_by_admin_id=admin.id,
        )
        session.add(init_tx)

        await session.commit()

        return {
            "admin": admin,
            "super_token": super_token,
            "laboratory": lab,
            "tenant": tenant,
            "subscription": subscription,
            "initial_tx": init_tx,
            "plan": plan,
            "duration_12": dur_12,
            "duration_1": dur_1,
        }


# ==============================================================================
# Acceptance Scenario 14: Payment Recorded & Verification
# ==============================================================================
@pytest.mark.asyncio
async def test_scenario_14_payment_recorded_updates_ledger_and_receipt(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Acceptance Scenario 14: Super Admin records payment.

    Verifies:
    1. Transaction added to ledger.
    2. Derived payment status transitions from Unpaid to Paid.
    3. Official receipt uploaded to private storage and downloadable by Super Admin.
    4. Payment confirmation email queued and logged in email_logs.
    5. Unique payment reference enforced.
    """
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    super_token = fixture["super_token"]
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # 1. Record full settlement payment
        unique_ref = f"UTR-{secrets.token_hex(5).upper()}"
        pay_payload = {
            "transaction_type": "PARTIAL_PAYMENT",
            "amount": "10000.00",
            "tax_amount": "1800.00",
            "discount_amount": "0.00",
            "currency": "INR",
            "payment_method": "BANK_TRANSFER",
            "payment_reference": unique_ref,
            "payment_status": "PAID",
            "notes": "Settlement of onboarding invoice",
            "send_receipt_email": True,
        }

        resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/payments",
            headers=headers,
            json=pay_payload,
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["transaction_type"] == "PARTIAL_PAYMENT"
        assert Decimal(str(data["total_amount"])) == Decimal("11800.00")
        assert data["derived_payment_status"] == "Paid"
        assert Decimal(str(data["balance_due"])) == Decimal("0.00")
        assert data["payment_reference"] == unique_ref
        assert data["receipt_object_key"] is not None

        tx_id = data["transaction_id"]

        # 2. Download Official Receipt via Super Admin endpoint
        receipt_resp = await ac.get(
            f"/api/v1/super-admin/payments/{tx_id}/receipt",
            headers=headers,
        )
        assert receipt_resp.status_code == 200
        assert "text/html" in receipt_resp.headers["content-type"]
        receipt_html = receipt_resp.text
        assert fixture["laboratory"].name in receipt_html
        assert "11800.00" in receipt_html
        assert unique_ref in receipt_html
        assert "IMPERIUM LIMS" in receipt_html

        # 3. Verify confirmation email was recorded in email_logs
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            email_res = await session.execute(
                select(EmailLog).where(
                    EmailLog.recipient_email == fixture["laboratory"].official_email,
                    EmailLog.template_name == "PAYMENT_CONFIRMATION",
                )
            )
            email_log = email_res.scalars().first()
            assert email_log is not None
            assert email_log.status in ("SENT", "QUEUED")

        # 4. Enforce Unique Payment Reference Rule
        dup_payload = {
            "transaction_type": "PARTIAL_PAYMENT",
            "amount": "100.00",
            "payment_reference": unique_ref,  # Same reference
            "payment_status": "PAID",
        }
        dup_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/payments",
            headers=headers,
            json=dup_payload,
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["error"]["code"] == "PAYMENT_REFERENCE_EXISTS"


@pytest.mark.asyncio
async def test_payment_manual_verification_step(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Verifies two-stage payment verification: PENDING -> verified PAID."""
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    super_token = fixture["super_token"]
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # Step 1: Record pending cheque payment
        cheque_ref = f"CHQ-{secrets.token_hex(3).upper()}"
        record_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/payments",
            headers=headers,
            json={
                "transaction_type": "PARTIAL_PAYMENT",
                "amount": "5000.00",
                "payment_method": "CHEQUE",
                "payment_reference": cheque_ref,
                "payment_status": "PENDING",
                "notes": "Cheque received; awaiting clearance",
            },
        )
        assert record_resp.status_code == 201
        tx_id = record_resp.json()["transaction_id"]
        assert record_resp.json()["payment_status"] == "PENDING"

        # Step 2: Manually verify payment upon clearance
        cleared_ref = f"{cheque_ref}-CLEARED"
        verify_resp = await ac.post(
            f"/api/v1/super-admin/payments/{tx_id}/verify",
            headers=headers,
            json={
                "payment_reference": cleared_ref,
                "notes": "Cheque cleared in HDFC Account",
                "send_receipt_email": True,
            },
        )
        assert verify_resp.status_code == 200
        verify_data = verify_resp.json()
        assert verify_data["payment_status"] == "PAID"
        assert verify_data["payment_reference"] == cleared_ref

        # Check audit trail
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            audit_res = await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "PAYMENT_VERIFIED",
                    AuditLog.entity_id == str(tx_id),
                )
            )
            audit = audit_res.scalar_one_or_none()
            assert audit is not None


# ==============================================================================
# Acceptance Scenario 15: Subscription Renewal
# ==============================================================================
@pytest.mark.asyncio
async def test_scenario_15_renew_active_subscription_extends_dates(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Acceptance Scenario 15 (Active branch): Renewing an active subscription extends end_date from current end_date."""
    fixture = subscription_test_fixture
    sub = fixture["subscription"]
    super_token = fixture["super_token"]
    dur_12 = fixture["duration_12"]
    app = create_app()

    # Pre-populate Redis gatekeeper cache to test eviction
    redis_client = get_redis_client(db=0)
    cache_key = f"tenant:state:{str(fixture['tenant'].id)}"
    await redis_client.set(cache_key, "stale_cached_state", ex=60)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # Clear initial transaction by recording payment so subscription has 0 balance
        await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub.id}/payments",
            headers=headers,
            json={
                "transaction_type": "PARTIAL_PAYMENT",
                "amount": "11800.00",
                "payment_status": "PAID",
                "payment_method": "UPI",
            },
        )

        old_start_date = sub.start_date
        old_end_date = sub.end_date

        # Renew with 12 months commitment
        renew_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub.id}/renew",
            headers=headers,
            json={
                "duration_option_id": str(dur_12.id),
                "send_renewal_email": True,
            },
        )
        assert renew_resp.status_code == 200, renew_resp.text
        data = renew_resp.json()
        assert data["status"] == "ACTIVE"
        assert data["was_reactivated"] is False

        # End date extended by 12 months from old_end_date
        parsed_new_end = datetime.fromisoformat(data["end_date"])
        assert parsed_new_end.year == old_end_date.year + 1
        assert parsed_new_end.month == old_end_date.month

        # Start date unchanged
        parsed_new_start = datetime.fromisoformat(data["start_date"])
        assert parsed_new_start.isoformat() == old_start_date.isoformat()

        # Gatekeeper cache evicted
        cached = await redis_client.get(cache_key)
        assert cached is None

        # Verify SubscriptionEvent recorded
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            event_res = await session.execute(
                select(SubscriptionEvent).where(
                    SubscriptionEvent.subscription_id == sub.id,
                    SubscriptionEvent.event_type == SubscriptionEventType.RENEWED.value,
                )
            )
            event = event_res.scalar_one_or_none()
            assert event is not None
            assert event.metadata_["was_reactivated"] is False


@pytest.mark.asyncio
async def test_scenario_15_renew_expired_subscription_reactivates_same_tenant(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Acceptance Scenario 15 (Expired branch): Renewing expired subscription resets dates and reactivates existing tenant."""
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    tenant_id = fixture["tenant"].id
    lab_id = fixture["laboratory"].id
    super_token = fixture["super_token"]
    dur_1 = fixture["duration_1"]
    app = create_app()

    factory = get_session_factory()
    past_date = datetime.now(UTC) - timedelta(days=60)

    # Force subscription to EXPIRED and tenant to inactive
    async with factory() as session:
        await set_super_admin_context(session, True)
        db_sub = await session.get(Subscription, sub_id)
        db_sub.status = SubscriptionStatus.EXPIRED.value
        db_sub.end_date = past_date

        db_tenant = await session.get(Tenant, tenant_id)
        db_tenant.is_active = False
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # Clear outstanding balance so renewal is allowed
        await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/payments",
            headers=headers,
            json={
                "transaction_type": "PARTIAL_PAYMENT",
                "amount": "11800.00",
                "payment_status": "PAID",
                "payment_method": "BANK_TRANSFER",
            },
        )

        effective_time = datetime.now(UTC)
        renew_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/renew",
            headers=headers,
            json={
                "duration_option_id": str(dur_1.id),
                "effective_date": effective_time.isoformat(),
                "send_renewal_email": True,
            },
        )
        assert renew_resp.status_code == 200, renew_resp.text
        data = renew_resp.json()
        assert data["status"] == "ACTIVE"
        assert data["was_reactivated"] is True

        # New start date = effective_date
        parsed_new_start = datetime.fromisoformat(data["start_date"])
        assert abs((parsed_new_start - effective_time).total_seconds()) < 5

        # Verify Tenant and Laboratory are REACTIVATED in Database
        async with factory() as session:
            await set_super_admin_context(session, True)
            refreshed_tenant = await session.get(Tenant, tenant_id)
            assert refreshed_tenant.is_active is True

            refreshed_lab = await session.get(Laboratory, lab_id)
            assert refreshed_lab.status == LaboratoryStatus.ACTIVE.value

            # Prove users are preserved intact (no new key or wiped user accounts)
            user_count = (
                (await session.execute(select(LabUser).where(LabUser.laboratory_id == lab_id)))
                .scalars()
                .all()
            )
            assert len(user_count) >= 1


# ==============================================================================
# Credit Terms Override Workflow
# ==============================================================================
@pytest.mark.asyncio
async def test_renewal_enforces_payment_or_audited_credit_override(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Verifies that renewal without payment is rejected unless audited credit override is authorized."""
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    super_token = fixture["super_token"]
    dur_1 = fixture["duration_1"]
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # 1. Attempt renewal with unpaid balance and no credit override -> HTTP 400
        fail_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/renew",
            headers=headers,
            json={
                "duration_option_id": str(dur_1.id),
            },
        )
        assert fail_resp.status_code == 400
        assert fail_resp.json()["error"]["code"] == "PAYMENT_VERIFICATION_REQUIRED"

        # 2. Attempt renewal with audited credit terms override -> HTTP 200 Success
        credit_payload = {
            "duration_option_id": str(dur_1.id),
            "credit_override": {
                "allow_credit_override": True,
                "credit_validity_days": 30,
                "justification": "Approved credit terms by Chief Financial Officer",
                "approved_by": "CFO Rajesh Sharma",
            },
        }
        ok_resp = await ac.post(
            f"/api/v1/super-admin/subscriptions/{sub_id}/renew",
            headers=headers,
            json=credit_payload,
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == "ACTIVE"

        # 3. Verify special audit log RENEWAL_CREDIT_OVERRIDE persisted
        factory = get_session_factory()
        async with factory() as session:
            await set_super_admin_context(session, True)
            audit_res = await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RENEWAL_CREDIT_OVERRIDE",
                    AuditLog.entity_id == str(sub_id),
                )
            )
            audit = audit_res.scalar_one_or_none()
            assert audit is not None
            assert audit.details["approved_by"] == "CFO Rajesh Sharma"
            assert audit.details["credit_validity_days"] == 30


# ==============================================================================
# Non-Cascading Delete / Immutability Constraint Verification
# ==============================================================================
@pytest.mark.asyncio
async def test_payments_ledger_prevents_cascading_deletes(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Proves PostgreSQL RESTRICT constraints permanently prevent deleting laboratories or subscriptions with payments."""
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    lab_id = fixture["laboratory"].id
    factory = get_session_factory()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # Attempt to delete subscription directly
        sub = await session.get(Subscription, sub_id)
        await session.delete(sub)

        with pytest.raises(IntegrityError):
            await session.commit()

        await session.rollback()

        # Attempt to delete laboratory directly
        lab = await session.get(Laboratory, lab_id)
        await session.delete(lab)

        with pytest.raises(IntegrityError):
            await session.commit()


# ==============================================================================
# Listing, Detail Timeline & CSV Export Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_list_subscriptions_detail_and_csv_export(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Verifies listing subscriptions, loading full event detail timeline, and CSV export."""
    fixture = subscription_test_fixture
    sub_id = fixture["subscription"].id
    super_token = fixture["super_token"]
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # 1. List Subscriptions
        list_resp = await ac.get(
            "/api/v1/super-admin/subscriptions?page=1&page_size=10",
            headers=headers,
        )
        assert list_resp.status_code == 200
        list_data = list_resp.json()
        assert list_data["total"] >= 1
        found = next((item for item in list_data["items"] if item["id"] == str(sub_id)), None)
        assert found is not None
        assert "derived_payment_status" in found

        # 2. Get Subscription Detail with Events & Ledger
        detail_resp = await ac.get(
            f"/api/v1/super-admin/subscriptions/{sub_id}",
            headers=headers,
        )
        assert detail_resp.status_code == 200
        detail_data = detail_resp.json()
        assert detail_data["laboratory_name"] == fixture["laboratory"].name
        assert len(detail_data["transactions"]) >= 1
        assert "events" in detail_data

        # 3. List Payments
        pay_list_resp = await ac.get(
            "/api/v1/super-admin/payments?page=1&page_size=10",
            headers=headers,
        )
        assert pay_list_resp.status_code == 200
        pay_data = pay_list_resp.json()
        assert pay_data["total"] >= 1

        # 4. CSV Export
        csv_resp = await ac.get(
            "/api/v1/super-admin/payments?export_format=csv",
            headers=headers,
        )
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert (
            'attachment; filename="payments_export.csv"' in csv_resp.headers["content-disposition"]
        )

        reader = csv.reader(io.StringIO(csv_resp.text))
        rows = list(reader)
        assert len(rows) >= 2  # Header + at least one row
        assert "Transaction ID" in rows[0]
        assert "Total Amount" in rows[0]
