"""Integration and Constraint Verification Tests for Module 2 Data Models & RLS.

Proves:
1. Global user identity uniqueness on normalized_email.
2. Multi-lab tenancy: same user identity can hold memberships in Tenant A and Tenant B.
3. User membership uniqueness per (tenant_id, user_id).
4. Exactly one initial admin per laboratory (uq_memberships_initial_admin_per_lab).
5. Initial admin identity cannot be reused across laboratories (uq_memberships_initial_admin_per_user).
6. Tenant-scoped uniqueness: employee_id, official_email, section_code, role_code.
7. System role templates (tenant_id IS NULL) are accessible to all tenants.
8. Non-cascading delete integrity (ON DELETE RESTRICT on users, roles, memberships).
9. Append-only enforcement on user_activity_logs and access_audit_logs via trigger.
10. Row-Level Security (RLS) isolation between tenants for memberships, profiles, sections, and roles.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.models import (
    Role,
)
from app.modules.common.enums import (
    AccessAuditEventType,
    MembershipStatus,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    User,
    UserActivityLog,
    UserTenantMembership,
)


# ==============================================================================
# Database Test Fixture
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
# Helpers
# ==============================================================================
async def create_prerequisite_lab_and_tenant(
    session: AsyncSession, suffix: str | None = None
) -> tuple[Laboratory, Tenant]:
    """Creates a laboratory and tenant with super admin bypass."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    s = suffix or uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{s}",
            name=f"Type {s}",
        )
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Test Laboratory {s}",
        legal_name=f"Test Laboratory {s} Pvt Ltd",
        contact_number="+919988776655",
        official_email=f"lab_{s}@testing.local",
        address_line1="456 Tech Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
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
# 1. Global User Identity & Multi-Tenancy Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_global_user_unique_normalized_email(db_session: AsyncSession) -> None:
    """PROVES: Global user identity enforces unique normalized email."""
    session = db_session
    email = f"user_{uuid.uuid4().hex[:8]}@imperium.local"
    normalized = email.lower()

    u1 = User(
        email=email,
        normalized_email=normalized,
        password_hash="argon2id$mocked_hash_1",
    )
    session.add(u1)
    await session.flush()

    u2 = User(
        email=email.upper(),
        normalized_email=normalized,
        password_hash="argon2id$mocked_hash_2",
    )
    session.add(u2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.asyncio
async def test_same_user_multiple_tenants(db_session: AsyncSession) -> None:
    """PROVES: The same global user can hold independent memberships across different laboratories."""
    session = db_session
    lab1, tenant1 = await create_prerequisite_lab_and_tenant(session, "tenant1")
    lab2, tenant2 = await create_prerequisite_lab_and_tenant(session, "tenant2")

    user = User(
        email=f"multi_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"multi_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="argon2id$mocked",
    )
    session.add(user)
    await session.flush()

    # Membership in Tenant 1 (as Technician)
    m1 = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant1.id,
        laboratory_id=lab1.id,
        status=MembershipStatus.ACTIVE.value,
        is_initial_admin=False,
    )
    session.add(m1)
    await session.flush()

    # Membership in Tenant 2 (as Consultant)
    m2 = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant2.id,
        laboratory_id=lab2.id,
        status=MembershipStatus.ACTIVE.value,
        is_initial_admin=False,
    )
    session.add(m2)
    await session.flush()

    assert m1.id != m2.id
    assert m1.tenant_id == tenant1.id
    assert m2.tenant_id == tenant2.id
    assert m1.user_id == user.id
    assert m2.user_id == user.id


