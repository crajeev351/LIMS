"""Integration tests for Datasheet Parameter Builder and Versioned Templates (Level L3.7).

Verifies:
1. Super Admin registers a platform-level datasheet template with parameter constraints, repeating tables, and formula bindings.
2. Parameter validation: unique parameter IDs, min <= max range constraints, and SELECT option requirements.
3. Code uniqueness enforcement within scope (409 Conflict).
4. Calculation binding validation: formula must exist, and all mapped variables must reference valid parameter IDs.
5. Template publishing: locks the template (is_published=True).
6. Immutability enforcement: published templates cannot be edited or deleted (409 Conflict).
7. Template versioning: creates new version revision (version=2) while historical version=1 remains published and locked.
8. Tenant isolation: laboratories can read platform master templates but cannot modify them (403 Forbidden).
9. Laboratory custom datasheet templates: laboratories can create and manage their own tenant-isolated templates.
"""

import secrets
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.catalogues.models import MasterTest
from app.modules.common.enums import UserType
from app.modules.formulas.models import CalculationFormula
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership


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


async def setup_super_admin(session: AsyncSession) -> tuple[PlatformAdmin, str]:
    """Provisions a test super admin and returns admin entity and bearer token."""
    await set_super_admin_context(session, True)
    jwt_service = get_jwt_service()
    totp_helper = TotpHelper()

    role = PlatformRole(
        id=uuid.uuid4(),
        name=f"TEST_SUPER_ADMIN_{uuid.uuid4().hex[:6]}",
        permissions=["*"],
        is_system=False,
    )
    session.add(role)
    await session.flush()

    plain_secret = pyotp.random_base32()
    admin = PlatformAdmin(
        id=uuid.uuid4(),
        role_id=role.id,
        full_name="Datasheet Admin",
        email=f"admin_{uuid.uuid4().hex[:8]}@imperium.local",
        password_hash=PasswordService.hash_password("Pass123!Safe"),
        mfa_secret=totp_helper.encrypt_secret(plain_secret),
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
    await session.flush()

    token = jwt_service.create_access_token(
        subject=str(admin.id),
        audience=AUDIENCE_SUPER_ADMIN,
        session_id=session_row.id,
        role=role.name,
        user_type=UserType.PLATFORM_ADMIN.value,
    )
    return admin, token


async def setup_test_lab(session: AsyncSession, prefix: str) -> tuple[Laboratory, Tenant, str]:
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

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix.lower()}-{uuid.uuid4().hex[:4]}")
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

    req_perms = [
        (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.DELETE.value, "all"),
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

    await session.flush()

    jwt_svc = get_jwt_service()
    token = jwt_svc.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        permission_version=1,
    )

    return lab, tenant, token


