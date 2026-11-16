"""Tests for Level L2.9: Module 2 Automations, Background Tasks, and Tenant Context Job Decorator."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.celery.app import create_celery_app
from app.infrastructure.celery.tenant_context import tenant_context_job
from app.infrastructure.db.rls import get_current_tenant_setting, set_super_admin_context
from app.modules.common.enums import InvitationStatus, MembershipStatus
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.automation_service import UserAutomationService
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LabSecurityPolicy,
    User,
    UserInvitation,
    UserSession,
    UserTenantMembership,
)


@pytest.fixture
async def db_session():
    """Isolated test database session using NullPool."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    async with factory() as session:
        yield session

    await engine.dispose()


async def setup_test_tenant(session: AsyncSession, prefix: str):
    """Sets up an isolated test facility and tenant."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Diagnostic Test Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Automation Lab {prefix}",
        legal_name=f"Automation Lab {prefix} Ltd",
        contact_number="+919876543210",
        official_email=f"auto_{prefix}_{uuid.uuid4().hex[:4]}@facility.local",
        address_line1="456 Automation Blvd",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"auto-{prefix}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    user = User(
        email=f"emp_{prefix}_{uuid.uuid4().hex[:4]}@facility.local",
        normalized_email=f"emp_{prefix}_{uuid.uuid4().hex[:4]}@facility.local".lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.ACTIVE.value,
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()

    profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=membership.id,
        employee_id=f"EMP-AUTO-{prefix[:4]}",
        full_name=f"Employee {prefix}",
        official_email=user.email,
        mobile_number="+919876543210",
        designation="Automation Specialist",
    )
    session.add(profile)
    await session.flush()

    policy = LabSecurityPolicy(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        session_idle_timeout_minutes=30,
        mfa_enforced=False,
    )
    session.add(policy)
    await session.flush()
    await session.commit()

    return lab, tenant, membership, user


@pytest.mark.asyncio
async def test_process_invitation_expiry(db_session: AsyncSession):
    """Verifies that past-deadline pending invitations are transitioned to EXPIRED,

    the invited membership is marked INVITATION_EXPIRED, and an audit entry is created.
    """
    prefix = uuid.uuid4().hex[:6]
    lab, tenant, admin_mem, admin_user = await setup_test_tenant(db_session, prefix)
    await set_super_admin_context(db_session, True)

    now = datetime.now(UTC)

    # 1. Past-deadline invitation & membership
    expired_user = User(
        email=f"expired_{prefix}@test.local",
        normalized_email=f"expired_{prefix}@test.local".lower(),
        password_hash="mock_hash",
        is_active=False,
    )
    db_session.add(expired_user)
    await db_session.flush()

    expired_mem = UserTenantMembership(
        user_id=expired_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.INVITED.value,
        is_initial_admin=False,
    )
    db_session.add(expired_mem)
    await db_session.flush()

    inv_expired = UserInvitation(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        invited_by_user_id=admin_user.id,
        membership_id=expired_mem.id,
        email=f"expired_{prefix}@test.local",
        normalized_email=f"expired_{prefix}@test.local".lower(),
        token_hash=f"hash_exp_{uuid.uuid4().hex}",
        status=InvitationStatus.PENDING.value,
        expires_at=now - timedelta(hours=2),
    )
    db_session.add(inv_expired)

    # 2. Still-valid invitation & membership
    valid_user = User(
        email=f"valid_{prefix}@test.local",
        normalized_email=f"valid_{prefix}@test.local".lower(),
        password_hash="mock_hash",
        is_active=False,
    )
    db_session.add(valid_user)
    await db_session.flush()

    valid_mem = UserTenantMembership(
        user_id=valid_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.INVITED.value,
        is_initial_admin=False,
    )
    db_session.add(valid_mem)
    await db_session.flush()

    inv_valid = UserInvitation(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        invited_by_user_id=admin_user.id,
        membership_id=valid_mem.id,
        email=f"valid_{prefix}@test.local",
        normalized_email=f"valid_{prefix}@test.local".lower(),
        token_hash=f"hash_val_{uuid.uuid4().hex}",
        status=InvitationStatus.PENDING.value,
        expires_at=now + timedelta(days=3),
    )
    db_session.add(inv_valid)
    await db_session.commit()

    # Execute expiry processor
    service = UserAutomationService()
    res = await service.process_invitation_expiries(db_session, clock=now)
    assert res["items_affected"] >= 1

    # Verify state transitions
    await set_super_admin_context(db_session, True)
    refreshed_expired_inv = (
        await db_session.execute(select(UserInvitation).where(UserInvitation.id == inv_expired.id))
    ).scalar_one()
    assert refreshed_expired_inv.status == InvitationStatus.EXPIRED.value

    refreshed_expired_mem = (
        await db_session.execute(
            select(UserTenantMembership).where(UserTenantMembership.id == expired_mem.id)
        )
    ).scalar_one()
    assert refreshed_expired_mem.status == MembershipStatus.INVITATION_EXPIRED.value

    refreshed_valid_inv = (
        await db_session.execute(select(UserInvitation).where(UserInvitation.id == inv_valid.id))
    ).scalar_one()
    assert refreshed_valid_inv.status == InvitationStatus.PENDING.value

    # Verify audit log was emitted
    audit = (
        await db_session.execute(
            select(AccessAuditLog).where(
                AccessAuditLog.target_membership_id == expired_mem.id,
                AccessAuditLog.event_type == "INVITATION_EXPIRED",
            )
        )
    ).scalar_one_or_none()
    assert audit is not None
    assert audit.actor_name == "SYSTEM_SCHEDULER"


@pytest.mark.asyncio
async def test_send_invitation_reminders(db_session: AsyncSession):
    """Verifies that invitations expiring in < 24h receive reminders and idempotent metadata updates."""
    prefix = uuid.uuid4().hex[:6]
    lab, tenant, admin_mem, admin_user = await setup_test_tenant(db_session, prefix)
    await set_super_admin_context(db_session, True)

    now = datetime.now(UTC)

    # 1. Expiring in 12 hours (eligible for reminder)
    urgent_user = User(
        email=f"urgent_{prefix}@test.local",
        normalized_email=f"urgent_{prefix}@test.local".lower(),
        password_hash="mock_hash",
        is_active=False,
    )
    db_session.add(urgent_user)
    await db_session.flush()

    mem_urgent = UserTenantMembership(
        user_id=urgent_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.INVITED.value,
    )
    db_session.add(mem_urgent)
    await db_session.flush()

    inv_urgent = UserInvitation(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        invited_by_user_id=admin_user.id,
        membership_id=mem_urgent.id,
        email=f"urgent_{prefix}@test.local",
        normalized_email=f"urgent_{prefix}@test.local".lower(),
        token_hash=f"hash_urg_{uuid.uuid4().hex}",
        status=InvitationStatus.PENDING.value,
        expires_at=now + timedelta(hours=12),
        invitation_metadata={},
    )
    db_session.add(inv_urgent)

    # 2. Expiring in 48 hours (not eligible)
    far_user = User(
        email=f"far_{prefix}@test.local",
        normalized_email=f"far_{prefix}@test.local".lower(),
        password_hash="mock_hash",
        is_active=False,
    )
    db_session.add(far_user)
    await db_session.flush()

    mem_far = UserTenantMembership(
        user_id=far_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.INVITED.value,
    )
    db_session.add(mem_far)
    await db_session.flush()

    inv_far = UserInvitation(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        invited_by_user_id=admin_user.id,
        membership_id=mem_far.id,
        email=f"far_{prefix}@test.local",
        normalized_email=f"far_{prefix}@test.local".lower(),
        token_hash=f"hash_far_{uuid.uuid4().hex}",
        status=InvitationStatus.PENDING.value,
        expires_at=now + timedelta(hours=48),
        invitation_metadata={},
    )
    db_session.add(inv_far)
    await db_session.commit()

    service = UserAutomationService()
    with patch.object(service.email_service, "send_smtp_email", return_value=True) as mock_send:
        res1 = await service.send_invitation_reminders(db_session, clock=now)
        assert res1["items_affected"] >= 1
        assert mock_send.call_count >= 1

        # Check metadata updated
        await set_super_admin_context(db_session, True)
        re_inv = (
            await db_session.execute(
                select(UserInvitation).where(UserInvitation.id == inv_urgent.id)
            )
        ).scalar_one()
        assert re_inv.invitation_metadata.get("reminder_sent") is True

        # Idempotency check: Re-running must not re-send
        mock_send.reset_mock()
        res2 = await service.send_invitation_reminders(db_session, clock=now)
        assert res2["items_affected"] == 0
        assert mock_send.call_count == 0


@pytest.mark.asyncio
async def test_cleanup_idle_sessions(db_session: AsyncSession):
    """Verifies that expired sessions and inactive sessions exceeding idle policy are evicted."""
    prefix = uuid.uuid4().hex[:6]
    _, tenant, admin_mem, user = await setup_test_tenant(db_session, prefix)
    await set_super_admin_context(db_session, True)

    now = datetime.now(UTC)

    # 1. Past absolute expiry
    sess_expired = UserSession(
        user_id=user.id,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        refresh_token_hash=f"hash_exp_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now - timedelta(minutes=10),
        expires_at=now - timedelta(minutes=5),
    )
    db_session.add(sess_expired)

    # 2. Idle timeout exceeded (tenant policy is 30 mins, inactive for 45 mins)
    sess_idle = UserSession(
        user_id=user.id,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        refresh_token_hash=f"hash_idle_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now - timedelta(minutes=45),
        expires_at=now + timedelta(hours=24),
    )
    db_session.add(sess_idle)

    # 3. Active & recent session (within 30 mins)
    sess_active = UserSession(
        user_id=user.id,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        refresh_token_hash=f"hash_act_{uuid.uuid4().hex}",
        is_active=True,
        last_activity_at=now - timedelta(minutes=5),
        expires_at=now + timedelta(hours=24),
    )
    db_session.add(sess_active)
    await db_session.commit()

    service = UserAutomationService()
    res = await service.cleanup_idle_sessions(db_session, clock=now)
    assert res["items_affected"] >= 2

    await set_super_admin_context(db_session, True)
    re_expired = (
        await db_session.execute(select(UserSession).where(UserSession.id == sess_expired.id))
    ).scalar_one()
    assert re_expired.is_active is False

    re_idle = (
        await db_session.execute(select(UserSession).where(UserSession.id == sess_idle.id))
    ).scalar_one()
    assert re_idle.is_active is False

    re_active = (
        await db_session.execute(select(UserSession).where(UserSession.id == sess_active.id))
    ).scalar_one()
    assert re_active.is_active is True


@pytest.mark.asyncio
async def test_send_suspension_notice(db_session: AsyncSession):
    """Verifies that suspension/reactivation notices send appropriate email alerts."""
    prefix = uuid.uuid4().hex[:6]
    _, tenant, admin_mem, _ = await setup_test_tenant(db_session, prefix)
    await set_super_admin_context(db_session, True)

    service = UserAutomationService()
    with patch.object(service.email_service, "send_smtp_email", return_value=True) as mock_send:
        # 1. Suspended
        res1 = await service.send_suspension_notice(
            session=db_session,
            tenant_id=tenant.id,
            membership_id=admin_mem.id,
            is_suspended=True,
            reason="Compliance Investigation",
        )
        assert res1 is True
        assert mock_send.call_count == 1
        args1 = mock_send.call_args[1]
        assert "Suspended" in args1["subject"]

        # 2. Reactivated
        mock_send.reset_mock()
        res2 = await service.send_suspension_notice(
            session=db_session,
            tenant_id=tenant.id,
            membership_id=admin_mem.id,
            is_suspended=False,
        )
        assert res2 is True
        assert mock_send.call_count == 1
        args2 = mock_send.call_args[1]
        assert "Reactivated" in args2["subject"]


@pytest.mark.asyncio
async def test_tenant_context_job_decorator():
    """Verifies that @tenant_context_job enforces tenant_id and sets/resets RLS tenant context."""
    test_tenant_id = uuid.uuid4()

    # 1. Rejection on missing tenant_id
    @tenant_context_job
    async def sample_job(session: AsyncSession, tenant_id: uuid.UUID):
        return str(tenant_id)

    with pytest.raises(ValueError, match="Security violation"):
        await sample_job(tenant_id="")

    # 2. Execution with valid tenant_id
    @tenant_context_job
    async def rls_inspect_job(session: AsyncSession, tenant_id: uuid.UUID):
        current_tid = await get_current_tenant_setting(session)
        assert current_tid == str(tenant_id)
        return "SUCCESS"

    result = await rls_inspect_job(tenant_id=test_tenant_id)
    assert result == "SUCCESS"


def test_celery_task_registration_and_queues():
    """Verifies that all Module 2 automation tasks are registered with designated queues and beat schedules."""
    app = create_celery_app()

    # Verify task names registered
    expected_tasks = [
        "users.process_invitation_expiry",
        "users.send_invitation_reminders",
        "users.cleanup_idle_sessions",
        "users.send_suspension_notice",
    ]
    for task_name in expected_tasks:
        assert task_name in app.conf.task_routes

    # Verify queue mapping
    assert app.conf.task_routes["users.process_invitation_expiry"]["queue"] == "scheduled"
    assert app.conf.task_routes["users.send_invitation_reminders"]["queue"] == "scheduled"
    assert app.conf.task_routes["users.cleanup_idle_sessions"]["queue"] == "scheduled"
    assert app.conf.task_routes["users.send_suspension_notice"]["queue"] == "notifications"

    # Verify beat schedule entries
    beat = app.conf.beat_schedule
    assert "users-process-invitation-expiry-hourly" in beat
    assert "users-send-invitation-reminders-daily" in beat
    assert "users-cleanup-idle-sessions-every-15m" in beat
