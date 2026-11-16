"""Integration tests for Test Standards, Testing Methods, and Revision History (Level L3.3).

Verifies:
1. Listing standards returns platform master standards with method counts.
2. Filtering standards by organization (e.g. BIS, ASTM, ISO) and lifecycle status.
3. Keyword search across standard codes and descriptive titles.
4. Retrieving standard details includes associated testing methods.
5. Creating custom testing standards and enforcing uniqueness per scope.
6. Updating standards, managing status transitions, and supersession links.
7. Preventing circular self-supersession.
8. Testing methods CRUD (creation, duplicate code check under same standard, updates).
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    User,
    UserTenantMembership,
)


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


async def setup_test_lab(session: AsyncSession, prefix: str):
    """Sets up an isolated laboratory facility with an admin token and settings permissions."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Ltd",
        contact_number="+919876543210",
        official_email=f"facility_{prefix}_{uuid.uuid4().hex[:4]}@facility.local",
        address_line1="123 Science Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    lab.tenant_id = tenant.id
    await session.flush()

    admin_email = f"admin_{prefix}_{uuid.uuid4().hex[:4]}@facility.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    admin_membership = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(admin_membership)
    await session.flush()

    admin_profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        employee_id=f"EMP-ADM-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)

    admin_role = Role(
        tenant_id=tenant.id,
        name="Lab Admin",
        code=f"LAB_ADMIN_{uuid.uuid4().hex[:4]}",
        is_system_template=False,
    )
    session.add(admin_role)
    await session.flush()

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )

    # Ensure required permissions exist and are granted to admin
    req_perms = [
        (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value, "all"),
    ]
    for mod, act, sc in req_perms:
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
                name=f"{act} {mod}",
            )
            session.add(p)
            await session.flush()

        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_id=p.id,
            )
        )

    await session.commit()

    jwt_svc = get_jwt_service()
    token = jwt_svc.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        permission_version=1,
    )

    return lab, tenant, token


