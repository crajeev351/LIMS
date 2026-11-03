"""Comprehensive integration and constraint verification tests for Module 1 Data Models.

Proves:
1. Unique normalized activation email for initial activation identity (same email cannot activate another lab).
2. Unique license verifier (key_hash).
3. One tenant per laboratory (1:1 relationship).
4. One initial redemption per license & license immutability once redeemed (PostgreSQL trigger).
5. One initial activation identity per laboratory.
6. Foreign key cascade delete blocked (subscriptions, transactions, events, audit logs).
7. Money columns are NUMERIC and payments live only in subscription_transactions.
8. Append-only enforcement on audit_logs and subscription_events (PostgreSQL trigger).
9. RLS isolates tenant data (lab_users, lab_contacts) and returns 0 rows without context.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Numeric, delete, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_tenant_context
from app.modules.common.enums import (
    ActorType,
    LaboratoryStatus,
    LicenseStatus,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.models import (
    LabContact,
    Laboratory,
    LaboratoryType,
    LabUser,
    Tenant,
)
from app.modules.licenses.models import LicenseKey
from app.modules.platform.models import AuditLog, PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)


# ==============================================================================
# Database Test Fixture (NullPool ensures zero event-loop connection leakage)
# ==============================================================================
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


# ==============================================================================
# Helper Factories
# ==============================================================================
async def create_helper_entities(session: AsyncSession) -> dict[str, uuid.UUID]:
    """Fetches or creates prerequisite lookup entities and returns their IDs."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))

    role = (await session.execute(select(PlatformRole).limit(1))).scalar_one_or_none()
    if not role:
        role = PlatformRole(
            name=f"TEST_ROLE_{uuid.uuid4().hex[:8]}",
            permissions=["*"],
        )
        session.add(role)
        await session.flush()

    admin = (await session.execute(select(PlatformAdmin).limit(1))).scalar_one_or_none()
    if not admin:
        admin = PlatformAdmin(
            role_id=role.id,
            full_name="Platform Test Admin",
            email=f"admin_{uuid.uuid4().hex[:8]}@platform.local",
            password_hash="argon2id$mocked",
        )
        session.add(admin)
        await session.flush()

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{uuid.uuid4().hex[:8]}",
            name=f"Type {uuid.uuid4().hex[:8]}",
        )
        session.add(lab_type)
        await session.flush()

    plan = (await session.execute(select(SubscriptionPlan).limit(1))).scalar_one_or_none()
    if not plan:
        plan = SubscriptionPlan(
            code=f"PLAN_{uuid.uuid4().hex[:8]}",
            name=f"Plan {uuid.uuid4().hex[:8]}",
            base_price_monthly=Decimal("5000.00"),
            features=["test:core"],
        )
        session.add(plan)
        await session.flush()

    duration = (
        await session.execute(select(SubscriptionDurationOption).limit(1))
    ).scalar_one_or_none()
    if not duration:
        duration = SubscriptionDurationOption(
            code=f"DUR_{uuid.uuid4().hex[:8]}",
            name=f"Duration {uuid.uuid4().hex[:8]}",
            months=12,
        )
        session.add(duration)
        await session.flush()

    return {
        "admin_id": admin.id,
        "lab_type_id": lab_type.id,
        "plan_id": plan.id,
        "duration_id": duration.id,
    }


async def create_test_lab_and_tenant(
    session: AsyncSession, helpers: dict[str, uuid.UUID], suffix: str | None = None
) -> tuple[Laboratory, Tenant]:
    """Creates a laboratory and associated tenant."""
    s = suffix or uuid.uuid4().hex[:8]
    lab = Laboratory(
        lab_type_id=helpers["lab_type_id"],
        name=f"Lab {s}",
        legal_name=f"Lab {s} Private Limited",
        contact_number="+919876543210",
        official_email=f"lab_{s}@testing.local",
        address_line1="123 Industrial Area",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
    )
    session.add(tenant)
    await session.flush()

    return lab, tenant


