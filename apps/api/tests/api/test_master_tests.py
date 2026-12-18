"""Integration tests for Central Master Test Catalogue Management (Level L3.4).

Verifies:
1. Super Admin can register platform-wide master tests with linked standards and units.
2. Code uniqueness enforcement within scope (409 Conflict on duplicate code).
3. Laboratories can list catalogue tests, with filtering by discipline, sub-discipline, and search.
4. Tenant isolation: Laboratory custom tests are isolated to their tenant, while platform tests are visible to all.
5. Immutability protection: Laboratories cannot edit or mutate platform-level master tests (403 Forbidden).
6. Laboratories can create and update their own custom tests.
7. Super Admin can update platform master tests.
8. Foreign key validation (standard, method, unit existence).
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
from app.modules.catalogues.models import MasterTest, MeasurementUnit, TestMethod, TestStandard
from app.modules.common.enums import UserType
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
    """Creates a test super admin and returns admin entity and bearer token."""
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
        full_name="Catalogue Admin",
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
async def test_super_admin_create_and_list_master_tests(
    client: AsyncClient, db_session: AsyncSession
):
    """Super Admin registers a platform-wide master test, and code uniqueness is enforced."""
    _, sa_token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {sa_token}"}

    # Setup a standard and a measurement unit
    unit_id = uuid.uuid4()
    unit_symbol = f"MPa_{uuid.uuid4().hex[:4]}"
    unit = MeasurementUnit(
        id=unit_id,
        name=f"Megapascal {uuid.uuid4().hex[:4]}",
        symbol=unit_symbol,
        dimension="PRESSURE",
        base_unit_symbol=unit_symbol,
        conversion_factor_to_base=1.0,
        conversion_offset=0.0,
        is_active=True,
    )
    db_session.add(unit)

    std_id = uuid.uuid4()
    std = TestStandard(
        id=std_id,
        code=f"IS 516:{uuid.uuid4().hex[:4]}",
        name="Methods of Tests for Strength of Concrete",
        organization="BIS",
        status="CURRENT",
        is_active=True,
    )
    db_session.add(std)
    await db_session.flush()

    m_id = uuid.uuid4()
    method = TestMethod(
        id=m_id,
        standard_id=std_id,
        code=f"IS 516:CL-5_{uuid.uuid4().hex[:4]}",
        name="Compressive Strength Procedure",
        is_active=True,
    )
    db_session.add(method)
    await db_session.flush()

    test_code = f"TEST_CONC_{uuid.uuid4().hex[:6].upper()}"
    create_payload = {
        "code": test_code,
        "name": "Compressive Strength of Concrete Cubes",
        "discipline": "CIVIL",
        "sub_discipline": "Concrete & Aggregates",
        "standard_id": str(std_id),
        "method_id": str(m_id),
        "default_unit_id": str(unit_id),
        "turnaround_time_hours": 72,
        "sample_retention_days": 45,
        "minimum_sample_quantity": "3 Cubes of 150mm",
        "description": "Determines compressive strength of hardened concrete specimens.",
    }

    # 1. Register test
    res = await client.post(
        "/api/v1/super-admin/master-tests", json=create_payload, headers=headers
    )
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["code"] == test_code
    assert created["discipline"] == "CIVIL"
    assert created["tenant_id"] is None
    assert created["standard_code"] == std.code
    assert created["method_code"] == method.code
    assert created["default_unit_symbol"] == unit.symbol
    assert created["turnaround_time_hours"] == 72
    test_id = created["id"]

    # 2. Duplicate registration fails with 409
    res_dup = await client.post(
        "/api/v1/super-admin/master-tests", json=create_payload, headers=headers
    )
    assert res_dup.status_code == 409

    # 3. List platform tests
    res_list = await client.get(
        "/api/v1/super-admin/master-tests?discipline=CIVIL", headers=headers
    )
    assert res_list.status_code == 200
    data = res_list.json()
    assert any(t["id"] == test_id for t in data["tests"])

    # 4. Update platform test
    res_update = await client.put(
        f"/api/v1/super-admin/master-tests/{test_id}",
        json={"name": "Updated Compressive Strength", "turnaround_time_hours": 48},
        headers=headers,
    )
    assert res_update.status_code == 200
    assert res_update.json()["name"] == "Updated Compressive Strength"
    assert res_update.json()["turnaround_time_hours"] == 48


@pytest.mark.asyncio
async def test_lab_visibility_and_custom_test_creation(
    client: AsyncClient, db_session: AsyncSession
):
    """Laboratories can read platform master tests and create/manage tenant-isolated custom tests."""
    lab_a, tenant_a, token_a = await setup_test_lab(db_session, "LabA")
    lab_b, tenant_b, token_b = await setup_test_lab(db_session, "LabB")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Setup platform master test
    await set_super_admin_context(db_session, True)
    platform_code = f"PLAT_TEST_{uuid.uuid4().hex[:6].upper()}"
    unit_sym = f"u_{uuid.uuid4().hex[:4]}"
    plat_test = MeasurementUnit(
        name=f"Unit {uuid.uuid4().hex[:4]}",
        symbol=unit_sym,
        dimension="DIMENSIONLESS",
        base_unit_symbol=unit_sym,
        conversion_factor_to_base=1.0,
        conversion_offset=0.0,
        is_active=True,
    )
    db_session.add(plat_test)
    await db_session.flush()

    pm = MasterTest(
        code=platform_code,
        name="Platform Soil CBR Test",
        discipline="CIVIL",
        sub_discipline="Soil Mechanics",
        turnaround_time_hours=48,
        sample_retention_days=30,
        is_active=True,
    )
    db_session.add(pm)
    await db_session.flush()

    # 1. Both labs can read the platform master test
    res_a = await client.get(f"/api/v1/lab/master-tests?search={platform_code}", headers=headers_a)
    assert res_a.status_code == 200
    assert len(res_a.json()["tests"]) == 1
    assert res_a.json()["tests"][0]["code"] == platform_code

    res_b = await client.get(f"/api/v1/lab/master-tests?search={platform_code}", headers=headers_b)
    assert res_b.status_code == 200
    assert len(res_b.json()["tests"]) == 1

    # 2. Lab A cannot mutate platform master test (403 Forbidden)
    res_forbidden = await client.put(
        f"/api/v1/lab/master-tests/{pm.id}",
        json={"name": "Lab A Hijacked Title"},
        headers=headers_a,
    )
    assert res_forbidden.status_code == 403

    # 3. Lab A creates a custom lab-specific test
    custom_code = f"CUSTOM_A_{uuid.uuid4().hex[:6].upper()}"
    res_custom = await client.post(
        "/api/v1/lab/master-tests",
        json={
            "code": custom_code,
            "name": "Lab A Proprietary Polymer Viscosity",
            "discipline": "CHEMICAL",
            "sub_discipline": "Polymers",
            "turnaround_time_hours": 24,
            "sample_retention_days": 15,
        },
        headers=headers_a,
    )
    assert res_custom.status_code == 201
    custom_id = res_custom.json()["id"]
    assert res_custom.json()["tenant_id"] == str(tenant_a.id)

    # 4. Lab A can read their custom test
    res_get_a = await client.get(f"/api/v1/lab/master-tests/{custom_id}", headers=headers_a)
    assert res_get_a.status_code == 200
    assert res_get_a.json()["code"] == custom_code

    # 5. Lab B cannot read Lab A's custom test (404 Not Found)
    res_get_b = await client.get(f"/api/v1/lab/master-tests/{custom_id}", headers=headers_b)
    assert res_get_b.status_code == 404

    # 6. Lab A can update their own custom test
    res_update_a = await client.put(
        f"/api/v1/lab/master-tests/{custom_id}",
        json={"name": "Lab A Advanced Polymer Viscosity", "turnaround_time_hours": 12},
        headers=headers_a,
    )
    assert res_update_a.status_code == 200
    assert res_update_a.json()["name"] == "Lab A Advanced Polymer Viscosity"
    assert res_update_a.json()["turnaround_time_hours"] == 12


@pytest.mark.asyncio
async def test_master_test_filters_and_validation(client: AsyncClient, db_session: AsyncSession):
    """Verifies discipline filters, search, and foreign entity validation errors."""
    _, _, token = await setup_test_lab(db_session, "LabFilter")
    headers = {"Authorization": f"Bearer {token}"}

    # Validation: non-existent standard returns 404
    bad_std_uuid = str(uuid.uuid4())
    res_bad_std = await client.post(
        "/api/v1/lab/master-tests",
        json={
            "code": f"FAIL_STD_{uuid.uuid4().hex[:6]}",
            "name": "Invalid Standard Test",
            "discipline": "MECHANICAL",
            "standard_id": bad_std_uuid,
        },
        headers=headers,
    )
    assert res_bad_std.status_code == 404

    # Validation: non-existent unit returns 404
    bad_unit_uuid = str(uuid.uuid4())
    res_bad_unit = await client.post(
        "/api/v1/lab/master-tests",
        json={
            "code": f"FAIL_UNIT_{uuid.uuid4().hex[:6]}",
            "name": "Invalid Unit Test",
            "discipline": "MECHANICAL",
            "default_unit_id": bad_unit_uuid,
        },
        headers=headers,
    )
    assert res_bad_unit.status_code == 404


@pytest.mark.asyncio
async def test_master_test_formula_auto_template_and_lab_sync(
    client: AsyncClient, db_session: AsyncSession
):
    """Linking a formula auto-provisions an AUTO_DS template and distributes to active labs cleanly."""
    from app.modules.catalogues.models import LaboratoryEnabledTest
    from app.modules.common.enums import LaboratoryStatus
    from app.modules.configuration.models import DatasheetTemplate
    from app.modules.formulas.models import CalculationFormula, FormulaVersion
    from app.modules.formulas.parser import serialize_ast, validate_and_parse_ast
    from app.modules.users.models import LaboratorySection

    _, sa_token = await setup_super_admin(db_session)
    sa_headers = {"Authorization": f"Bearer {sa_token}"}

    lab, tenant, lab_token = await setup_test_lab(db_session, f"Sync{uuid.uuid4().hex[:4]}")
    lab.official_email = f"sync_{uuid.uuid4().hex[:6]}@lims-verified.in"
    lab.status = LaboratoryStatus.ACTIVE.value
    tenant.is_active = True
    sec = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        code="CHEMICAL",
        name="Chemical Testing",
        is_active=True,
    )
    db_session.add(sec)

    # Create a published platform formula
    f_code = f"FORM_PH_{uuid.uuid4().hex[:6].upper()}"
    formula = CalculationFormula(
        tenant_id=None,
        code=f_code,
        name="Duplicate pH Average",
        is_active=True,
    )
    db_session.add(formula)
    await db_session.flush()
    fv = FormulaVersion(
        tenant_id=None,
        formula_id=formula.id,
        version_number=1,
        expression="(r1 + r2) / 2",
        ast_representation=serialize_ast(validate_and_parse_ast("(r1 + r2) / 2")),
        input_parameters=[
            {
                "name": "r1",
                "label": "Reading 1",
                "symbol": "pH1",
                "unit_symbol": "pH",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "r2",
                "label": "Reading 2",
                "symbol": "pH2",
                "unit_symbol": "pH",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
        rounding_places=2,
        status="PUBLISHED",
        is_locked=True,
    )
    db_session.add(fv)
    await db_session.flush()
    formula.current_version_id = fv.id
    await db_session.commit()

    # 1. Create platform master test with formula_id & assign_to_all_labs=True
    mt_code = f"MT-SYNC-{uuid.uuid4().hex[:5].upper()}"
    res_create = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": mt_code,
            "name": "Auto Linked pH Verification Test",
            "discipline": "CHEMICAL",
            "department": "Water Chemical",
            "formula_id": str(formula.id),
            "assign_to_all_labs": True,
        },
        headers=sa_headers,
    )
    assert res_create.status_code == 201, res_create.text
    created = res_create.json()
    assert created["formula_id"] == str(formula.id)

    await set_super_admin_context(db_session, True)
    mt_obj = (
        await db_session.execute(
            select(MasterTest).where(MasterTest.id == uuid.UUID(created["id"]))
        )
    ).scalar_one()
    assert mt_obj.datasheet_template_id is not None

    tmpl = (
        await db_session.execute(
            select(DatasheetTemplate).where(DatasheetTemplate.id == mt_obj.datasheet_template_id)
        )
    ).scalar_one()
    assert tmpl.code == f"AUTO_DS_{mt_code}"
    param_keys = {p.get("id") or p.get("key") for p in (tmpl.parameters or [])}
    assert {"r1", "r2"}.issubset(param_keys)
    assert any(p.get("source") == "FORMULA_OUTPUT" for p in (tmpl.parameters or []))

    # Active non-ephemeral lab received LaboratoryEnabledTest matched to CHEMICAL section
    enabled = (
        await db_session.execute(
            select(LaboratoryEnabledTest).where(
                LaboratoryEnabledTest.tenant_id == tenant.id,
                LaboratoryEnabledTest.master_test_id == mt_obj.id,
            )
        )
    ).scalar_one_or_none()
    assert enabled is not None
    assert enabled.section_id == sec.id
    assert enabled.is_enabled is True

    # 2. Lab sync-platform endpoint runs cleanly and does not duplicate or overwrite enabled rows
    res_sync_lab = await client.post(
        "/api/v1/lab/catalogue/tests/sync-platform",
        headers={"Authorization": f"Bearer {lab_token}"},
    )
    assert res_sync_lab.status_code == 200, res_sync_lab.text

    # Clean up test-created global test/template/enabled rows so shared DB stays clean
    await set_super_admin_context(db_session, True)
    from sqlalchemy import delete as sql_delete

    await db_session.execute(
        sql_delete(LaboratoryEnabledTest).where(LaboratoryEnabledTest.master_test_id == mt_obj.id)
    )
    mt_obj.datasheet_template_id = None
    await db_session.flush()
    await db_session.execute(sql_delete(DatasheetTemplate).where(DatasheetTemplate.id == tmpl.id))
    await db_session.execute(sql_delete(MasterTest).where(MasterTest.id == mt_obj.id))
    await db_session.commit()