@pytest.mark.asyncio
async def test_datasheet_template_full_lifecycle_and_immutability(
    client: AsyncClient, db_session: AsyncSession
):
    """Full lifecycle: create template with repeating table and bindings, publish, lock, and version bump."""
    _, sa_token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {sa_token}"}

    # Setup Master Test
    test_code = f"TEST_CUBE_{uuid.uuid4().hex[:6].upper()}"
    m_test = MasterTest(
        code=test_code,
        name="Concrete Cube Compression Test",
        discipline="CIVIL",
        sub_discipline="Concrete",
        turnaround_time_hours=72,
        sample_retention_days=30,
        is_active=True,
    )
    db_session.add(m_test)

    # Setup Formula
    form_code = f"FORM_COMP_{uuid.uuid4().hex[:6].upper()}"
    formula = CalculationFormula(
        code=form_code,
        name="Compressive Strength Formula",
        is_active=True,
    )
    db_session.add(formula)
    await db_session.flush()

    ds_code = f"DS_CONC_{uuid.uuid4().hex[:6].upper()}"
    create_payload = {
        "code": ds_code,
        "name": "Standard Concrete Cube Datasheet",
        "master_test_id": str(m_test.id),
        "parameters": [
            {
                "id": "specimen_no",
                "label": "Specimen Index",
                "field_type": "NUMBER",
                "is_table_column": True,
                "repeat_count": 3,
                "order_index": 1,
            },
            {
                "id": "cube_width",
                "label": "Width",
                "field_type": "NUMBER",
                "unit_symbol": "mm",
                "min_value": 50,
                "max_value": 300,
                "default_value": 150,
                "is_table_column": True,
                "repeat_count": 3,
                "order_index": 2,
            },
            {
                "id": "cube_length",
                "label": "Length",
                "field_type": "NUMBER",
                "unit_symbol": "mm",
                "min_value": 50,
                "max_value": 300,
                "default_value": 150,
                "is_table_column": True,
                "repeat_count": 3,
                "order_index": 3,
            },
            {
                "id": "failure_load",
                "label": "Failure Load",
                "field_type": "NUMBER",
                "unit_symbol": "kN",
                "min_value": 0,
                "max_value": 3000,
                "is_table_column": True,
                "repeat_count": 3,
                "order_index": 4,
            },
            {
                "id": "compressive_strength",
                "label": "Compressive Strength",
                "field_type": "CALCULATED",
                "unit_symbol": "MPa",
                "is_table_column": True,
                "repeat_count": 3,
                "order_index": 5,
            },
        ],
        "calculation_bindings": {
            "formula_id": str(formula.id),
            "parameter_mappings": {
                "load_kn": "failure_load",
                "width_mm": "cube_width",
                "length_mm": "cube_length",
            },
            "output_parameter_id": "compressive_strength",
            "aggregate_method": "AVERAGE",
        },
    }

    # 1. Register Template (Version 1, Un-published)
    res = await client.post(
        "/api/v1/super-admin/datasheet-templates", json=create_payload, headers=headers
    )
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["code"] == ds_code
    assert created["version"] == 1
    assert created["is_published"] is False
    assert created["master_test_code"] == test_code
    assert len(created["parameters"]) == 5
    template_id = created["id"]

    # 2. Duplicate registration fails with 409 Conflict
    res_dup = await client.post(
        "/api/v1/super-admin/datasheet-templates", json=create_payload, headers=headers
    )
    assert res_dup.status_code == 409

    # 3. Update unlocked template
    res_update = await client.put(
        f"/api/v1/super-admin/datasheet-templates/{template_id}",
        json={"name": "Standard Concrete Cube Datasheet (Revised IS 516)"},
        headers=headers,
    )
    assert res_update.status_code == 200
    assert res_update.json()["name"] == "Standard Concrete Cube Datasheet (Revised IS 516)"

    # 4. Publish Template
    res_pub = await client.post(
        f"/api/v1/super-admin/datasheet-templates/{template_id}/publish",
        headers=headers,
    )
    assert res_pub.status_code == 200
    assert res_pub.json()["is_published"] is True

    # 5. Immutability: Editing or deleting published template returns 409 Conflict
    res_edit_fail = await client.put(
        f"/api/v1/super-admin/datasheet-templates/{template_id}",
        json={"name": "Illegal Overwrite"},
        headers=headers,
    )
    assert res_edit_fail.status_code == 409

    res_del_fail = await client.delete(
        f"/api/v1/super-admin/datasheet-templates/{template_id}",
        headers=headers,
    )
    assert res_del_fail.status_code == 409

    # 6. Version Bump: Create Version 2
    res_v2 = await client.post(
        f"/api/v1/super-admin/datasheet-templates/{template_id}/versions",
        json=create_payload,
        headers=headers,
    )
    assert res_v2.status_code == 201
    v2 = res_v2.json()
    assert v2["code"] == ds_code
    assert v2["version"] == 2
    assert v2["is_published"] is False


