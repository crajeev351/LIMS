"""Integration tests for Formula Lifecycle, Versioning, and Sandbox Validation (Level L3.6).

Verifies:
1. Super Admin registers a platform master formula with initial Version 1 in DRAFT state.
2. Code uniqueness enforcement in scope (409 Conflict).
3. Ad-hoc sandbox execution and version-specific sandbox evaluation.
4. Sandbox execution advances status from DRAFT to SANDBOX_TESTED.
5. Updating an unlocked DRAFT version.
6. Approving and publishing a version: status becomes PUBLISHED, is_locked=True, current_version_id updated.
7. Strict Immutability: Published versions cannot be edited or deleted (409 Conflict).
8. Version bumping: Creating Version 2 (DRAFT) while Version 1 remains locked and pinned.
9. Publishing Version 2 updates current_version_id while preserving historical Version 1.
10. Tenant isolation: Laboratories can read platform master formulas, but cannot modify them (403 Forbidden).
11. Laboratories can create and manage their own tenant-isolated custom formulas.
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
from app.modules.catalogues.models import MeasurementUnit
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
        full_name="Formula Admin",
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
async def test_formula_full_lifecycle_and_version_immutability(
    client: AsyncClient, db_session: AsyncSession
):
    """Complete formula lifecycle: Draft -> Sandbox -> Publish -> Lock -> Version Bump -> Immutability."""
    _, sa_token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {sa_token}"}

    # Setup output measurement unit
    unit_sym = f"MPa_{uuid.uuid4().hex[:4]}"
    unit = MeasurementUnit(
        name=f"Megapascal {uuid.uuid4().hex[:4]}",
        symbol=unit_sym,
        dimension="PRESSURE",
        base_unit_symbol=unit_sym,
        conversion_factor_to_base=1.0,
        conversion_offset=0.0,
        is_active=True,
    )
    db_session.add(unit)
    await db_session.flush()

    formula_code = f"FORM_COMP_{uuid.uuid4().hex[:6].upper()}"
    create_payload = {
        "code": formula_code,
        "name": "Concrete Compressive Strength IS 516",
        "description": "Calculates compressive strength in MPa from load and cube dimensions.",
        "expression": "(load_kn * 1000) / (width_mm * length_mm)",
        "input_parameters": [
            {"name": "load_kn", "label": "Failure Load", "unit_symbol": "kN"},
            {"name": "width_mm", "label": "Cube Width", "unit_symbol": "mm", "default": 150},
            {"name": "length_mm", "label": "Cube Length", "unit_symbol": "mm", "default": 150},
        ],
        "output_unit_id": str(unit.id),
        "rounding_places": 2,
    }

    # 1. Register Formula (creates initial Version 1 in DRAFT state)
    res = await client.post("/api/v1/super-admin/formulas", json=create_payload, headers=headers)
    assert res.status_code == 201, res.text
    formula = res.json()
    assert formula["code"] == formula_code
    assert formula["tenant_id"] is None
    assert len(formula["versions"]) == 1

    v1 = formula["versions"][0]
    assert v1["version_number"] == 1
    assert v1["status"] == "DRAFT"
    assert v1["is_locked"] is False
    assert v1["output_unit_symbol"] == unit_sym
    formula_id = formula["id"]
    v1_id = v1["id"]

    # 2. Duplicate registration fails with 409 Conflict
    res_dup = await client.post(
        "/api/v1/super-admin/formulas", json=create_payload, headers=headers
    )
    assert res_dup.status_code == 409

    # 3. Ad-hoc Sandbox Run
    res_adhoc = await client.post(
        "/api/v1/super-admin/formulas/sandbox",
        json={
            "expression": "load * 2",
            "inputs": {"load": 50},
        },
        headers=headers,
    )
    assert res_adhoc.status_code == 200
    assert res_adhoc.json()["success"] is True
    assert res_adhoc.json()["result"] == "100"

    # 4. Version-Specific Sandbox Execution
    res_sb = await client.post(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v1_id}/sandbox",
        json={
            "inputs": {
                "load_kn": 450,
                "width_mm": 150,
                "length_mm": 150,
            }
        },
        headers=headers,
    )
    assert res_sb.status_code == 200
    sb_data = res_sb.json()
    assert sb_data["success"] is True
    assert sb_data["result"] == "20.00"

    # Status advances to SANDBOX_TESTED
    res_get = await client.get(f"/api/v1/super-admin/formulas/{formula_id}", headers=headers)
    assert res_get.json()["versions"][0]["status"] == "SANDBOX_TESTED"

    # 5. Update Draft Version (modifying description / rounding)
    res_update = await client.put(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v1_id}",
        json={"rounding_places": 3, "change_summary": "Updated precision to 3 places"},
        headers=headers,
    )
    assert res_update.status_code == 200
    assert res_update.json()["rounding_places"] == 3

    # 6. Publish Version 1
    res_pub = await client.post(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v1_id}/publish",
        json={"change_summary": "Initial verified release for IS 516 testing"},
        headers=headers,
    )
    assert res_pub.status_code == 200
    published_formula = res_pub.json()
    assert published_formula["current_version_id"] == v1_id
    pub_v1 = next(v for v in published_formula["versions"] if v["id"] == v1_id)
    assert pub_v1["status"] == "PUBLISHED"
    assert pub_v1["is_locked"] is True
    assert pub_v1["approved_at"] is not None

    # 7. Immutability: Editing or deleting published version is rejected with 409
    res_edit_locked = await client.put(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v1_id}",
        json={"rounding_places": 4},
        headers=headers,
    )
    assert res_edit_locked.status_code == 409

    res_del_locked = await client.delete(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v1_id}",
        headers=headers,
    )
    assert res_del_locked.status_code == 409

    # 8. Version Bump: Create Version 2 (DRAFT)
    res_v2 = await client.post(
        f"/api/v1/super-admin/formulas/{formula_id}/versions",
        json={
            "expression": "(load_kn * 1000) / (width_mm * length_mm) * correction_factor",
            "input_parameters": [
                {"name": "load_kn", "label": "Failure Load", "unit_symbol": "kN"},
                {"name": "width_mm", "label": "Cube Width", "unit_symbol": "mm"},
                {"name": "length_mm", "label": "Cube Length", "unit_symbol": "mm"},
                {"name": "correction_factor", "label": "Cylinder Correction", "default": 1.0},
            ],
            "rounding_places": 2,
            "change_summary": "Added correction_factor multiplier parameter",
        },
        headers=headers,
    )
    assert res_v2.status_code == 201
    v2 = res_v2.json()
    assert v2["version_number"] == 2
    assert v2["status"] == "DRAFT"
    assert v2["is_locked"] is False
    v2_id = v2["id"]

    # Current published version is still Version 1
    res_curr = await client.get(f"/api/v1/super-admin/formulas/{formula_id}", headers=headers)
    assert res_curr.json()["current_version_id"] == v1_id

    # 9. Publish Version 2
    res_pub_v2 = await client.post(
        f"/api/v1/super-admin/formulas/{formula_id}/versions/{v2_id}/publish",
        json={"change_summary": "Approved v2 with correction factor"},
        headers=headers,
    )
    assert res_pub_v2.status_code == 200
    assert res_pub_v2.json()["current_version_id"] == v2_id

    # Both Version 1 and Version 2 are preserved and locked
    all_versions = res_pub_v2.json()["versions"]
    assert len(all_versions) == 2
    assert all(v["is_locked"] is True for v in all_versions)


@pytest.mark.asyncio
async def test_lab_visibility_and_custom_formula_creation(
    client: AsyncClient, db_session: AsyncSession
):
    """Laboratories can read published platform formulas, but cannot modify them; laboratories can create tenant formulas."""
    _, sa_token = await setup_super_admin(db_session)
    lab_a, tenant_a, token_a = await setup_test_lab(db_session, "LabFormA")
    lab_b, tenant_b, token_b = await setup_test_lab(db_session, "LabFormB")

    sa_headers = {"Authorization": f"Bearer {sa_token}"}
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Super Admin registers and publishes a platform formula
    plat_code = f"PLAT_FORM_{uuid.uuid4().hex[:6].upper()}"
    res_plat = await client.post(
        "/api/v1/super-admin/formulas",
        json={
            "code": plat_code,
            "name": "Standard Aggregate Abrasion Value",
            "expression": "(sample_loss / total_mass) * 100",
            "input_parameters": [
                {"name": "sample_loss", "label": "Abrasion Loss Mass"},
                {"name": "total_mass", "label": "Initial Sample Mass"},
            ],
            "rounding_places": 2,
        },
        headers=sa_headers,
    )
    assert res_plat.status_code == 201
    plat_formula = res_plat.json()
    plat_id = plat_formula["id"]
    plat_v1_id = plat_formula["versions"][0]["id"]

    await client.post(
        f"/api/v1/super-admin/formulas/{plat_id}/versions/{plat_v1_id}/publish",
        headers=sa_headers,
    )

    # 2. Both Lab A and Lab B can view the platform formula
    res_list_a = await client.get(f"/api/v1/lab/formulas?search={plat_code}", headers=headers_a)
    assert res_list_a.status_code == 200
    assert len(res_list_a.json()["formulas"]) == 1

    res_list_b = await client.get(f"/api/v1/lab/formulas?search={plat_code}", headers=headers_b)
    assert res_list_b.status_code == 200
    assert len(res_list_b.json()["formulas"]) == 1

    # 3. Lab A cannot mutate platform formula (403 Forbidden)
    res_fail_v2 = await client.post(
        f"/api/v1/lab/formulas/{plat_id}/versions",
        json={
            "expression": "sample_loss + 10",
            "input_parameters": [{"name": "sample_loss"}],
        },
        headers=headers_a,
    )
    assert res_fail_v2.status_code == 403

    # 4. Lab A creates their own custom formula
    custom_code = f"CUSTOM_FORM_{uuid.uuid4().hex[:6].upper()}"
    res_custom = await client.post(
        "/api/v1/lab/formulas",
        json={
            "code": custom_code,
            "name": "Lab A Custom Tensile Yield Strength",
            "expression": "yield_load / initial_area",
            "input_parameters": [
                {"name": "yield_load", "label": "Yield Load"},
                {"name": "initial_area", "label": "Original Area"},
            ],
            "rounding_places": 2,
        },
        headers=headers_a,
    )
    assert res_custom.status_code == 201
    custom_formula = res_custom.json()
    custom_id = custom_formula["id"]
    assert custom_formula["tenant_id"] == str(tenant_a.id)

    # 5. Lab A can view their formula
    res_get_a = await client.get(f"/api/v1/lab/formulas/{custom_id}", headers=headers_a)
    assert res_get_a.status_code == 200
    assert res_get_a.json()["code"] == custom_code

    # 6. Lab B cannot view Lab A's custom formula (404 Not Found)
    res_get_b = await client.get(f"/api/v1/lab/formulas/{custom_id}", headers=headers_b)
    assert res_get_b.status_code == 404


@pytest.mark.asyncio
async def test_delete_formula_and_unlink_reflect(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies formula deletion cascades versions and unlinks from linked master tests."""
    admin, sa_token = await setup_super_admin(db_session)
    sa_headers = {"Authorization": f"Bearer {sa_token}"}

    # 1. Create a platform formula
    code = f"DEL_FORM_{uuid.uuid4().hex[:6].upper()}"
    res_create = await client.post(
        "/api/v1/super-admin/formulas",
        json={
            "code": code,
            "name": "Delete Test Formula",
            "expression": "(x * 10) / y",
            "input_parameters": [
                {"name": "x", "label": "X"},
                {"name": "y", "label": "Y"},
            ],
            "rounding_places": 2,
        },
        headers=sa_headers,
    )
    assert res_create.status_code == 201
    formula = res_create.json()
    formula_id = formula["id"]

    # 2. Link this formula to a master test
    mt_code = f"MT_{uuid.uuid4().hex[:6].upper()}"
    res_mt = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": mt_code,
            "name": "Linked Test For Formula Deletion",
            "discipline": "MECHANICAL",
            "default_turnaround_days": 5,
            "formula_id": formula_id,
        },
        headers=sa_headers,
    )
    assert res_mt.status_code == 201
    mt_data = res_mt.json()
    assert mt_data["formula_id"] == formula_id
    assert mt_data["formula_code"] == code

    # 3. Delete the formula via super-admin endpoint
    res_del = await client.delete(
        f"/api/v1/super-admin/formulas/{formula_id}",
        headers=sa_headers,
    )
    assert res_del.status_code == 204

    # 4. Verify formula is deleted (404)
    res_get = await client.get(
        f"/api/v1/super-admin/formulas/{formula_id}",
        headers=sa_headers,
    )
    assert res_get.status_code == 404

    # 5. Verify master test reflects that formula is unlinked (formula_id is None)
    res_mt_after = await client.get(
        f"/api/v1/super-admin/master-tests/{mt_data['id']}",
        headers=sa_headers,
    )
    assert res_mt_after.status_code == 200
    updated_mt = res_mt_after.json()
    assert updated_mt["formula_id"] is None
    assert updated_mt["formula_code"] is None
