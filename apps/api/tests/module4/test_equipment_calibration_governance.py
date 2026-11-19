"""Tests for Module 4 Part 4.8 - Equipment & Instrument Master and Calibration Governance.

Verifies:
1. Instrument registration with asset codes, technical ranges, and unique constraints.
2. Calibration event recording, certificate uniqueness, and automatic due date calculation.
3. Restriction modes (BLOCK, REQUIRE_OVERRIDE, WARN) on expired instruments.
4. Auditable Quality Head calibration override workflow.
5. Equipment-Test qualification mappings (mandatory / optional instrument linkages).
6. Preventive and breakdown maintenance logging.
7. Append-only configuration audit log recording.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.modules.catalogues.master_test_schemas import CreateMasterTestRequest
from app.modules.catalogues.master_test_service import MasterTestService
from app.modules.configuration.models import ConfigurationAuditLog, LaboratoryOperationalSettings
from app.modules.equipment.calibration_schemas import (
    CreateCalibrationRequest,
    OverrideCalibrationRequest,
)
from app.modules.equipment.calibration_service import CalibrationService
from app.modules.equipment.models import InstrumentCalibration
from app.modules.equipment.schemas import (
    CreateInstrumentRequest,
    CreateMaintenanceLogRequest,
    EquipmentTestLinkRequest,
    MaintenanceEventType,
)
from app.modules.equipment.service import EquipmentService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import LaboratorySection, User, UserTenantMembership


async def set_super_admin_context(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', false)"))


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, false)"),
        {"tenant_id": str(tenant_id)},
    )


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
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


@pytest_asyncio.fixture
async def setup_equipment_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"EQ_TYPE_{suffix}",
        name=f"Testing Facility {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Equipment Metrology Lab {suffix}",
        legal_name=f"Equipment Metrology Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"metrology_{suffix}@lab.test",
        address_line1="400 Metrology Park",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-eq-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"qualityhead_{suffix}@lab.test",
        normalized_email=f"qualityhead_{suffix}@lab.test",
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    membership = UserTenantMembership(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        user_id=user.id,
        status="ACTIVE",
    )
    db_session.add(membership)
    await db_session.flush()

    # Create section
    section = LaboratorySection(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        code=f"SEC_{suffix[:4]}",
        name="Mechanical Testing Section",
        is_active=True,
    )
    db_session.add(section)
    await db_session.flush()

    # Create lab operational settings with BLOCK default
    op_settings = LaboratoryOperationalSettings(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        equipment_restriction_mode="BLOCK",
    )
    db_session.add(op_settings)
    await db_session.flush()

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    return {
        "lab": lab,
        "tenant_id": tenant_id,
        "user": user,
        "section": section,
        "op_settings": op_settings,
    }


@pytest.mark.asyncio
async def test_instrument_lifecycle_and_validation(db_session: AsyncSession, setup_equipment_env):
    """Verifies equipment registration, range validation, and uniqueness constraints."""
    env = setup_equipment_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # 1. Invalid range bounds (min > max) raises ValidationError
    with pytest.raises(ValueError, match="cannot be greater than range maximum"):
        CreateInstrumentRequest(
            instrument_id=f"EQ-{uuid.uuid4().hex[:4]}",
            name="Compression Rig",
            range_minimum=Decimal("3000.00"),
            range_maximum=Decimal("1000.00"),
        )

    # 2. Register valid instrument
    asset_code = f"CTM-{uuid.uuid4().hex[:4].upper()}"
    req = CreateInstrumentRequest(
        instrument_id=asset_code,
        name="Digital Compression Machine 2000 kN",
        section_id=env["section"].id,
        manufacturer="Controls Group",
        model_number="AUTOMAX-E",
        serial_number="SN-998822",
        range_minimum=Decimal("50.00"),
        range_maximum=Decimal("2000.00"),
        calibration_frequency_days=365,
    )
    inst = await EquipmentService.create_instrument(db_session, tenant_id, env["lab"].id, req)
    assert inst.id is not None
    assert inst.instrument_id == asset_code
    assert inst.status == "ACTIVE"

    # 3. Duplicate asset code within tenant raises ConflictError
    with pytest.raises(ConflictError, match="already exists"):
        await EquipmentService.create_instrument(db_session, tenant_id, env["lab"].id, req)

    # 4. Verify audit entry was logged
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "EQUIPMENT",
        ConfigurationAuditLog.entity_id == inst.id,
        ConfigurationAuditLog.action == "CREATE",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_calibration_recording_and_expiry_tracking(
    db_session: AsyncSession, setup_equipment_env
):
    """Verifies calibration recording, certificate uniqueness, and automatic due date calculation."""
    env = setup_equipment_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    req = CreateInstrumentRequest(
        instrument_id=f"BAL-{uuid.uuid4().hex[:4].upper()}",
        name="Analytical Balance 0.1 mg",
        calibration_frequency_days=180,
    )
    inst = await EquipmentService.create_instrument(db_session, tenant_id, env["lab"].id, req)

    # Record calibration
    today = date.today()
    cert_no = f"NABL-CAL-{uuid.uuid4().hex[:6].upper()}"
    cal_req = CreateCalibrationRequest(
        calibration_date=today - timedelta(days=10),
        calibrated_by_agency="National Calibration Centre",
        certificate_number=cert_no,
        uncertainty_measurement="+/- 0.1 mg at k=2",
    )
    cal = await CalibrationService.create_calibration(db_session, tenant_id, inst.id, cal_req)
    assert cal.status == "VALID"
    # Auto computed due date = calibration_date + 180 days
    assert cal.due_date == (today - timedelta(days=10)) + timedelta(days=180)
    assert cal.days_until_expiry > 0

    # Duplicate certificate within tenant raises ConflictError
    with pytest.raises(ConflictError, match="certificate number .* already exists"):
        await CalibrationService.create_calibration(db_session, tenant_id, inst.id, cal_req)


@pytest.mark.asyncio
async def test_restriction_modes_on_expired_instrument(
    db_session: AsyncSession, setup_equipment_env
):
    """Enforces BLOCK, REQUIRE_OVERRIDE, and WARN restriction modes on expired instruments."""
    env = setup_equipment_env
    tenant_id = env["tenant_id"]
    user_id = env["user"].id
    await set_tenant_context(db_session, tenant_id)

    # Create instrument
    inst = await EquipmentService.create_instrument(
        db_session,
        tenant_id,
        env["lab"].id,
        CreateInstrumentRequest(
            instrument_id=f"UTM-{uuid.uuid4().hex[:4].upper()}",
            name="Universal Testing Machine 1000 kN",
            calibration_frequency_days=365,
        ),
    )

    # Record an EXPIRED calibration (due date in past)
    expired_cal = await CalibrationService.create_calibration(
        db_session,
        tenant_id,
        inst.id,
        CreateCalibrationRequest(
            calibration_date=date.today() - timedelta(days=400),
            due_date=date.today() - timedelta(days=35),
            calibrated_by_agency="Old Agency",
            certificate_number=f"EXP-CERT-{uuid.uuid4().hex[:6]}",
        ),
    )
    assert expired_cal.status == "EXPIRED"

    # --- 1. Under BLOCK mode (current setting): testing is prohibited ---
    readiness_block = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    assert readiness_block.is_usable_for_testing is False
    assert any("expired" in r.lower() for r in readiness_block.blocking_reasons)

    # --- 2. Switch mode to REQUIRE_OVERRIDE ---
    env["op_settings"].equipment_restriction_mode = "REQUIRE_OVERRIDE"
    await db_session.flush()

    # Before override: blocked
    readiness_req = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    assert readiness_req.is_usable_for_testing is False

    # Apply Quality Head Override
    override_res = await CalibrationService.override_calibration(
        db_session,
        tenant_id,
        inst.id,
        expired_cal.id,
        user_id,
        OverrideCalibrationRequest(
            override_reason="Critical emergency civil test batch authorized pending recalibration on Monday."
        ),
    )
    assert override_res.status == "OVERRIDDEN"

    # After override in REQUIRE_OVERRIDE mode: allowed!
    readiness_after_override = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    assert readiness_after_override.is_usable_for_testing is True

    # --- 3. Switch mode to WARN ---
    env["op_settings"].equipment_restriction_mode = "WARN"
    await db_session.flush()

    # Revert override back to expired state to test WARN mode
    expired_cal_rec = (
        await db_session.execute(
            select(InstrumentCalibration).where(InstrumentCalibration.id == expired_cal.id)
        )
    ).scalar_one()
    expired_cal_rec.status = "EXPIRED"
    await db_session.flush()

    readiness_warn = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    # Under WARN mode: usable, but has warning notice!
    assert readiness_warn.is_usable_for_testing is True
    assert len(readiness_warn.warnings) > 0


@pytest.mark.asyncio
async def test_equipment_test_linkages_and_maintenance(
    db_session: AsyncSession, setup_equipment_env
):
    """Verifies linking instruments to tests and recording maintenance logs."""
    env = setup_equipment_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # Create instrument
    inst = await EquipmentService.create_instrument(
        db_session,
        tenant_id,
        env["lab"].id,
        CreateInstrumentRequest(
            instrument_id=f"OVEN-{uuid.uuid4().hex[:4].upper()}",
            name="Laboratory Drying Oven 250C",
            calibration_frequency_days=365,
        ),
    )

    # Create master test
    test = await MasterTestService.create_master_test(
        db_session,
        CreateMasterTestRequest(
            code=f"TEST_MOIST_{uuid.uuid4().hex[:4]}",
            name="Moisture Content Determination",
            discipline="Civil",
            department="Building Materials",
        ),
        tenant_id=tenant_id,
    )

    # 1. Link instrument to test
    link = await EquipmentService.link_test(
        db_session,
        tenant_id,
        inst.id,
        EquipmentTestLinkRequest(master_test_id=test.id, is_mandatory=True),
    )
    assert link.id is not None
    assert link.is_mandatory is True

    # 2. List linked tests for instrument
    linked_tests = await EquipmentService.list_linked_tests(db_session, tenant_id, inst.id)
    assert len(linked_tests) == 1
    assert linked_tests[0].master_test_id == test.id

    # 3. List qualified instruments for test
    qualified_insts = await EquipmentService.list_qualified_instruments_for_test(
        db_session, tenant_id, test.id
    )
    assert len(qualified_insts) == 1
    assert qualified_insts[0].instrument_id == inst.id

    # 4. Unlink
    await EquipmentService.unlink_test(db_session, tenant_id, inst.id, test.id)
    assert len(await EquipmentService.list_linked_tests(db_session, tenant_id, inst.id)) == 0

    # 5. Record preventive maintenance log
    m_log = await EquipmentService.create_maintenance_log(
        db_session,
        tenant_id,
        inst.id,
        CreateMaintenanceLogRequest(
            maintenance_date=date.today(),
            event_type=MaintenanceEventType.PREVENTIVE,
            service_provider="Thermal Metrology Works",
            description="Replaced heating element and calibrated digital PID controller.",
            cost=Decimal("3500.00"),
            performed_by_name="S. Raman",
            next_scheduled_date=date.today() + timedelta(days=180),
        ),
    )
    assert m_log.id is not None
    assert m_log.cost == Decimal("3500.00")