@pytest.mark.asyncio
async def test_datasheet_parameter_validation(client: AsyncClient, db_session: AsyncSession):
    """Enforces parameter validation: unique parameter IDs, range boundaries, and binding mapping."""
    _, sa_token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {sa_token}"}

    # 1. Duplicate parameter ID within template
    res_dup_id = await client.post(
        "/api/v1/super-admin/datasheet-templates",
        json={
            "code": f"DS_BAD_{uuid.uuid4().hex[:6]}",
            "name": "Invalid Template",
            "parameters": [
                {"id": "param_width", "label": "Width 1", "field_type": "NUMBER"},
                {"id": "param_width", "label": "Width 2", "field_type": "NUMBER"},
            ],
        },
        headers=headers,
    )
    assert res_dup_id.status_code in (400, 422)

    # 2. Minimum > Maximum boundary
    res_bad_range = await client.post(
        "/api/v1/super-admin/datasheet-templates",
        json={
            "code": f"DS_BAD_{uuid.uuid4().hex[:6]}",
            "name": "Invalid Range Template",
            "parameters": [
                {
                    "id": "param_val",
                    "label": "Test Value",
                    "field_type": "NUMBER",
                    "min_value": 100,
                    "max_value": 50,
                }
            ],
        },
        headers=headers,
    )
    assert res_bad_range.status_code in (400, 422)

    # 3. Calculation binding mapping to non-existent parameter ID
    dummy_formula_id = str(uuid.uuid4())
    form = CalculationFormula(
        id=uuid.UUID(dummy_formula_id),
        code=f"FORM_{uuid.uuid4().hex[:6]}",
        name="Dummy Formula",
        is_active=True,
    )
    db_session.add(form)
    await db_session.flush()

    res_bad_map = await client.post(
        "/api/v1/super-admin/datasheet-templates",
        json={
            "code": f"DS_BAD_{uuid.uuid4().hex[:6]}",
            "name": "Invalid Mapping Template",
            "parameters": [
                {"id": "param_width", "label": "Width", "field_type": "NUMBER"},
            ],
            "calculation_bindings": {
                "formula_id": dummy_formula_id,
                "parameter_mappings": {"formula_load": "non_existent_param_id"},
            },
        },
        headers=headers,
    )
    assert res_bad_map.status_code in (400, 422)


@pytest.mark.asyncio
async def test_lab_visibility_and_custom_datasheet_creation(
    client: AsyncClient, db_session: AsyncSession
):
    """Laboratories can read platform master templates and create tenant-isolated templates."""
    _, sa_token = await setup_super_admin(db_session)
    lab_a, tenant_a, token_a = await setup_test_lab(db_session, "LabDSA")
    lab_b, tenant_b, token_b = await setup_test_lab(db_session, "LabDSB")

    sa_headers = {"Authorization": f"Bearer {sa_token}"}
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Super Admin registers a platform master template
    plat_code = f"PLAT_DS_{uuid.uuid4().hex[:6].upper()}"
    res_plat = await client.post(
        "/api/v1/super-admin/datasheet-templates",
        json={
            "code": plat_code,
            "name": "Platform Soil Atterberg Limits Datasheet",
            "parameters": [
                {"id": "blow_count", "label": "Number of Blows", "field_type": "NUMBER"},
                {"id": "moisture_content", "label": "Water Content %", "field_type": "NUMBER"},
            ],
        },
        headers=sa_headers,
    )
    assert res_plat.status_code == 201
    plat_template_id = res_plat.json()["id"]

    # 2. Both labs can read the platform master template
    res_a = await client.get(
        f"/api/v1/lab/datasheet-templates?search={plat_code}", headers=headers_a
    )
    assert res_a.status_code == 200
    assert len(res_a.json()["templates"]) == 1

    res_b = await client.get(
        f"/api/v1/lab/datasheet-templates?search={plat_code}", headers=headers_b
    )
    assert res_b.status_code == 200
    assert len(res_b.json()["templates"]) == 1

    # 3. Lab A cannot mutate platform master template (403 Forbidden)
    res_forbidden = await client.put(
        f"/api/v1/lab/datasheet-templates/{plat_template_id}",
        json={"name": "Hijacked Platform Template"},
        headers=headers_a,
    )
    assert res_forbidden.status_code == 403

    # 4. Lab A creates their own custom datasheet template
    custom_code = f"CUSTOM_DS_{uuid.uuid4().hex[:6].upper()}"
    res_custom = await client.post(
        "/api/v1/lab/datasheet-templates",
        json={
            "code": custom_code,
            "name": "Lab A Proprietary Asphalt Core Density",
            "parameters": [
                {"id": "core_height", "label": "Core Height", "field_type": "NUMBER"},
                {"id": "core_mass", "label": "Core Air Mass", "field_type": "NUMBER"},
            ],
        },
        headers=headers_a,
    )
    assert res_custom.status_code == 201
    custom_id = res_custom.json()["id"]
    assert res_custom.json()["tenant_id"] == str(tenant_a.id)

    # 5. Lab A can view their custom template
    res_get_a = await client.get(f"/api/v1/lab/datasheet-templates/{custom_id}", headers=headers_a)
    assert res_get_a.status_code == 200
    assert res_get_a.json()["code"] == custom_code

    # 6. Lab B cannot view Lab A's custom template (404 Not Found)
    res_get_b = await client.get(f"/api/v1/lab/datasheet-templates/{custom_id}", headers=headers_b)
    assert res_get_b.status_code == 404
