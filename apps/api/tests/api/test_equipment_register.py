"""Integration tests for Laboratory Equipment & Instrument Master Register (Level L3.11).

Verifies:
1. Equipment registration with full specifications (range, resolution, calibration cycle) and asset code uniqueness per tenant.
2. Range boundary validation: range_minimum <= range_maximum invariant rejection (422 Unprocessable Content).
3. Status transitions across operational states (ACTIVE -> MAINTENANCE -> OUT_OF_SERVICE -> ACTIVE).
4. Equipment specifications updates and section reassignments.
5. Maintenance log recording (preventive, breakdown) with cost tracking and automated instrument status updates.
6. Tenant isolation: cross-tenant access between distinct laboratories is blocked (404 Not Found),
   and asset codes are strictly tenant-scoped (same code allowed across different tenants).
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date
from decimal import Decimal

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
from app.modules.catalogues.models import MeasurementUnit
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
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


async def setup_lab_equipment_user(
    session: AsyncSession, prefix: str = "EQP"
) -> tuple[Laboratory, Tenant, LaboratorySection, MeasurementUnit, str]:
    """Provisions a laboratory, tenant, section, unit, and user with EQUIPMENT permissions."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Equipment Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Testing Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"info_{prefix}_{uuid.uuid4().hex[:4]}@lab.local",
        address_line1="456 Calibration Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix.lower()}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    admin_email = f"admin_{prefix}_{uuid.uuid4().hex[:4]}@lab.local"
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
        employee_id=f"EMP-EQ-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Equipment Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Mechanical Bench {prefix}",
        code=f"MECH_{prefix.upper()}",
        description="Tensile and compression testing section",
        section_manager_id=admin_profile.id,
        is_active=True,
    )
    session.add(section)
    await session.flush()

    unit = MeasurementUnit(
        tenant_id=tenant.id,
        name=f"KiloNewton {prefix}",
        symbol="kN",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1000.0"),
        conversion_offset=Decimal("0.0"),
        is_system=False,
        is_active=True,
    )
    session.add(unit)
    await session.flush()

    admin_role = Role(
        tenant_id=tenant.id,
        name="Equipment Manager Role",
        code=f"ROLE_EQ_{uuid.uuid4().hex[:4]}",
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
        (PermissionModule.EQUIPMENT.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.EQUIPMENT.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.EQUIPMENT.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.EQUIPMENT.value, PermissionAction.DELETE.value, "all"),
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

    return lab, tenant, section, unit, token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_equipment_and_invariants(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Tests equipment asset registration, asset code conflict rejection, and range bound validation."""
    _lab, _tenant, section, unit, token = await setup_lab_equipment_user(db_session, "REG")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Register valid instrument
    payload = {
        "instrument_id": "EQ-CTM-2000",
        "name": "Digital Compression Testing Machine 2000 kN",
        "section_id": str(section.id),
        "manufacturer": "Controls Group",
        "model_number": "AUTOMAX 5",
        "serial_number": "CG-2023-8891",
        "range_minimum": "10.0000",
        "range_maximum": "2000.0000",
        "unit_id": str(unit.id),
        "least_count": "0.1000",
        "purchase_date": "2023-01-15",
        "installation_date": "2023-02-01",
        "calibration_frequency_days": 365,
        "status": "ACTIVE",
    }
    resp = await client.post("/api/v1/lab/equipment", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["instrument_id"] == "EQ-CTM-2000"
    assert data["name"] == "Digital Compression Testing Machine 2000 kN"
    assert data["section_id"] == str(section.id)
    assert data["section_name"] == section.name
    assert data["unit_symbol"] == "kN"
    assert data["status"] == "ACTIVE"
    assert Decimal(str(data["range_maximum"])) == Decimal("2000.0000")
    instrument_id = data["id"]

    # 2. Duplicate asset code within same laboratory must fail with 409 Conflict
    conflict_resp = await client.post("/api/v1/lab/equipment", json=payload, headers=headers)
    assert conflict_resp.status_code == 409, conflict_resp.text
    assert "already exists in this laboratory" in conflict_resp.text

    # 3. Invalid range bounds (range_minimum > range_maximum) must be rejected with 422
    invalid_range_payload = {
        "instrument_id": "EQ-INVALID-01",
        "name": "Faulty Range Rig",
        "range_minimum": "500.0000",
        "range_maximum": "100.0000",
    }
    invalid_resp = await client.post(
        "/api/v1/lab/equipment", json=invalid_range_payload, headers=headers
    )
    assert invalid_resp.status_code == 422
    assert "Operational range minimum" in invalid_resp.text

    # 4. Fetch registered instrument by ID
    get_resp = await client.get(f"/api/v1/lab/equipment/{instrument_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == instrument_id

    # 5. List instruments with filter and search
    list_resp = await client.get("/api/v1/lab/equipment?search=CTM", headers=headers)
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 1
    assert list_data["items"][0]["instrument_id"] == "EQ-CTM-2000"


@pytest.mark.asyncio
async def test_equipment_status_transitions_and_updates(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Tests operational status transitions and equipment specification updates."""
    _lab, _tenant, section, unit, token = await setup_lab_equipment_user(db_session, "STS")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Register base instrument
    create_payload = {
        "instrument_id": "BAL-PREC-01",
        "name": "Precision Analytical Balance",
        "section_id": str(section.id),
        "range_minimum": "0.0010",
        "range_maximum": "220.0000",
        "unit_id": str(unit.id),
        "least_count": "0.0001",
    }
    create_resp = await client.post("/api/v1/lab/equipment", json=create_payload, headers=headers)
    assert create_resp.status_code == 201
    instrument_id = create_resp.json()["id"]

    # 2. Transition status: ACTIVE -> MAINTENANCE
    trans_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument_id}/status",
        json={"status": "MAINTENANCE", "reason": "Scheduled quarterly sensor calibration"},
        headers=headers,
    )
    assert trans_resp.status_code == 200
    assert trans_resp.json()["status"] == "MAINTENANCE"

    # 3. Transition status: MAINTENANCE -> OUT_OF_SERVICE
    trans_resp2 = await client.post(
        f"/api/v1/lab/equipment/{instrument_id}/status",
        json={"status": "OUT_OF_SERVICE", "reason": "Draft shield broken"},
        headers=headers,
    )
    assert trans_resp2.status_code == 200
    assert trans_resp2.json()["status"] == "OUT_OF_SERVICE"

    # 4. Transition status: OUT_OF_SERVICE -> ACTIVE
    trans_resp3 = await client.post(
        f"/api/v1/lab/equipment/{instrument_id}/status",
        json={"status": "ACTIVE", "reason": "Shield replaced and re-verified"},
        headers=headers,
    )
    assert trans_resp3.status_code == 200
    assert trans_resp3.json()["status"] == "ACTIVE"

    # 5. Update specifications
    update_payload = {
        "name": "Precision Analytical Balance (Dual Range)",
        "manufacturer": "Sartorius",
        "model_number": "Secura 225D",
        "range_maximum": "300.0000",
    }
    update_resp = await client.put(
        f"/api/v1/lab/equipment/{instrument_id}",
        json=update_payload,
        headers=headers,
    )
    assert update_resp.status_code == 200
    updated_data = update_resp.json()
    assert updated_data["name"] == "Precision Analytical Balance (Dual Range)"
    assert updated_data["manufacturer"] == "Sartorius"
    assert Decimal(str(updated_data["range_maximum"])) == Decimal("300.0000")

    # 6. Invalid update violating existing range minimum
    invalid_update_resp = await client.put(
        f"/api/v1/lab/equipment/{instrument_id}",
        json={"range_maximum": "0.0005"},  # less than existing range_minimum 0.0010
        headers=headers,
    )
    assert invalid_update_resp.status_code == 422
    assert "Operational range minimum" in invalid_update_resp.text


