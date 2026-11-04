"""Comprehensive Acceptance and Invariant Tests for Subscription Lifecycle Automation (Level L1.10).

Proves:
1. Day 30 simulation: 30-day renewal reminder dispatched; running twice produces zero duplicates.
2. Day 7 simulation: 7-day renewal reminder dispatched; running twice produces zero duplicates.
3. Day 0 and Day +1 simulation:
   - Expiry enforced: status becomes EXPIRED.
   - SubscriptionEvent(event_type=EXPIRED, actor_type=SYSTEM) appended.
   - Gatekeeper Redis cache evicted immediately -> GET /api/v1/lab/me blocked with 403 SUBSCRIPTION_EXPIRED.
   - Expiry notification email queued and logged.
   - Running the job twice on Day +1 produces ZERO duplicate events or emails.
4. Unredeemed single-use license activation deadline expiry and reminder automation.
5. Invariant: Operational tenant background tasks decorated with @require_active_tenant_task are refused
   for expired/suspended tenants, while scheduled expiry notifications continue to run without impediment.
6. Job Observability: Structured telemetry, health summaries, and Super Admin jobs view endpoint.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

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
    SubscriptionEventType,
    SubscriptionStatus,
)
from app.modules.laboratories.dependencies import (
    BlockedTenantTaskError,
    require_active_tenant_task,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.licenses.crypto import compute_license_key_hash
from app.modules.licenses.lifecycle_service import get_license_lifecycle_service
from app.modules.licenses.models import EmailLog, LicenseKey
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.lifecycle_service import get_subscription_lifecycle_service
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
)

SUPER_ADMIN_PASSWORD = "SuperPass2026!Secure#"
LAB_ADMIN_PASSWORD = "LabAdminPass2026#Valid!"


@pytest.fixture(autouse=True)
async def cleanup_redis_and_celery() -> None:
    """Flushes Redis databases and configures eager Celery execution."""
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
async def active_subscription_harness() -> dict[str, Any]:
    """Provisions a Super Admin, Laboratory, active Tenant, LabUser, and active Subscription."""
    factory = get_session_factory()
    jwt_service = get_jwt_service()
    hasher = PasswordService()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Super Admin Role & Admin
        super_role = (
            (await session.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN")))
            .scalars()
            .first()
        )
        if not super_role:
            super_role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                description="Platform Super Administrator",
                permissions=["*"],
                is_system=True,
            )
            session.add(super_role)
            await session.flush()

        super_admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=super_role.id,
            full_name="Platform Lifecycle Admin",
            email=f"superadmin_{secrets.token_hex(4)}@imperium.local",
            password_hash=hasher.hash(SUPER_ADMIN_PASSWORD),
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(super_admin)
        await session.flush()

        super_token = jwt_service.create_access_token(
            subject=str(super_admin.id),
            role=super_role.name,
            audience="imperium:super-admin",
            additional_claims={"permissions": ["*"]},
        )

        # 2. Lookups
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

        # 3. Laboratory & Tenant
        lab_id = uuid.uuid4()
        tenant_id = uuid.uuid4()
        official_email = f"director_{secrets.token_hex(4)}@medicallabs.in"

        lab = Laboratory(
            id=lab_id,
            name=f"Apex Molecular {secrets.token_hex(3).upper()}",
            legal_name="Apex Molecular Diagnostics Ltd",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=official_email,
            address_line1="400 Biopark Corridor",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            country="IN",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"tenant-{lab_id.hex[:12]}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        contact = LabContact(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            full_name="Director Sharma",
            email=official_email,
            phone="+919876543210",
            designation="Managing Director",
            is_primary=True,
        )
        session.add(contact)
        await session.flush()

        # 4. Lab Admin User
        user_id = uuid.uuid4()
        lab_user = LabUser(
            id=user_id,
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            full_name="Director Sharma",
            email=official_email,
            normalized_email=official_email.lower(),
            password_hash=hasher.hash(LAB_ADMIN_PASSWORD),
            mobile_number="+919876543210",
            is_active=True,
            is_initial_admin=True,
        )
        session.add(lab_user)

        # 5. Active Subscription with base dates
        # Start date: 335 days ago; End date: exactly 30 days from now
        base_now = datetime.now(UTC).replace(microsecond=0)
        start_date = base_now - timedelta(days=335)
        end_date = base_now + timedelta(days=30)

        sub = Subscription(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            plan_id=plan.id,
            duration_option_id=dur_opt.id,
            status=SubscriptionStatus.ACTIVE.value,
            start_date=start_date,
            end_date=end_date,
            activation_deadline=base_now + timedelta(days=60),
            is_trial=False,
            auto_renew=False,
        )
        session.add(sub)
        await session.flush()

        # 6. License Key
        raw_key = "".join(secrets.choice("0123456789") for _ in range(16))
        license_key = LicenseKey(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            subscription_id=sub.id,
            registered_email=official_email,
            normalized_email=official_email.lower(),
            key_hash=compute_license_key_hash(raw_key),
            status=LicenseStatus.REDEEMED.value,
            issued_at=start_date,
            expires_at=start_date + timedelta(days=30),
            redeemed_at=start_date,
            redeemed_by_user_id=user_id,
        )
        session.add(license_key)
        await session.commit()

        # Lab user access token
        lab_token = jwt_service.create_access_token(
            subject=str(user_id),
            role="LAB_ADMIN",
            audience="imperium:lab",
            additional_claims={
                "tenant_id": str(tenant_id),
                "laboratory_id": str(lab_id),
            },
        )

        return {
            "super_token": super_token,
            "lab_token": lab_token,
            "laboratory_id": lab_id,
            "tenant_id": tenant_id,
            "subscription_id": sub.id,
            "plan_name": plan.name,
            "official_email": official_email,
            "base_now": base_now,
            "start_date": start_date,
            "end_date": end_date,
        }


# ==============================================================================
# 1. Day 30 and Day 7 Renewal Reminder Simulations & Idempotency
# ==============================================================================


@pytest.mark.asyncio
async def test_day_30_renewal_reminder_simulation_and_idempotency(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies that on Day 30 before expiry, a 30-day renewal reminder email is queued.

    Running the job twice produces ZERO duplicate emails.
    """
    fixture = active_subscription_harness
    lab_id = fixture["laboratory_id"]
    base_now = fixture["base_now"]
    factory = get_session_factory()
    service = get_subscription_lifecycle_service()

    # Day 30 simulated clock: base_now (when end_date == base_now + 30 days)
    async with factory() as session:
        result_first = await service.send_renewal_reminders(session, clock=base_now)

    assert result_first["status"] == "SUCCESS"
    assert len(result_first["reminders_30d_queued"]) >= 1

    # Inspect DB: verify exactly 1 EmailLog record for 30-day reminder
    async with factory() as session:
        await set_super_admin_context(session, True)
        emails = (
            (
                await session.execute(
                    select(EmailLog).where(
                        EmailLog.laboratory_id == lab_id,
                        EmailLog.template_name == "RENEWAL_REMINDER_30D",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(emails) == 1
        email_log_id = str(emails[0].id)
        assert email_log_id in result_first["reminders_30d_queued"]
        assert emails[0].recipient_email == fixture["official_email"]
        assert "30 Days Remaining" in emails[0].subject

    # IDEMPOTENCY TEST: Running the job a second time on Day 30 must send ZERO duplicate emails
    async with factory() as session:
        result_second = await service.send_renewal_reminders(session, clock=base_now)

    assert email_log_id not in result_second["reminders_30d_queued"]

    # Assert total EmailLog records in DB remains strictly 1
    async with factory() as session:
        await set_super_admin_context(session, True)
        count_30d = (
            await session.execute(
                select(func.count(EmailLog.id)).where(
                    EmailLog.laboratory_id == lab_id,
                    EmailLog.template_name == "RENEWAL_REMINDER_30D",
                )
            )
        ).scalar()
        assert count_30d == 1


@pytest.mark.asyncio
async def test_day_7_renewal_reminder_simulation_and_idempotency(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies that on Day 7 before expiry, a 7-day renewal reminder email is queued.

    Running the job twice produces ZERO duplicate emails.
    """
    fixture = active_subscription_harness
    lab_id = fixture["laboratory_id"]
    end_date = fixture["end_date"]
    factory = get_session_factory()
    service = get_subscription_lifecycle_service()

    # Day 7 simulated clock: exactly 7 days before end_date
    day_7_clock = end_date - timedelta(days=7)

    async with factory() as session:
        result_first = await service.send_renewal_reminders(session, clock=day_7_clock)

    assert result_first["status"] == "SUCCESS"
    assert len(result_first["reminders_7d_queued"]) >= 1

    # Inspect DB: verify exactly 1 EmailLog record for 7-day reminder
    async with factory() as session:
        await set_super_admin_context(session, True)
        emails = (
            (
                await session.execute(
                    select(EmailLog).where(
                        EmailLog.laboratory_id == lab_id,
                        EmailLog.template_name == "RENEWAL_REMINDER_7D",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(emails) == 1
        email_log_id = str(emails[0].id)
        assert email_log_id in result_first["reminders_7d_queued"]
        assert "7 Days Remaining" in emails[0].subject

    # IDEMPOTENCY TEST: Running the job a second time on Day 7 must send ZERO duplicate emails
    async with factory() as session:
        result_second = await service.send_renewal_reminders(session, clock=day_7_clock)

    assert email_log_id not in result_second["reminders_7d_queued"]

    async with factory() as session:
        await set_super_admin_context(session, True)
        count_7d = (
            await session.execute(
                select(func.count(EmailLog.id)).where(
                    EmailLog.laboratory_id == lab_id,
                    EmailLog.template_name == "RENEWAL_REMINDER_7D",
                )
            )
        ).scalar()
        assert count_7d == 1


# ==============================================================================
# 2. Day 0 and Day +1 Expiry Enforcement & Gatekeeper Invalidation
# ==============================================================================


@pytest.mark.asyncio
async def test_day_0_and_day_plus_1_subscription_expiry_enforcement(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies that when the subscription end date arrives:

    1. Subscription status transitions from ACTIVE to EXPIRED.
    2. Exactly ONE SubscriptionEvent(event_type=EXPIRED, actor_type=SYSTEM) is appended.
    3. Redis gatekeeper cache is invalidated.
    4. Operational API access is blocked with HTTP 403 SUBSCRIPTION_EXPIRED.
    5. Expiry notification email is queued.
    6. IDEMPOTENCY: Running the job twice on Day +1 produces zero duplicate events or emails.
    """
    fixture = active_subscription_harness
    sub_id = fixture["subscription_id"]
    lab_id = fixture["laboratory_id"]
    end_date = fixture["end_date"]
    factory = get_session_factory()
    service = get_subscription_lifecycle_service()
    app = create_app()

    # Step A: Before expiry, operational endpoint /api/v1/lab/me succeeds with HTTP 200
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        active_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {fixture['lab_token']}"},
        )
        assert active_resp.status_code == 200
        assert active_resp.json()["subscription"]["is_active"] is True

    # Step B: Fast-forward clock to Day 0 (end_date + 10 seconds)
    day_0_clock = end_date + timedelta(seconds=10)

    async with factory() as session:
        result_day_0 = await service.check_subscription_expiries(session, clock=day_0_clock)

    assert result_day_0["status"] == "SUCCESS"
    assert str(sub_id) in result_day_0["expired_subscription_ids"]
    assert len(result_day_0["emails_queued"]) >= 1

    # Step C: Verify DB State after Day 0 run
    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Subscription status is EXPIRED
        sub = await session.get(Subscription, sub_id)
        assert sub is not None
        assert sub.status == SubscriptionStatus.EXPIRED.value

        # 2. SubscriptionEvent logged
        events = (
            (
                await session.execute(
                    select(SubscriptionEvent).where(
                        SubscriptionEvent.subscription_id == sub_id,
                        SubscriptionEvent.event_type == SubscriptionEventType.EXPIRED.value,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(events) == 1
        assert events[0].actor_type == "SYSTEM"
        assert events[0].previous_status == SubscriptionStatus.ACTIVE.value
        assert events[0].new_status == SubscriptionStatus.EXPIRED.value

        # 3. EmailLog record created
        emails = (
            (
                await session.execute(
                    select(EmailLog).where(
                        EmailLog.laboratory_id == lab_id,
                        EmailLog.template_name == "SUBSCRIPTION_EXPIRED",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(emails) == 1
        assert emails[0].recipient_email == fixture["official_email"]

    # Step D: Gatekeeper blocks operational API access immediately
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        blocked_resp = await client.get(
            "/api/v1/lab/me",
            headers={"Authorization": f"Bearer {fixture['lab_token']}"},
        )
        assert blocked_resp.status_code == 403
        error_body = blocked_resp.json()
        assert error_body["error"]["code"] == "SUBSCRIPTION_EXPIRED"

    # Step E: Day +1 IDEMPOTENCY TEST: Run again on Day +1 (end_date + 1 day)
    day_plus_1_clock = end_date + timedelta(days=1)
    async with factory() as session:
        result_day_plus_1 = await service.check_subscription_expiries(
            session, clock=day_plus_1_clock
        )

    # Must find our sub already expired and not in expired_subscription_ids
    assert str(sub_id) not in result_day_plus_1["expired_subscription_ids"]

    # Verify total events and email logs remain strictly 1 in DB
    async with factory() as session:
        await set_super_admin_context(session, True)

        total_events = (
            await session.execute(
                select(func.count(SubscriptionEvent.id)).where(
                    SubscriptionEvent.subscription_id == sub_id,
                    SubscriptionEvent.event_type == SubscriptionEventType.EXPIRED.value,
                )
            )
        ).scalar()
        assert total_events == 1

        total_emails = (
            await session.execute(
                select(func.count(EmailLog.id)).where(
                    EmailLog.laboratory_id == lab_id,
                    EmailLog.template_name == "SUBSCRIPTION_EXPIRED",
                )
            )
        ).scalar()
        assert total_emails == 1


# ==============================================================================
# 3. Unredeemed License Activation Deadline Expiry & Reminder Automation
# ==============================================================================


@pytest.mark.asyncio
async def test_unredeemed_license_deadline_expiry_and_reminders(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies that:

    1. Unredeemed single-use licenses approaching deadline receive reminder emails.
    2. Once deadline cutoff passes, status transitions to EXPIRED.
    3. Re-running the jobs produces zero duplicate emails or status modifications.
    """
    fixture = active_subscription_harness
    lab_id = fixture["laboratory_id"]
    tenant_id = fixture["tenant_id"]
    sub_id = fixture["subscription_id"]
    factory = get_session_factory()
    lic_service = get_license_lifecycle_service()

    base_time = datetime.now(UTC).replace(microsecond=0)
    deadline = base_time + timedelta(days=3)
    unredeemed_email = f"lead_{secrets.token_hex(4)}@medicallabs.in"
    raw_key = "".join(secrets.choice("0123456789") for _ in range(16))

    # Insert an unredeemed license key expiring in 3 days
    key_id = uuid.uuid4()
    async with factory() as session:
        await set_super_admin_context(session, True)
        unredeemed_key = LicenseKey(
            id=key_id,
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            subscription_id=sub_id,
            registered_email=unredeemed_email,
            normalized_email=unredeemed_email.lower(),
            key_hash=compute_license_key_hash(raw_key),
            status=LicenseStatus.SENT.value,
            issued_at=base_time - timedelta(days=27),
            expires_at=deadline,
        )
        session.add(unredeemed_key)
        await session.commit()

    # 1. Send activation deadline reminder on Day -3
    async with factory() as session:
        rem_res = await lic_service.send_activation_deadline_reminders(
            session, clock=base_time, days_ahead=3
        )

    assert rem_res["status"] == "SUCCESS"
    assert len(rem_res["reminders_queued"]) >= 1

    # Verify EmailLog record in DB for this recipient
    async with factory() as session:
        await set_super_admin_context(session, True)
        emails = (
            (
                await session.execute(
                    select(EmailLog).where(
                        EmailLog.recipient_email == unredeemed_email,
                        EmailLog.template_name == "ACTIVATION_DEADLINE_REMINDER",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(emails) == 1
        rem_email_id = str(emails[0].id)
        assert rem_email_id in rem_res["reminders_queued"]

    # Idempotency check: Running again produces 0 duplicate emails for this key
    async with factory() as session:
        rem_res_second = await lic_service.send_activation_deadline_reminders(
            session, clock=base_time, days_ahead=3
        )
    assert rem_email_id not in rem_res_second["reminders_queued"]

    # 2. Fast forward clock past activation deadline (deadline + 2 hours)
    past_deadline_clock = deadline + timedelta(hours=2)

    async with factory() as session:
        exp_res = await lic_service.check_license_activation_deadlines(
            session, clock=past_deadline_clock
        )

    assert exp_res["status"] == "SUCCESS"
    assert str(key_id) in exp_res["expired_license_ids"]

    # Verify status in DB is EXPIRED
    async with factory() as session:
        await set_super_admin_context(session, True)
        key_db = await session.get(LicenseKey, key_id)
        assert key_db is not None
        assert key_db.status == LicenseStatus.EXPIRED.value

    # Idempotency check: Running again finds 0 keys to expire
    async with factory() as session:
        exp_res_second = await lic_service.check_license_activation_deadlines(
            session, clock=past_deadline_clock
        )
    assert str(key_id) not in exp_res_second["expired_license_ids"]


# ==============================================================================
# 4. Operational Tenant Job Guard vs Expiry Notifications
# ==============================================================================


@pytest.mark.asyncio
async def test_operational_tenant_jobs_guarded_vs_expiry_notifications_unguarded(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies Task 2 requirement:

    - Operational tenant background tasks decorated with @require_active_tenant_task
      refuse execution when the tenant's subscription is EXPIRED or laboratory is SUSPENDED.
    - Expiry notifications and reminder jobs continue to run successfully for that same expired lab.
    """
    fixture = active_subscription_harness
    tenant_id = fixture["tenant_id"]
    factory = get_session_factory()
    service = get_subscription_lifecycle_service()

    # Define a sample operational tenant task decorated with @require_active_tenant_task
    @require_active_tenant_task(tenant_id_param="tenant_id")
    def sample_operational_tenant_task(
        tenant_id: str, sample_code: str, report_type: str
    ) -> dict[str, str]:
        """A simulated operational background task generating lab patient reports."""
        return {
            "status": "COMPLETED",
            "tenant_id": tenant_id,
            "sample_code": sample_code,
            "report_type": report_type,
        }

    # 1. While lab and subscription are ACTIVE, operational task succeeds
    operational_result = sample_operational_tenant_task(
        tenant_id=str(tenant_id),
        sample_code="SMP-9901",
        report_type="CBC",
    )
    assert operational_result["status"] == "COMPLETED"

    # 2. Mark subscription as EXPIRED
    day_0_clock = fixture["end_date"] + timedelta(hours=1)
    async with factory() as session:
        await service.check_subscription_expiries(session, clock=day_0_clock)

    # 3. Operational tenant task is now REFUSED with BlockedTenantTaskError
    with pytest.raises(BlockedTenantTaskError) as exc_info:
        sample_operational_tenant_task(
            tenant_id=str(tenant_id),
            sample_code="SMP-9902",
            report_type="BIOCHEM",
        )
    assert exc_info.value.code == "SUBSCRIPTION_EXPIRED"

    # 4. BUT platform lifecycle expiry notifications and reminders continue to execute successfully
    # for the expired lab without being blocked!
    async with factory() as session:
        expiry_job_result = await service.check_subscription_expiries(
            session, clock=day_0_clock + timedelta(days=1)
        )
    assert expiry_job_result["status"] == "SUCCESS"


# ==============================================================================
# 5. Super Admin Scheduled Job Health & Manual Trigger API
# ==============================================================================


@pytest.mark.asyncio
async def test_super_admin_job_health_observability_and_manual_trigger(
    active_subscription_harness: dict[str, Any],
) -> None:
    """Verifies Task 3 requirement:

    - Super Admin 'job health' endpoint returns status, schedule, last run, and metrics.
    - Super Admin can trigger on-demand job execution with simulated clock.
    """
    fixture = active_subscription_harness
    super_token = fixture["super_token"]
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {super_token}"}

        # 1. Query Job Health Endpoint
        health_resp = await client.get("/api/v1/super-admin/jobs/health", headers=headers)
        assert health_resp.status_code == 200
        health_data = health_resp.json()

        assert health_data["total_jobs"] >= 4
        job_names = [j["job_name"] for j in health_data["jobs"]]
        assert "subscriptions.check_expiries" in job_names
        assert "subscriptions.send_renewal_reminders" in job_names
        assert "licenses.check_activation_deadlines" in job_names
        assert "licenses.send_activation_deadline_reminders" in job_names

        # 2. Trigger on-demand job execution with simulated clock
        simulated_now = fixture["base_now"].isoformat()
        run_resp = await client.post(
            "/api/v1/super-admin/jobs/subscriptions.check_expiries/run",
            headers=headers,
            json={"simulated_clock": simulated_now},
        )
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["status"] == "SUCCESS"
        assert run_data["job_name"] == "subscriptions.check_expiries"

        # 3. Query Job Health Endpoint again -> Verify metrics updated
        health_resp_after = await client.get("/api/v1/super-admin/jobs/health", headers=headers)
        assert health_resp_after.status_code == 200
        after_jobs = {j["job_name"]: j for j in health_resp_after.json()["jobs"]}

        sub_job = after_jobs["subscriptions.check_expiries"]
        assert sub_job["total_runs"] >= 1
        assert sub_job["status"] == "SUCCESS"
        assert sub_job["last_run_at"] is not None
        assert sub_job["duration_ms"] is not None