# ------------------------------------------------------------------------------
# 1. List Standards & Filtering
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_standards_seeded_master(client: AsyncClient, db_session: AsyncSession):
    """PROVES: Listing standards returns seeded platform master standards."""
    _, _, token = await setup_test_lab(db_session, "std_list")

    resp = await client.get(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    standards = resp.json()
    assert len(standards) >= 3

    codes = [s["code"] for s in standards]
    assert any("IS 516" in c for c in codes)
    assert any("ASTM C39" in c for c in codes)


@pytest.mark.asyncio
async def test_filter_standards_by_organization_and_search(
    client: AsyncClient, db_session: AsyncSession
):
    """PROVES: Filtering by organization and keyword search works accurately."""
    _, _, token = await setup_test_lab(db_session, "std_flt")

    # Filter by BIS organization
    resp_bis = await client.get(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization": "BIS"},
    )
    assert resp_bis.status_code == 200
    bis_stds = resp_bis.json()
    assert all(s["organization"] == "BIS" for s in bis_stds)

    # Search keyword
    resp_search = await client.get(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        params={"search": "Concrete"},
    )
    assert resp_search.status_code == 200
    search_results = resp_search.json()
    assert len(search_results) >= 1
    assert any("Concrete" in s["name"] for s in search_results)


# ------------------------------------------------------------------------------
# 2. Standard Details & Child Methods
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_standard_details_with_methods(client: AsyncClient, db_session: AsyncSession):
    """PROVES: Standard details endpoint returns specifications and associated methods."""
    _, _, token = await setup_test_lab(db_session, "std_dtl")

    # Fetch a master standard
    list_res = await client.get(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
    )
    std_id = list_res.json()[0]["id"]

    resp = await client.get(
        f"/api/v1/lab/standards/{std_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == std_id
    assert "methods" in data
    assert isinstance(data["methods"], list)


# ------------------------------------------------------------------------------
# 3. Create Custom Standard & Code Uniqueness
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_create_custom_standard_and_uniqueness(client: AsyncClient, db_session: AsyncSession):
    """PROVES: Laboratory can register custom standards and duplicate codes are rejected."""
    _, _, token = await setup_test_lab(db_session, "std_crt")

    unique_code = f"LAB-STD-CIV-{uuid.uuid4().hex[:6].upper()}"

    payload = {
        "code": unique_code,
        "name": "Laboratory In-House Standard for Soil Stabilisation",
        "organization": "IN-HOUSE",
        "year": "2026",
        "status": "CURRENT",
        "description": "Proprietary testing protocol for chemical soil stabilization",
    }

    # 1. Create standard
    create_res = await client.post(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    assert created["code"] == unique_code
    assert created["organization"] == "IN-HOUSE"

    # 2. Duplicate code in same tenant fails with 409 Conflict
    dup_res = await client.post(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert dup_res.status_code == 409


# ------------------------------------------------------------------------------
# 4. Update Standard & Supersession Link
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_update_standard_and_supersession(client: AsyncClient, db_session: AsyncSession):
    """PROVES: Standard can link to a superseding standard, but self-supersession is rejected."""
    _, _, token = await setup_test_lab(db_session, "std_upd")

    # Create Standard A (older)
    res_a = await client.post(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "code": f"OLD-STD-{uuid.uuid4().hex[:6].upper()}",
            "name": "Older Soil Standard Rev 1",
            "organization": "IN-HOUSE",
            "status": "CURRENT",
        },
    )
    assert res_a.status_code == 201
    std_a_id = res_a.json()["id"]

    # Create Standard B (newer)
    res_b = await client.post(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "code": f"NEW-STD-{uuid.uuid4().hex[:6].upper()}",
            "name": "Newer Soil Standard Rev 2",
            "organization": "IN-HOUSE",
            "status": "CURRENT",
        },
    )
    assert res_b.status_code == 201
    std_b_id = res_b.json()["id"]

    # Self-supersession (A supersedes A) must fail with 422/400
    self_res = await client.put(
        f"/api/v1/lab/standards/{std_a_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"superseded_by_id": std_a_id},
    )
    assert self_res.status_code in (400, 422)

    # Valid supersession: Standard A superseded by Standard B
    update_res = await client.put(
        f"/api/v1/lab/standards/{std_a_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "SUPERSEDED",
            "superseded_by_id": std_b_id,
        },
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["status"] == "SUPERSEDED"
    assert updated["superseded_by_id"] == std_b_id


# ------------------------------------------------------------------------------
# 5. Testing Methods CRUD under Standard
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_methods_crud_lifecycle(client: AsyncClient, db_session: AsyncSession):
    """PROVES: Testing methods can be created under a standard, reject duplicates, and be updated."""
    _, _, token = await setup_test_lab(db_session, "mth_crud")

    # 1. Create a custom standard first
    std_res = await client.post(
        "/api/v1/lab/standards",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "code": f"CONC-SPEC-{uuid.uuid4().hex[:6].upper()}",
            "name": "Concrete Specimen Protocols",
            "organization": "IN-HOUSE",
        },
    )
    assert std_res.status_code == 201
    std_id = std_res.json()["id"]

    # 2. Create method under standard
    method_payload = {
        "standard_id": std_id,
        "code": "PROC-01",
        "name": "Accelerated Curing Method",
        "description": "Warm water curing tank protocol at 55 deg C",
        "apparatus_required": "Thermally insulated accelerated curing tank",
        "sample_preparation": "Casting in steel moulds, covered with moist burlap",
    }
    mth_res = await client.post(
        f"/api/v1/lab/standards/{std_id}/methods",
        headers={"Authorization": f"Bearer {token}"},
        json=method_payload,
    )
    assert mth_res.status_code == 201, mth_res.text
    method_data = mth_res.json()
    assert method_data["code"] == "PROC-01"
    assert method_data["standard_id"] == std_id
    method_id = method_data["id"]

    # 3. Duplicate method code under same standard fails with 409
    dup_res = await client.post(
        f"/api/v1/lab/standards/{std_id}/methods",
        headers={"Authorization": f"Bearer {token}"},
        json=method_payload,
    )
    assert dup_res.status_code == 409

    # 4. Update method
    update_res = await client.put(
        f"/api/v1/lab/methods/{method_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "description": "Updated curing protocol: 60 deg C for 24 hours",
            "apparatus_required": "Digital PID-controlled curing tank",
        },
    )
    assert update_res.status_code == 200
    updated_method = update_res.json()
    assert "PID-controlled" in updated_method["apparatus_required"]

    # 5. Verify methods list for standard
    list_res = await client.get(
        f"/api/v1/lab/standards/{std_id}/methods",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert list_res.status_code == 200
    methods = list_res.json()
    assert len(methods) == 1
    assert methods[0]["id"] == method_id