@pytest.mark.asyncio
async def test_equipment_maintenance_logging(client: AsyncClient, db_session: AsyncSession) -> None:
    """Tests logging preventive and breakdown maintenance events and history queries."""
    _lab, _tenant, section, _unit, token = await setup_lab_equipment_user(db_session, "MNT")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Register instrument
    create_payload = {
        "instrument_id": "OVEN-IND-01",
        "name": "Industrial Forced Convection Oven 300C",
        "section_id": str(section.id),
        "status": "ACTIVE",
    }
    create_resp = await client.post("/api/v1/lab/equipment", json=create_payload, headers=headers)
    assert create_resp.status_code == 201
    instrument_id = create_resp.json()["id"]

    # 2. Record breakdown maintenance with automatic status transition to MAINTENANCE
    breakdown_payload = {
        "maintenance_date": str(date.today()),
        "event_type": "BREAKDOWN",
        "service_provider": "Thermal Controls Ltd",
        "description": "Heating element failure on zone 2. Replaced thermocouple coil.",
        "cost": "4500.00",
        "performed_by_name": "Ramesh Kumar (Service Tech)",
        "next_scheduled_date": "2026-12-01",
        "update_status_to": "MAINTENANCE",
    }
    maint_resp1 = await client.post(
        f"/api/v1/lab/equipment/{instrument_id}/maintenance",
        json=breakdown_payload,
        headers=headers,
    )
    assert maint_resp1.status_code == 201
    log1 = maint_resp1.json()
    assert log1["event_type"] == "BREAKDOWN"
    assert Decimal(str(log1["cost"])) == Decimal("4500.00")
    assert log1["performed_by_name"] == "Ramesh Kumar (Service Tech)"

    # Verify instrument status updated to MAINTENANCE
    inst_get = await client.get(f"/api/v1/lab/equipment/{instrument_id}", headers=headers)
    assert inst_get.json()["status"] == "MAINTENANCE"

    # 3. Record verification event bringing instrument back to ACTIVE
    verif_payload = {
        "maintenance_date": str(date.today()),
        "event_type": "VERIFICATION",
        "service_provider": "Internal QA",
        "description": "5-point thermal uniformity test passed (+/- 1.2C). Bench ready.",
        "cost": "0.00",
        "performed_by_name": "Lab Quality Officer",
        "update_status_to": "ACTIVE",
    }
    maint_resp2 = await client.post(
        f"/api/v1/lab/equipment/{instrument_id}/maintenance",
        json=verif_payload,
        headers=headers,
    )
    assert maint_resp2.status_code == 201
    inst_get2 = await client.get(f"/api/v1/lab/equipment/{instrument_id}", headers=headers)
    assert inst_get2.json()["status"] == "ACTIVE"

    # 4. Retrieve maintenance history
    history_resp = await client.get(
        f"/api/v1/lab/equipment/{instrument_id}/maintenance",
        headers=headers,
    )
    assert history_resp.status_code == 200
    history_data = history_resp.json()
    assert history_data["total"] == 2
    assert len(history_data["items"]) == 2

    # 5. Filter history by event_type
    filtered_resp = await client.get(
        f"/api/v1/lab/equipment/{instrument_id}/maintenance?event_type=BREAKDOWN",
        headers=headers,
    )
    assert filtered_resp.status_code == 200
    filtered_data = filtered_resp.json()
    assert filtered_data["total"] == 1
    assert filtered_data["items"][0]["event_type"] == "BREAKDOWN"