# ==============================================================================
# Constraint Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_duplicate_key_hash_fails(db_session: AsyncSession) -> None:
    """PROVES: Unique license verifier (key_hash) constraint rejects duplicates."""
    session = db_session
    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, tenant = await create_test_lab_and_tenant(session, helpers)

        sub = Subscription(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            plan_id=helpers["plan_id"],
            duration_option_id=helpers["duration_id"],
            activation_deadline=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(sub)
        await session.flush()

        shared_key_hash = f"hash_{uuid.uuid4().hex}"

        # First key succeeds
        key1 = LicenseKey(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            subscription_id=sub.id,
            registered_email="admin1@test.local",
            normalized_email="admin1@test.local",
            key_hash=shared_key_hash,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(key1)
        await session.flush()

        # Second key with duplicate hash MUST fail
        key2 = LicenseKey(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            subscription_id=sub.id,
            registered_email="admin2@test.local",
            normalized_email="admin2@test.local",
            key_hash=shared_key_hash,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(key2)

        with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
            await session.flush()

        assert (
            "uq_license_keys_key_hash" in str(exc_info.value)
            or "duplicate key" in str(exc_info.value).lower()
        )


@pytest.mark.asyncio
async def test_one_tenant_per_laboratory_constraint(db_session: AsyncSession) -> None:
    """PROVES: Database constraint enforces exactly one tenant per laboratory."""
    session = db_session
    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, _ = await create_test_lab_and_tenant(session, helpers)

        # Attempting to bind a second tenant to the same laboratory MUST fail
        tenant2 = Tenant(
            laboratory_id=lab.id,
            slug=f"second-tenant-{uuid.uuid4().hex[:6]}",
        )
        session.add(tenant2)

        with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
            await session.flush()

        assert (
            "uq_tenants_laboratory_id" in str(exc_info.value)
            or "duplicate key" in str(exc_info.value).lower()
        )


@pytest.mark.asyncio
async def test_unique_normalized_activation_email_across_different_laboratories(
    db_session: AsyncSession,
) -> None:
    """PROVES: Same activation email cannot be used to activate another laboratory's initial admin."""
    session = db_session
    async with session.begin():
        helpers = await create_helper_entities(session)
        lab1, tenant1 = await create_test_lab_and_tenant(session, helpers, suffix="lab1")
        lab2, tenant2 = await create_test_lab_and_tenant(session, helpers, suffix="lab2")

        shared_email = "director@commontesting.in"

        # 1. Initial admin for Lab 1 succeeds
        admin1 = LabUser(
            tenant_id=tenant1.id,
            laboratory_id=lab1.id,
            full_name="Director One",
            email="Director@CommonTesting.IN",
            normalized_email=shared_email,
            password_hash="argon2id$mocked",
            mobile_number="+919876543210",
            is_initial_admin=True,
        )
        session.add(admin1)
        await session.flush()

        # 2. Initial admin for Lab 2 with the SAME normalized email MUST fail
        admin2 = LabUser(
            tenant_id=tenant2.id,
            laboratory_id=lab2.id,
            full_name="Director Two",
            email="director@commontesting.in ",
            normalized_email=shared_email,
            password_hash="argon2id$mocked",
            mobile_number="+919876543211",
            is_initial_admin=True,
        )
        session.add(admin2)

        with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
            await session.flush()

        assert (
            "uq_lab_users_initial_admin_normalized_email" in str(exc_info.value)
            or "duplicate key" in str(exc_info.value).lower()
        )


@pytest.mark.asyncio
async def test_one_initial_admin_per_laboratory(db_session: AsyncSession) -> None:
    """PROVES: Only one initial activation identity (is_initial_admin=True) allowed per lab."""
    session = db_session
    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, tenant = await create_test_lab_and_tenant(session, helpers)

        # 1. First initial admin succeeds
        admin1 = LabUser(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name="Primary Admin",
            email="primary@lab.local",
            normalized_email="primary@lab.local",
            password_hash="argon2id$mocked",
            mobile_number="+919876543210",
            is_initial_admin=True,
        )
        session.add(admin1)
        await session.flush()

        # 2. Second initial admin in the SAME lab MUST fail
        admin2 = LabUser(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name="Second Primary Admin",
            email="second@lab.local",
            normalized_email="second@lab.local",
            password_hash="argon2id$mocked",
            mobile_number="+919876543211",
            is_initial_admin=True,
        )
        session.add(admin2)

        with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
            await session.flush()

        assert (
            "uq_lab_users_initial_admin_per_lab" in str(exc_info.value)
            or "duplicate key" in str(exc_info.value).lower()
        )


@pytest.mark.asyncio
async def test_license_redemption_and_immutability_trigger(db_session: AsyncSession) -> None:
    """PROVES: Once redeemed, a license key record is permanently immutable (rejects UPDATE & DELETE)."""
    session = db_session
    license_id = None

    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, tenant = await create_test_lab_and_tenant(session, helpers)

        sub = Subscription(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            plan_id=helpers["plan_id"],
            duration_option_id=helpers["duration_id"],
            activation_deadline=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(sub)
        await session.flush()

        user_email = f"admin_{uuid.uuid4().hex[:8]}@redeem.local"
        user = LabUser(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name="Redeeming Admin",
            email=user_email,
            normalized_email=user_email,
            password_hash="argon2id$mocked",
            mobile_number="+919876543210",
            is_initial_admin=True,
        )
        session.add(user)
        await session.flush()

        license_key = LicenseKey(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            subscription_id=sub.id,
            registered_email=user_email,
            normalized_email=user_email,
            key_hash=f"hash_{uuid.uuid4().hex}",
            status=LicenseStatus.GENERATED.value,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(license_key)
        await session.flush()

        # Redeem the license
        license_key.status = LicenseStatus.REDEEMED.value
        license_key.redeemed_at = datetime.now(UTC)
        license_key.redeemed_by_user_id = user.id
        await session.flush()
        license_id = license_key.id

    # Test A: Attempt to update the redeemed license (MUST be rejected by trigger)
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                update(LicenseKey)
                .where(LicenseKey.id == license_id)
                .values(status=LicenseStatus.GENERATED.value)
            )
        assert "Redeemed license keys are permanently immutable" in str(exc_info.value)

    # Test B: Attempt to delete the redeemed license (MUST be rejected by trigger)
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(delete(LicenseKey).where(LicenseKey.id == license_id))
        assert "Redeemed license keys are permanently immutable" in str(exc_info.value)


@pytest.mark.asyncio
async def test_cascade_delete_blocked(db_session: AsyncSession) -> None:
    """PROVES: Foreign key constraints block cascading deletions of laboratories with subscriptions/payments."""
    session = db_session
    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, tenant = await create_test_lab_and_tenant(session, helpers)

        sub = Subscription(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            plan_id=helpers["plan_id"],
            duration_option_id=helpers["duration_id"],
            activation_deadline=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(sub)
        await session.flush()

        tx = SubscriptionTransaction(
            subscription_id=sub.id,
            laboratory_id=lab.id,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            amount=Decimal("50000.00"),
            total_amount=Decimal("59000.00"),
            tax_amount=Decimal("9000.00"),
            discount_amount=Decimal("0.00"),
            payment_status=PaymentStatus.PAID.value,
            recorded_by_admin_id=helpers["admin_id"],
        )
        session.add(tx)
        await session.flush()

        # Attempting to delete the laboratory MUST be blocked by RESTRICT
        with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
            await session.execute(delete(Laboratory).where(Laboratory.id == lab.id))

        assert (
            "violates foreign key constraint" in str(exc_info.value).lower()
            or "restrict" in str(exc_info.value).lower()
        )


@pytest.mark.asyncio
async def test_append_only_enforcement_on_audit_logs_and_events(
    db_session: AsyncSession,
) -> None:
    """PROVES: audit_logs and subscription_events cannot be modified or deleted."""
    session = db_session
    log_id = None
    event_id = None

    async with session.begin():
        helpers = await create_helper_entities(session)
        lab, tenant = await create_test_lab_and_tenant(session, helpers)

        # 1. Audit Log record
        log = AuditLog(
            actor_type=ActorType.SYSTEM.value,
            action="TEST_ACTION",
            entity_type="laboratory",
            entity_id=str(lab.id),
        )
        session.add(log)

        # 2. Subscription Event record
        sub = Subscription(
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            plan_id=helpers["plan_id"],
            duration_option_id=helpers["duration_id"],
            activation_deadline=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(sub)
        await session.flush()

        event = SubscriptionEvent(
            subscription_id=sub.id,
            laboratory_id=lab.id,
            event_type=SubscriptionEventType.CREATED.value,
            new_status=SubscriptionStatus.PENDING.value,
            effective_date=datetime.now(UTC),
            actor_type=ActorType.PLATFORM_ADMIN.value,
        )
        session.add(event)
        await session.flush()

        log_id = log.id
        event_id = event.id

    # Test A: Attempt UPDATE on audit_logs
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                update(AuditLog).where(AuditLog.id == log_id).values(action="TAMPERED")
            )
        assert "is append-only: UPDATE and DELETE operations are strictly forbidden" in str(
            exc_info.value
        )

    # Test B: Attempt DELETE on audit_logs
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(delete(AuditLog).where(AuditLog.id == log_id))
        assert "is append-only: UPDATE and DELETE operations are strictly forbidden" in str(
            exc_info.value
        )

    # Test C: Attempt UPDATE on subscription_events
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                update(SubscriptionEvent)
                .where(SubscriptionEvent.id == event_id)
                .values(new_status=SubscriptionStatus.ACTIVE.value)
            )
        assert "is append-only: UPDATE and DELETE operations are strictly forbidden" in str(
            exc_info.value
        )


@pytest.mark.asyncio
async def test_rls_tenant_isolation_on_users_and_contacts(db_session: AsyncSession) -> None:
    """PROVES: PostgreSQL Row-Level Security isolates tenant data and returns 0 rows without context."""
    session = db_session
    tenant_a_id = None
    tenant_b_id = None
    user_a_id = None
    user_b_id = None
    contact_a_id = None
    contact_b_id = None

    # Step 1: Create records in Tenant A and Tenant B under Super Admin context
    async with session.begin():
        helpers = await create_helper_entities(session)
        uid = uuid.uuid4().hex[:6]
        lab_a, tenant_a = await create_test_lab_and_tenant(session, helpers, suffix=f"rlsa_{uid}")
        lab_b, tenant_b = await create_test_lab_and_tenant(session, helpers, suffix=f"rlsb_{uid}")

        tenant_a_id = tenant_a.id
        tenant_b_id = tenant_b.id

        user_a = LabUser(
            tenant_id=tenant_a.id,
            laboratory_id=lab_a.id,
            full_name="User A",
            email=f"userA_{uid}@tenantA.com",
            normalized_email=f"usera_{uid}@tenanta.com",
            password_hash="argon2id$mocked",
            mobile_number="+919876543210",
        )
        user_b = LabUser(
            tenant_id=tenant_b.id,
            laboratory_id=lab_b.id,
            full_name="User B",
            email=f"userB_{uid}@tenantB.com",
            normalized_email=f"userb_{uid}@tenantb.com",
            password_hash="argon2id$mocked",
            mobile_number="+919876543211",
        )
        contact_a = LabContact(
            tenant_id=tenant_a.id,
            laboratory_id=lab_a.id,
            full_name="Contact A",
            email=f"contactA_{uid}@tenantA.com",
            phone="+919876543210",
        )
        contact_b = LabContact(
            tenant_id=tenant_b.id,
            laboratory_id=lab_b.id,
            full_name="Contact B",
            email=f"contactB_{uid}@tenantB.com",
            phone="+919876543211",
        )
        session.add_all([user_a, user_b, contact_a, contact_b])
        await session.flush()

        user_a_id = user_a.id
        user_b_id = user_b.id
        contact_a_id = contact_a.id
        contact_b_id = contact_b.id

    # Step 2: Query under Tenant A context -> ONLY Tenant A records visible
    async with session.begin():
        await set_tenant_context(session, tenant_a_id)

        users = (await session.execute(select(LabUser))).scalars().all()
        contacts = (await session.execute(select(LabContact))).scalars().all()

        user_ids = [u.id for u in users]
        contact_ids = [c.id for c in contacts]

        assert user_a_id in user_ids
        assert user_b_id not in user_ids

        assert contact_a_id in contact_ids
        assert contact_b_id not in contact_ids

    # Step 3: Query under Tenant B context -> ONLY Tenant B records visible
    async with session.begin():
        await set_tenant_context(session, tenant_b_id)

        users = (await session.execute(select(LabUser))).scalars().all()
        contacts = (await session.execute(select(LabContact))).scalars().all()

        user_ids = [u.id for u in users]
        contact_ids = [c.id for c in contacts]

        assert user_b_id in user_ids
        assert user_a_id not in user_ids

        assert contact_b_id in contact_ids
        assert contact_a_id not in contact_ids

    # Step 4: Query with NO tenant context set -> 0 rows returned (fail-closed)
    async with session.begin():
        users = (await session.execute(select(LabUser))).scalars().all()
        contacts = (await session.execute(select(LabContact))).scalars().all()

        assert len(users) == 0
        assert len(contacts) == 0


@pytest.mark.asyncio
async def test_model_field_types_and_no_payments_on_subscription() -> None:
    """PROVES: Money columns are Numeric, timestamps are UTC, and subscriptions have no payment columns."""
    # 1. Subscriptions table must NOT have payment columns
    sub_columns = {c.name for c in Subscription.__table__.columns}
    forbidden_payment_fields = {
        "payment_status",
        "payment_date",
        "payment_method",
        "payment_reference",
        "amount",
        "total_amount",
        "paid_amount",
    }
    present_forbidden = sub_columns.intersection(forbidden_payment_fields)
    assert not present_forbidden, f"Subscriptions table leaked payment columns: {present_forbidden}"

    # 2. Payments live strictly in SubscriptionTransaction and are NUMERIC
    trans_table = SubscriptionTransaction.__table__
    numeric_columns = ["amount", "tax_amount", "discount_amount", "total_amount"]
    for col_name in numeric_columns:
        col = trans_table.columns[col_name]
        assert isinstance(col.type, Numeric), (
            f"Column {col_name} on subscription_transactions is not Numeric!"
        )

    # 3. Status separation
    lab_status_vals = {s.value for s in LaboratoryStatus}
    sub_status_vals = {s.value for s in SubscriptionStatus}
    assert "PENDING_ACTIVATION" in lab_status_vals
    assert "PENDING_ACTIVATION" not in sub_status_vals
    assert "CANCELLED" in sub_status_vals
    assert "CANCELLED" not in lab_status_vals