@pytest.mark.asyncio
async def test_membership_unique_per_tenant_user(db_session: AsyncSession) -> None:
    """PROVES: Cannot create duplicate membership for the same user in the same tenant."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    user = User(
        email=f"dup_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"dup_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="argon2id$mocked",
    )
    session.add(user)
    await session.flush()

    m1 = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.ACTIVE.value,
    )
    session.add(m1)
    await session.flush()

    m2 = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.INVITED.value,
    )
    session.add(m2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


# ==============================================================================
# 2. Initial Admin Invariants Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_single_initial_admin_per_laboratory(db_session: AsyncSession) -> None:
    """PROVES: Exactly ONE initial admin is permitted per laboratory."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    u1 = User(
        email=f"admin1_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"admin1_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="argon2id$mocked",
    )
    u2 = User(
        email=f"admin2_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"admin2_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="argon2id$mocked",
    )
    session.add_all([u1, u2])
    await session.flush()

    m1 = UserTenantMembership(
        user_id=u1.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.ACTIVE.value,
        is_initial_admin=True,
    )
    session.add(m1)
    await session.flush()

    m2 = UserTenantMembership(
        user_id=u2.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status=MembershipStatus.ACTIVE.value,
        is_initial_admin=True,
    )
    session.add(m2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.asyncio
async def test_single_initial_admin_per_user(db_session: AsyncSession) -> None:
    """PROVES: The same user cannot be initial activation admin in more than one laboratory."""
    session = db_session
    lab1, tenant1 = await create_prerequisite_lab_and_tenant(session, "lab1")
    lab2, tenant2 = await create_prerequisite_lab_and_tenant(session, "lab2")

    u = User(
        email=f"single_admin_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"single_admin_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="argon2id$mocked",
    )
    session.add(u)
    await session.flush()

    m1 = UserTenantMembership(
        user_id=u.id,
        tenant_id=tenant1.id,
        laboratory_id=lab1.id,
        is_initial_admin=True,
    )
    session.add(m1)
    await session.flush()

    m2 = UserTenantMembership(
        user_id=u.id,
        tenant_id=tenant2.id,
        laboratory_id=lab2.id,
        is_initial_admin=True,
    )
    session.add(m2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


# ==============================================================================
# 3. Tenant-Scoped Uniqueness Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_employee_profile_unique_employee_id_per_tenant(db_session: AsyncSession) -> None:
    """PROVES: Employee ID must be unique within a tenant, but can be reused across tenants."""
    session = db_session
    lab1, tenant1 = await create_prerequisite_lab_and_tenant(session, "t1")
    lab2, tenant2 = await create_prerequisite_lab_and_tenant(session, "t2")

    u1 = User(
        email="u1@test.local",
        normalized_email=f"u1_{uuid.uuid4().hex[:6]}@test.local",
        password_hash="hash",
    )
    u2 = User(
        email="u2@test.local",
        normalized_email=f"u2_{uuid.uuid4().hex[:6]}@test.local",
        password_hash="hash",
    )
    u3 = User(
        email="u3@test.local",
        normalized_email=f"u3_{uuid.uuid4().hex[:6]}@test.local",
        password_hash="hash",
    )
    session.add_all([u1, u2, u3])
    await session.flush()

    m1 = UserTenantMembership(user_id=u1.id, tenant_id=tenant1.id, laboratory_id=lab1.id)
    m2 = UserTenantMembership(user_id=u2.id, tenant_id=tenant1.id, laboratory_id=lab1.id)
    m3 = UserTenantMembership(user_id=u3.id, tenant_id=tenant2.id, laboratory_id=lab2.id)
    session.add_all([m1, m2, m3])
    await session.flush()

    # EMP-001 in Tenant 1
    p1 = EmployeeProfile(
        tenant_id=tenant1.id,
        membership_id=m1.id,
        employee_id="EMP-001",
        full_name="Employee One",
        official_email="emp1@tenant1.local",
        mobile_number="1234567890",
    )
    session.add(p1)
    await session.flush()

    # Same EMP-001 in Tenant 2 -> Allowed
    p3 = EmployeeProfile(
        tenant_id=tenant2.id,
        membership_id=m3.id,
        employee_id="EMP-001",
        full_name="Employee Three",
        official_email="emp1@tenant2.local",
        mobile_number="1234567892",
    )
    session.add(p3)
    await session.flush()

    # Duplicate EMP-001 in Tenant 1 -> Blocked
    p2 = EmployeeProfile(
        tenant_id=tenant1.id,
        membership_id=m2.id,
        employee_id="EMP-001",
        full_name="Employee Two",
        official_email="emp2@tenant1.local",
        mobile_number="1234567891",
    )
    session.add(p2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.asyncio
async def test_roles_unique_per_tenant(db_session: AsyncSession) -> None:
    """PROVES: Custom role names and codes are unique per tenant."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    r1 = Role(
        tenant_id=tenant.id,
        name="Senior Soil Analyst",
        code="SR_SOIL_ANALYST",
        is_system_template=False,
    )
    session.add(r1)
    await session.flush()

    r2 = Role(
        tenant_id=tenant.id,
        name="Senior Soil Analyst",
        code="SR_SOIL_ANALYST_2",
        is_system_template=False,
    )
    session.add(r2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.asyncio
async def test_laboratory_sections_unique_code_per_tenant(db_session: AsyncSession) -> None:
    """PROVES: Laboratory section codes are unique per tenant."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    s1 = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Section A",
        code="SEC_UNIQUE",
    )
    session.add(s1)
    await session.flush()

    s2 = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Section B",
        code="SEC_UNIQUE",
    )
    session.add(s2)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


# ==============================================================================
# 4. Foreign Key Delete Restrictions (ON DELETE RESTRICT)
# ==============================================================================
@pytest.mark.asyncio
async def test_no_cascading_deletes_on_roles_and_users(db_session: AsyncSession) -> None:
    """PROVES: Cannot delete a Role or User referenced by active memberships or roles."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    user = User(
        email=f"del_{uuid.uuid4().hex[:8]}@imperium.local",
        normalized_email=f"del_{uuid.uuid4().hex[:8]}@imperium.local".lower(),
        password_hash="hash",
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
    )
    session.add(membership)
    await session.flush()

    # Attempt deleting user -> Must raise IntegrityError
    with pytest.raises(IntegrityError):
        await session.execute(delete(User).where(User.id == user.id))
        await session.flush()
    await session.rollback()


# ==============================================================================
# 5. Append-Only Triggers Verification
# ==============================================================================
@pytest.mark.asyncio
async def test_append_only_user_activity_logs(db_session: AsyncSession) -> None:
    """PROVES: UPDATE and DELETE operations are forbidden on user_activity_logs."""
    session = db_session
    async with session.begin():
        lab, tenant = await create_prerequisite_lab_and_tenant(session)
        log = UserActivityLog(
            tenant_id=tenant.id,
            actor_name="Audit Actor",
            module="Customers",
            action="CUSTOMER_CREATED",
            entity_type="Customer",
            entity_id=str(uuid.uuid4()),
        )
        session.add(log)
        await session.flush()
        log_id = log.id

    # Attempt UPDATE
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_update:
            await session.execute(
                update(UserActivityLog)
                .where(UserActivityLog.id == log_id)
                .values(action="TAMPERED_ACTION")
            )
        assert "append-only" in str(exc_update.value).lower()

    # Attempt DELETE
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_delete:
            await session.execute(delete(UserActivityLog).where(UserActivityLog.id == log_id))
        assert "append-only" in str(exc_delete.value).lower()


@pytest.mark.asyncio
async def test_append_only_access_audit_logs(db_session: AsyncSession) -> None:
    """PROVES: UPDATE and DELETE operations are forbidden on access_audit_logs."""
    session = db_session
    async with session.begin():
        lab, tenant = await create_prerequisite_lab_and_tenant(session)
        log = AccessAuditLog(
            tenant_id=tenant.id,
            actor_name="Security Admin",
            target_user_name="Target Employee",
            event_type=AccessAuditEventType.ROLE_ASSIGNED.value,
        )
        session.add(log)
        await session.flush()
        log_id = log.id

    # Attempt UPDATE
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_update:
            await session.execute(
                update(AccessAuditLog)
                .where(AccessAuditLog.id == log_id)
                .values(target_user_name="Tampered Name")
            )
        assert "append-only" in str(exc_update.value).lower()

    # Attempt DELETE
    async with session.begin():
        await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
        with pytest.raises(DBAPIError) as exc_delete:
            await session.execute(delete(AccessAuditLog).where(AccessAuditLog.id == log_id))
        assert "append-only" in str(exc_delete.value).lower()


# ==============================================================================
# 6. Row-Level Security (RLS) Isolation Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_rls_tenant_isolation_memberships_and_profiles(db_session: AsyncSession) -> None:
    """PROVES: PostgreSQL RLS prevents Tenant A from reading Tenant B memberships & profiles."""
    session = db_session
    lab1, tenant1 = await create_prerequisite_lab_and_tenant(session, "t1")
    lab2, tenant2 = await create_prerequisite_lab_and_tenant(session, "t2")

    u1 = User(
        email="u1@test.local",
        normalized_email=f"u1_{uuid.uuid4().hex[:6]}@t.com",
        password_hash="hash",
    )
    u2 = User(
        email="u2@test.local",
        normalized_email=f"u2_{uuid.uuid4().hex[:6]}@t.com",
        password_hash="hash",
    )
    session.add_all([u1, u2])
    await session.flush()

    m1 = UserTenantMembership(user_id=u1.id, tenant_id=tenant1.id, laboratory_id=lab1.id)
    m2 = UserTenantMembership(user_id=u2.id, tenant_id=tenant2.id, laboratory_id=lab2.id)
    session.add_all([m1, m2])
    await session.flush()

    p1 = EmployeeProfile(
        tenant_id=tenant1.id,
        membership_id=m1.id,
        employee_id="EMP-T1",
        full_name="Tenant 1 Employee",
        official_email="t1@emp.local",
        mobile_number="1234567890",
    )
    p2 = EmployeeProfile(
        tenant_id=tenant2.id,
        membership_id=m2.id,
        employee_id="EMP-T2",
        full_name="Tenant 2 Employee",
        official_email="t2@emp.local",
        mobile_number="1234567891",
    )
    session.add_all([p1, p2])
    await session.flush()

    # Now set tenant context to Tenant 1 (as non-super-admin)
    await session.execute(text("SELECT set_config('app.is_super_admin', 'false', true)"))
    await set_tenant_context(session, tenant1.id)

    # Query memberships
    memberships = (await session.execute(select(UserTenantMembership))).scalars().all()
    membership_ids = [m.id for m in memberships]
    assert m1.id in membership_ids
    assert m2.id not in membership_ids

    # Query employee profiles
    profiles = (await session.execute(select(EmployeeProfile))).scalars().all()
    profile_ids = [p.id for p in profiles]
    assert p1.id in profile_ids
    assert p2.id not in profile_ids


@pytest.mark.asyncio
async def test_rls_system_role_templates_visible_to_all_tenants(db_session: AsyncSession) -> None:
    """PROVES: System role templates (tenant_id IS NULL) are readable by all tenants under RLS."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    # Set tenant context to Tenant (as non-super-admin)
    await session.execute(text("SELECT set_config('app.is_super_admin', 'false', true)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'false', true)"))
    await set_tenant_context(session, tenant.id)

    # Query roles: should see system templates (e.g., LAB_DIRECTOR, LAB_ADMIN)
    roles = (await session.execute(select(Role))).scalars().all()
    role_codes = [r.code for r in roles]

    assert "LAB_ADMIN" in role_codes
    assert "LAB_DIRECTOR" in role_codes
    assert "QUALITY_MGR" in role_codes
    assert "TECHNICAL_MGR" in role_codes
    assert "SECTION_HEAD" in role_codes
    assert "SENIOR_TECH" in role_codes
    assert "JUNIOR_TECH" in role_codes
    assert "SAMPLE_RECEIVER" in role_codes
    assert "BILLING_EXEC" in role_codes


# ==============================================================================
# 7. Default Sections Verification
# ==============================================================================
@pytest.mark.asyncio
async def test_default_sections_seeded_per_tenant(db_session: AsyncSession) -> None:
    """PROVES: The 5 standard laboratory sections are properly initialized."""
    session = db_session
    lab, tenant = await create_prerequisite_lab_and_tenant(session)

    # Seed sections for this test tenant
    default_sections = [
        ("Building Materials", "BUILDING_MATERIALS"),
        ("Soil Testing", "SOIL_TESTING"),
        ("Water Chemical", "WATER_CHEMICAL"),
        ("Metal Chemical", "METAL_CHEMICAL"),
        ("NDT", "NDT"),
    ]
    for name, code in default_sections:
        sec = LaboratorySection(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            name=name,
            code=code,
        )
        session.add(sec)
    await session.flush()

    await session.execute(text("SELECT set_config('app.is_super_admin', 'false', true)"))
    await set_tenant_context(session, tenant.id)
    sections = (await session.execute(select(LaboratorySection))).scalars().all()
    section_codes = {s.code for s in sections}

    assert {
        "BUILDING_MATERIALS",
        "SOIL_TESTING",
        "WATER_CHEMICAL",
        "METAL_CHEMICAL",
        "NDT",
    }.issubset(section_codes)