@pytest.mark.asyncio
async def test_equipment_tenant_isolation(client: AsyncClient, db_session: AsyncSession) -> None:
    """Verifies that equipment records and asset IDs are strictly isolated across tenants."""
    _lab_a, _tenant_a, section_a, _unit_a, token_a = await setup_lab_equipment_user(
        db_session, "LBA"
    )
    _lab_b, _tenant_b, section_b, _unit_b, token_b = await setup_lab_equipment_user(
        db_session, "LBB"
    )
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Lab A registers an instrument
    payload_a = {
        "instrument_id": "SHARED-CODE-01",
        "name": "Lab A Universal Testing Machine",
        "section_id": str(section_a.id),
        "status": "ACTIVE",
    }
    resp_a = await client.post("/api/v1/lab/equipment", json=payload_a, headers=headers_a)
    assert resp_a.status_code == 201
    lab_a_inst_id = resp_a.json()["id"]

    # 2. Lab B attempts to access Lab A's instrument -> 404 Not Found
    get_cross = await client.get(f"/api/v1/lab/equipment/{lab_a_inst_id}", headers=headers_b)
    assert get_cross.status_code == 404

    # 3. Lab B attempts to update Lab A's instrument -> 404 Not Found
    put_cross = await client.put(
        f"/api/v1/lab/equipment/{lab_a_inst_id}",
        json={"name": "Hacked Name"},
        headers=headers_b,
    )
    assert put_cross.status_code == 404

    # 4. Lab B attempts to log maintenance for Lab A's instrument -> 404 Not Found
    maint_cross = await client.post(
        f"/api/v1/lab/equipment/{lab_a_inst_id}/maintenance",
        json={
            "maintenance_date": str(date.today()),
            "description": "Unauthorized log",
        },
        headers=headers_b,
    )
    assert maint_cross.status_code == 404

    # 5. Lab B registers an instrument with the EXACT SAME asset code "SHARED-CODE-01"
    # This must SUCCEED because asset code uniqueness is scoped per tenant.
    payload_b = {
        "instrument_id": "SHARED-CODE-01",
        "name": "Lab B Independent Machine",
        "section_id": str(section_b.id),
        "status": "ACTIVE",
    }
    resp_b = await client.post("/api/v1/lab/equipment", json=payload_b, headers=headers_b)
    assert resp_b.status_code == 201
    assert resp_b.json()["instrument_id"] == "SHARED-CODE-01"
    assert resp_b.json()["name"] == "Lab B Independent Machine"
    assert resp_b.json()["id"] != lab_a_inst_id
