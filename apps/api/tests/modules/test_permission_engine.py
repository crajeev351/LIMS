"""Integration Tests for Level L2.3: Permission Engine, Scopes, Guards & Background Context."""

import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Column, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import select

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError
from app.infrastructure.celery.tenant_context import tenant_context_job
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import get_current_tenant_setting
from app.main import create_app
from app.modules.access_control.enums import (
    PermissionAction,
    PermissionModule,
)
from app.modules.access_control.guards import validate_admin_protection
from app.modules.access_control.models import (
    Permission,
    Role,
    RolePermission,
    UserPermission,
    UserRole,
)
from app.modules.access_control.permission_engine import (
    get_permission_engine,
)
from app.modules.access_control.policy import apply_scope_filter, authorize
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserSectionAssignment,
    UserTenantMembership,
)

OrmModelBase = declarative_base()


class MockSampleModel(OrmModelBase):
    """Declarative model used to prove query scope compilation and filtering."""

    __tablename__ = "mock_sample_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    created_by_user_id = Column(UUID(as_uuid=True), nullable=False)
    assigned_to_membership_id = Column(UUID(as_uuid=True), nullable=True)
    section_id = Column(UUID(as_uuid=True), nullable=True)
    sample_name = Column(String(100), nullable=False)


@dataclass
class MockRecord:
    """In-memory domain object proving authorize() operational scopes."""

    tenant_id: uuid.UUID
    created_by_user_id: uuid.UUID
    assigned_to_membership_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    sample_name: str = "Test Record"


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated database session using NullPool."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    async with factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Test client bound to db session fixture."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_tenant_topology(session: AsyncSession, prefix: str):
    """Helper creating an active facility tenant, sections, and catalog permissions."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Lab {prefix}",
        legal_name=f"Lab {prefix} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{prefix}_{uuid.uuid4().hex[:4]}@test.local",
        address_line1="123 Science Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"tenant-{prefix}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    # Create 2 technical sections
    sec_chem = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Water Chemical",
        code=f"CHEM_{prefix[:3].upper()}_{uuid.uuid4().hex[:3]}",
    )
    sec_soil = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Soil Testing",
        code=f"SOIL_{prefix[:3].upper()}_{uuid.uuid4().hex[:3]}",
    )
    session.add_all([sec_chem, sec_soil])
    await session.flush()

    # Ensure permissions exist
    perms_to_ensure = [
        (PermissionModule.DATASHEETS.value, PermissionAction.VIEW.value, "assigned"),
        (PermissionModule.DATASHEETS.value, PermissionAction.EDIT.value, "own"),
        (PermissionModule.DATASHEETS.value, PermissionAction.APPROVE.value, "assigned_section"),
        (PermissionModule.REPORTS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.USER_MANAGEMENT.value, PermissionAction.CONFIGURE.value, "all"),
    ]
    perm_map: dict[str, Permission] = {}
    for mod, act, sc in perms_to_ensure:
        code = f"{mod}:{act}:{sc}"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            p = Permission(
                module=mod,
                action=act,
                scope=sc,
                code=code,
                name=f"{act} {mod} ({sc})",
            )
            session.add(p)
            await session.flush()
        perm_map[code] = p

    await session.commit()
    return lab, tenant, sec_chem, sec_soil, perm_map


async def create_user_member(
    session: AsyncSession,
    tenant: Tenant,
    lab: Laboratory,
    email_name: str,
    is_admin: bool = False,
) -> tuple[User, UserTenantMembership]:
    """Helper provisioning a user with membership in the given tenant."""
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    email = f"{email_name}_{uuid.uuid4().hex[:5]}@lims.local"
    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=is_admin,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()

    profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=membership.id,
        employee_id=f"EMP-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Full {email_name}",
        official_email=email,
        mobile_number="+919876543210",
    )
    session.add(profile)
    await session.commit()
    return user, membership


# ==============================================================================
# TESTS
# ==============================================================================


@pytest.mark.asyncio
async def test_permission_engine_union_and_explicit_denies(db_session: AsyncSession) -> None:
    """PROVES: Effective permissions unify role grants, and explicit user denies override grants."""
    lab, tenant, sec_chem, sec_soil, pmap = await setup_tenant_topology(db_session, "perm1")
    user, membership = await create_user_member(db_session, tenant, lab, "tech1", is_admin=False)

    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))

    # 1. Create a Technician Role
    role = Role(
        tenant_id=tenant.id,
        name="Technician",
        code=f"TECH_{uuid.uuid4().hex[:4]}",
        is_active=True,
        can_approve_work=False,
    )
    db_session.add(role)
    await db_session.flush()

    # Assign permissions to role: Datasheets:view:assigned and Datasheets:edit:own
    rp1 = RolePermission(
        tenant_id=tenant.id, role_id=role.id, permission_id=pmap["Datasheets:view:assigned"].id
    )
    rp2 = RolePermission(
        tenant_id=tenant.id, role_id=role.id, permission_id=pmap["Datasheets:edit:own"].id
    )
    ur = UserRole(tenant_id=tenant.id, membership_id=membership.id, role_id=role.id)
    db_session.add_all([rp1, rp2, ur])
    await db_session.commit()

    engine = get_permission_engine()
    perms = await engine.get_effective_permissions(
        db_session, membership.id, tenant.id, membership.permission_version, use_cache=False
    )

    # Assert role permissions granted
    assert perms.has_permission("Datasheets", "view", min_scope="assigned")
    assert perms.has_permission("Datasheets", "edit", min_scope="own")
    assert not perms.has_permission(
        "Datasheets", "approve"
    )  # Deny by default for missing permission

    # 2. Add an explicit user DENY override for Datasheets:edit
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    user_deny = UserPermission(
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_id=pmap["Datasheets:edit:own"].id,
        is_granted=False,  # EXPLICIT DENY
    )
    db_session.add(user_deny)
    await db_session.commit()

    # Invalidate cache and re-evaluate
    await engine.invalidate_cache(membership.id, membership.permission_version)
    updated_perms = await engine.get_effective_permissions(
        db_session, membership.id, tenant.id, membership.permission_version, use_cache=False
    )

    assert updated_perms.has_permission("Datasheets", "view", min_scope="assigned")
    assert not updated_perms.has_permission(
        "Datasheets", "edit"
    )  # Explicit deny overrides role grant!


@pytest.mark.asyncio
async def test_resource_level_authorize_table_driven_scopes(db_session: AsyncSession) -> None:
    """PROVES: Resource-level authorize() validates OWN, ASSIGNED, SECTION, ALL scopes and cross-tenant barrier."""
    lab, tenant, sec_chem, sec_soil, pmap = await setup_tenant_topology(db_session, "auth_scope")
    user, membership = await create_user_member(db_session, tenant, lab, "operator", is_admin=False)

    # Assign user to sec_chem only
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    sec_assign = UserSectionAssignment(
        tenant_id=tenant.id,
        membership_id=membership.id,
        section_id=sec_chem.id,
    )
    db_session.add(sec_assign)

    # Create role with Datasheets:view (assigned), Datasheets:edit (own), Datasheets:approve (section)
    role = Role(
        tenant_id=tenant.id, name="Operator", code=f"OP_{uuid.uuid4().hex[:4]}", is_active=True
    )
    db_session.add(role)
    await db_session.flush()

    for pcode in [
        "Datasheets:view:assigned",
        "Datasheets:edit:own",
        "Datasheets:approve:assigned_section",
    ]:
        db_session.add(
            RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=pmap[pcode].id)
        )
    db_session.add(UserRole(tenant_id=tenant.id, membership_id=membership.id, role_id=role.id))
    await db_session.commit()

    engine = get_permission_engine()
    perms = await engine.get_effective_permissions(
        db_session, membership.id, tenant.id, membership.permission_version, use_cache=False
    )
    context = AuthenticatedContext(user=user, membership=membership, session_id=uuid.uuid4())

    # Create Mock Domain Records
    rec_own = MockRecord(
        tenant_id=tenant.id,
        created_by_user_id=user.id,
        assigned_to_membership_id=uuid.uuid4(),
        section_id=sec_soil.id,
        sample_name="Own Record",
    )
    rec_assigned = MockRecord(
        tenant_id=tenant.id,
        created_by_user_id=uuid.uuid4(),
        assigned_to_membership_id=membership.id,
        section_id=sec_soil.id,
        sample_name="Assigned Record",
    )
    rec_section = MockRecord(
        tenant_id=tenant.id,
        created_by_user_id=uuid.uuid4(),
        assigned_to_membership_id=uuid.uuid4(),
        section_id=sec_chem.id,
        sample_name="Chemical Section Record",
    )
    rec_other = MockRecord(
        tenant_id=tenant.id,
        created_by_user_id=uuid.uuid4(),
        assigned_to_membership_id=uuid.uuid4(),
        section_id=sec_soil.id,
        sample_name="Soil Section Record",
    )
    rec_cross_tenant = MockRecord(
        tenant_id=uuid.uuid4(),
        created_by_user_id=user.id,
        assigned_to_membership_id=membership.id,
        section_id=sec_chem.id,
        sample_name="Cross Tenant Record",
    )

    # Scenarios:
    # A. EDIT (scope=own): Allowed on rec_own, forbidden on rec_assigned
    assert authorize(rec_own, "edit", context, perms, "Datasheets") is True
    with pytest.raises(ForbiddenError):
        authorize(rec_assigned, "edit", context, perms, "Datasheets")

    # B. VIEW (scope=assigned): Allowed on rec_assigned, forbidden on rec_other
    assert authorize(rec_assigned, "view", context, perms, "Datasheets") is True
    with pytest.raises(ForbiddenError):
        authorize(rec_other, "view", context, perms, "Datasheets")

    # C. APPROVE (scope=section): Allowed on rec_section (assigned to chem), forbidden on rec_other (soil)
    assert authorize(rec_section, "approve", context, perms, "Datasheets") is True
    with pytest.raises(ForbiddenError):
        authorize(rec_other, "approve", context, perms, "Datasheets")

    # D. CROSS-TENANT RECORD: Must fail with NotFoundError (preventing metadata leakage)
    with pytest.raises(NotFoundError):
        authorize(rec_cross_tenant, "view", context, perms, "Datasheets")


@pytest.mark.asyncio
async def test_apply_scope_filter_query_compilation(db_session: AsyncSession) -> None:
    """PROVES: apply_scope_filter correctly generates where-clauses for ASSIGNED, OWN, SECTION, ALL scopes."""
    lab, tenant, sec_chem, sec_soil, pmap = await setup_tenant_topology(db_session, "filter_q")
    user, membership = await create_user_member(db_session, tenant, lab, "tech_q", is_admin=False)

    # Role with ASSIGNED view
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    sec_assign = UserSectionAssignment(
        tenant_id=tenant.id, membership_id=membership.id, section_id=sec_chem.id
    )
    role = Role(
        tenant_id=tenant.id, name="ScopeRole", code=f"SR_{uuid.uuid4().hex[:4]}", is_active=True
    )
    db_session.add_all([sec_assign, role])
    await db_session.flush()

    db_session.add(
        RolePermission(
            tenant_id=tenant.id, role_id=role.id, permission_id=pmap["Datasheets:view:assigned"].id
        )
    )
    db_session.add(
        RolePermission(
            tenant_id=tenant.id, role_id=role.id, permission_id=pmap["Datasheets:edit:own"].id
        )
    )
    db_session.add(
        RolePermission(
            tenant_id=tenant.id,
            role_id=role.id,
            permission_id=pmap["Datasheets:approve:assigned_section"].id,
        )
    )
    db_session.add(
        RolePermission(
            tenant_id=tenant.id, role_id=role.id, permission_id=pmap["Reports:view:all"].id
        )
    )
    db_session.add(UserRole(tenant_id=tenant.id, membership_id=membership.id, role_id=role.id))
    await db_session.commit()

    engine = get_permission_engine()
    perms = await engine.get_effective_permissions(
        db_session, membership.id, tenant.id, membership.permission_version, use_cache=False
    )
    context = AuthenticatedContext(user=user, membership=membership, session_id=uuid.uuid4())

    base_query = select(MockSampleModel).where(MockSampleModel.tenant_id == tenant.id)

    # 1. Scope ASSIGNED -> generates assigned_to_membership_id filter
    q_assigned = apply_scope_filter(
        base_query, MockSampleModel, context, perms, "Datasheets", "view"
    )
    sql_assigned = str(q_assigned.compile(compile_kwargs={"literal_binds": True}))
    assert "mock_sample_records.assigned_to_membership_id =" in sql_assigned
    assert str(membership.id) in sql_assigned or membership.id.hex in sql_assigned

    # 2. Scope OWN -> generates created_by_user_id filter
    q_own = apply_scope_filter(base_query, MockSampleModel, context, perms, "Datasheets", "edit")
    sql_own = str(q_own.compile(compile_kwargs={"literal_binds": True}))
    assert "mock_sample_records.created_by_user_id =" in sql_own
    assert str(user.id) in sql_own or user.id.hex in sql_own

    # 3. Scope SECTION -> generates section_id IN (...) filter
    q_sec = apply_scope_filter(base_query, MockSampleModel, context, perms, "Datasheets", "approve")
    sql_sec = str(q_sec.compile(compile_kwargs={"literal_binds": True}))
    assert "mock_sample_records.section_id IN (" in sql_sec
    assert str(sec_chem.id) in sql_sec or sec_chem.id.hex in sql_sec

    # 4. Scope ALL -> passes unmodified base query
    q_all = apply_scope_filter(base_query, MockSampleModel, context, perms, "Reports", "view")
    sql_all = str(q_all.compile(compile_kwargs={"literal_binds": True}))
    assert "mock_sample_records.assigned_to_membership_id =" not in sql_all
    assert "mock_sample_records.created_by_user_id =" not in sql_all

    # 5. Missing permission -> generates fail-closed (1 = 0)
    q_none = apply_scope_filter(base_query, MockSampleModel, context, perms, "Billing", "view")
    sql_none = str(q_none.compile(compile_kwargs={"literal_binds": True}))
    assert "1 = 0" in sql_none


@pytest.mark.asyncio
async def test_admin_protection_guards(db_session: AsyncSession) -> None:
    """PROVES: validate_admin_protection blocks self-revocation and prevents removing the last active admin."""
    lab, tenant, sec_chem, sec_soil, _ = await setup_tenant_topology(db_session, "guard")
    user_admin1, mem_admin1 = await create_user_member(
        db_session, tenant, lab, "admin1", is_admin=True
    )
    user_admin2, mem_admin2 = await create_user_member(
        db_session, tenant, lab, "admin2", is_admin=False
    )

    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    role_admin = Role(tenant_id=tenant.id, name="Lab Admin", code="LAB_ADMIN", is_active=True)
    db_session.add(role_admin)
    await db_session.flush()

    db_session.add(
        UserRole(tenant_id=tenant.id, membership_id=mem_admin1.id, role_id=role_admin.id)
    )
    await db_session.commit()

    # 1. Guard against self-revoking admin privileges
    with pytest.raises(ForbiddenError, match="cannot revoke your own"):
        await validate_admin_protection(
            db_session,
            tenant_id=tenant.id,
            actor_membership_id=mem_admin1.id,
            target_membership_id=mem_admin1.id,
            removing_admin_role=True,
        )

    # 2. Guard against removing the last active admin
    with pytest.raises(ForbiddenError, match="last active Laboratory Administrator"):
        await validate_admin_protection(
            db_session,
            tenant_id=tenant.id,
            actor_membership_id=mem_admin2.id,
            target_membership_id=mem_admin1.id,
            removing_admin_role=True,
        )

    # 3. If a second admin is granted LAB_ADMIN, removing one is permitted
    await db_session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
    db_session.add(
        UserRole(tenant_id=tenant.id, membership_id=mem_admin2.id, role_id=role_admin.id)
    )
    await db_session.commit()

    # Now removing admin1 by admin2 is permitted (does not raise)
    await validate_admin_protection(
        db_session,
        tenant_id=tenant.id,
        actor_membership_id=mem_admin2.id,
        target_membership_id=mem_admin1.id,
        removing_admin_role=True,
    )


@pytest.mark.asyncio
async def test_tenant_context_job_decorator(db_session: AsyncSession) -> None:
    """PROVES: Background job decorator enforces tenant_id and sets transaction-scoped RLS context."""
    test_tenant_id = uuid.uuid4()
    executed = False

    @tenant_context_job
    async def sample_background_job(*, session: AsyncSession, tenant_id: uuid.UUID) -> str:
        nonlocal executed
        executed = True
        # Verify that PostgreSQL setting is bound to test_tenant_id
        active_setting = await get_current_tenant_setting(session)
        assert active_setting == str(test_tenant_id)
        return "SUCCESS"

    result = await sample_background_job(tenant_id=test_tenant_id)
    assert result == "SUCCESS"
    assert executed is True

    # Missing tenant_id must raise ValueError immediately
    with pytest.raises(ValueError, match="without mandatory tenant_id"):
        await sample_background_job(tenant_id=None)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_effective_permissions_api_endpoint(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """PROVES: GET /api/v1/lab/access-control/effective-permissions returns formatted permission topology."""
    from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service

    lab, tenant, sec_chem, _, _ = await setup_tenant_topology(db_session, "api_perm")
    user, membership = await create_user_member(db_session, tenant, lab, "api_user", is_admin=True)

    jwt_service = get_jwt_service()
    token = jwt_service.create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_version=membership.permission_version,
    )

    resp = await client.get(
        "/api/v1/lab/access-control/effective-permissions",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_admin"] is True
    assert data["membership_id"] == str(membership.id)
    assert "User Management" in data["modules"]
    assert data["modules"]["User Management"]["configure"]["granted"] is True

    # Test catalogue endpoint
    cat_resp = await client.get(
        "/api/v1/lab/permissions",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert cat_resp.status_code == 200
    cat_data = cat_resp.json()
    assert cat_data["total"] > 0
    assert any(p["code"] == "Datasheets:view:assigned" for p in cat_data["permissions"])
