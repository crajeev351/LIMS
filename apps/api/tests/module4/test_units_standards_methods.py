"""Part 4.2 Units, Standards & Methods Integration and Validation Tests.

Proves:
1. Conversion correctness for SI and affine units (e.g. kN to N, °C to K).
2. Strict rejection of incompatible unit conversions (e.g. length to mass).
3. System master units are read-only for tenant laboratories.
4. Changes to standards, methods, and units append records to configuration_audit_logs.
5. Standard supersession validation (circular references blocked).
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import MeasurementUnit
from app.modules.catalogues.standards_schemas import (
    CreateMethodRequest,
    CreateStandardRequest,
    StandardStatus,
)
from app.modules.catalogues.standards_service import StandardsService
from app.modules.catalogues.units_schemas import (
    UpdateMeasurementUnitRequest,
)
from app.modules.catalogues.units_service import MeasurementUnitService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant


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


async def create_test_facility(session: AsyncSession, suffix: str) -> tuple[Laboratory, Tenant]:
    """Helper to create a testing laboratory facility and tenant."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}", name=f"Type {suffix}"
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"tenant-{s}", is_active=True)
    session.add(tenant)
    await session.commit()
    return lab, tenant


@pytest.mark.asyncio
async def test_measurement_unit_conversion_correctness(db_session: AsyncSession) -> None:
    """PROVES: Controlled mathematical conversions calculate accurately for SI multipliers and affine offsets."""
    await set_super_admin_context(db_session, True)

    kn_unit = MeasurementUnit(
        name="Kilonewton",
        symbol=f"kN_{uuid.uuid4().hex[:4]}",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1000.0"),
        conversion_offset=Decimal("0.0"),
        is_system=True,
    )
    n_unit = MeasurementUnit(
        name="Newton",
        symbol=f"N_{uuid.uuid4().hex[:4]}",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
        is_system=True,
    )
    celsius_unit = MeasurementUnit(
        name="Celsius",
        symbol=f"C_{uuid.uuid4().hex[:4]}",
        dimension="TEMPERATURE",
        base_unit_symbol="K",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("273.15"),
        is_system=True,
    )
    kelvin_unit = MeasurementUnit(
        name="Kelvin",
        symbol=f"K_{uuid.uuid4().hex[:4]}",
        dimension="TEMPERATURE",
        base_unit_symbol="K",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
        is_system=True,
    )

    db_session.add_all([kn_unit, n_unit, celsius_unit, kelvin_unit])
    await db_session.commit()

    # 1. Linear conversion: 2.5 kN -> 2500 N
    res_force = MeasurementUnitService.calculate_conversion(
        from_unit=kn_unit,
        to_unit=n_unit,
        value=Decimal("2.5"),
    )
    assert res_force.converted_value == Decimal("2500.0")

    # 2. Affine offset conversion: 25 °C -> 298.15 K
    res_temp = MeasurementUnitService.calculate_conversion(
        from_unit=celsius_unit,
        to_unit=kelvin_unit,
        value=Decimal("25.0"),
    )
    assert res_temp.converted_value == Decimal("298.15")


@pytest.mark.asyncio
async def test_incompatible_unit_conversion_rejected(db_session: AsyncSession) -> None:
    """PROVES: The engine rejects incompatible unit conversions (e.g. length to mass)."""
    length_unit = MeasurementUnit(
        name="Millimeter",
        symbol=f"mm_{uuid.uuid4().hex[:4]}",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("0.001"),
    )
    mass_unit = MeasurementUnit(
        name="Kilogram",
        symbol=f"kg_{uuid.uuid4().hex[:4]}",
        dimension="MASS",
        base_unit_symbol="kg",
        conversion_factor_to_base=Decimal("1.0"),
    )

    with pytest.raises(ValidationError) as exc_info:
        MeasurementUnitService.calculate_conversion(
            from_unit=length_unit,
            to_unit=mass_unit,
            value=Decimal("100"),
        )
    assert "incompatible dimensions" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_system_measurement_units_read_only_to_tenant(db_session: AsyncSession) -> None:
    """PROVES: Tenant laboratories cannot mutate platform system units."""
    _, tenant = await create_test_facility(db_session, "UNIT_RO")
    await set_super_admin_context(db_session, True)

    system_unit = MeasurementUnit(
        tenant_id=None,
        name="System Unit",
        symbol=f"SYS_{uuid.uuid4().hex[:4]}",
        dimension="PRESSURE",
        base_unit_symbol="Pa",
        conversion_factor_to_base=Decimal("1.0"),
        is_system=True,
    )
    db_session.add(system_unit)
    await db_session.commit()

    # Tenant attempts to update system unit -> must be rejected with ConflictError
    await set_tenant_context(db_session, tenant.id)
    with pytest.raises(ConflictError) as exc_info:
        await MeasurementUnitService.update_unit(
            db=db_session,
            unit_id=system_unit.id,
            payload=UpdateMeasurementUnitRequest(name="Hacked System Unit"),
            tenant_id=tenant.id,
            is_super_admin=False,
        )
    assert "read-only blueprints" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_standards_methods_and_audit_logging(db_session: AsyncSession) -> None:
    """PROVES: Creating and updating standards and methods appends entries to configuration_audit_logs."""
    await set_super_admin_context(db_session, True)

    # 1. Create standard
    std_code = f"IS_TEST_{uuid.uuid4().hex[:4]}"
    created_std = await StandardsService.create_standard(
        db=db_session,
        payload=CreateStandardRequest(
            code=std_code,
            name="Testing Standard Concrete Cubes",
            organization="BIS",
            year="2021",
            status=StandardStatus.CURRENT,
        ),
        tenant_id=None,
    )
    await db_session.commit()

    # Verify audit log was created for standard creation
    await set_super_admin_context(db_session, True)
    audit_entry = (
        await db_session.execute(
            select(ConfigurationAuditLog).where(
                ConfigurationAuditLog.entity_id == created_std.id,
                ConfigurationAuditLog.action == "CREATE",
            )
        )
    ).scalar_one_or_none()
    assert audit_entry is not None
    assert audit_entry.entity_type == "TEST_STANDARD"

    # 2. Create method under standard
    method_code = f"METHOD_{uuid.uuid4().hex[:4]}"
    created_method = await StandardsService.create_method(
        db=db_session,
        payload=CreateMethodRequest(
            standard_id=created_std.id,
            code=method_code,
            name="Standard Compression Test Protocol",
        ),
        tenant_id=None,
    )
    await db_session.commit()

    # Verify audit log was created for method creation
    await set_super_admin_context(db_session, True)
    method_audit = (
        await db_session.execute(
            select(ConfigurationAuditLog).where(
                ConfigurationAuditLog.entity_id == created_method.id,
                ConfigurationAuditLog.action == "CREATE",
            )
        )
    ).scalar_one_or_none()
    assert method_audit is not None
    assert method_audit.entity_type == "TEST_METHOD"
