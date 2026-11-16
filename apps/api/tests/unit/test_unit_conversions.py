"""Unit tests for Measurement Units Catalogue and Controlled Unit Conversion Engine (L3.2 & Decision 13).

Verifies:
1. Dimensional compatibility enforcement (rejects incompatible physical dimensions e.g. mass to length).
2. High-precision Decimal arithmetic (linear factor conversion without floating-point artifacts).
3. Affine conversion support (temperature with offset e.g. Celsius to Kelvin).
4. Anti-silent-mutation enforcement: non-identical conversions flag requires_user_confirmation until confirmed.
5. Identical unit shortcut evaluation (zero calculation overhead, requires_user_confirmation=False).
6. Missing unit handling (fails closed with NotFoundError).
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.catalogues.models import MeasurementUnit
from app.modules.catalogues.units_schemas import ConvertUnitRequest
from app.modules.catalogues.units_service import MeasurementUnitService


@pytest.fixture
async def db_session():
    """Provides isolated AsyncSession."""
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


# ------------------------------------------------------------------------------
# 1. Linear Conversions
# ------------------------------------------------------------------------------
def test_linear_conversion_calculation_kn_to_n():
    """PROVES: 5.25 kN accurately converts to 5250 N."""
    unit_kn = MeasurementUnit(
        symbol="kN",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1000.0"),
        conversion_offset=Decimal("0.0"),
    )
    unit_n = MeasurementUnit(
        symbol="N",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
    )

    res = MeasurementUnitService.calculate_conversion(
        from_unit=unit_kn,
        to_unit=unit_n,
        value=Decimal("5.25"),
        confirmed_by_user=True,
    )

    assert res.converted_value == Decimal("5250")
    assert res.conversion_factor == Decimal("1000")
    assert res.dimension == "FORCE"
    assert res.requires_user_confirmation is False


def test_linear_conversion_calculation_mm_to_m():
    """PROVES: 150 mm accurately converts to 0.15 m."""
    unit_mm = MeasurementUnit(
        symbol="mm",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("0.001"),
        conversion_offset=Decimal("0.0"),
    )
    unit_m = MeasurementUnit(
        symbol="m",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
    )

    res = MeasurementUnitService.calculate_conversion(
        from_unit=unit_mm,
        to_unit=unit_m,
        value=Decimal("150"),
        confirmed_by_user=True,
    )

    assert res.converted_value == Decimal("0.15")
    assert res.conversion_factor == Decimal("0.001")


def test_equivalent_pressure_mpa_to_n_mm2():
    """PROVES: 35.5 MPa converts to exactly 35.5 N/mm2."""
    unit_mpa = MeasurementUnit(
        symbol="MPa",
        dimension="PRESSURE",
        base_unit_symbol="Pa",
        conversion_factor_to_base=Decimal("1000000.0"),
        conversion_offset=Decimal("0.0"),
    )
    unit_n_mm2 = MeasurementUnit(
        symbol="N/mm2",
        dimension="PRESSURE",
        base_unit_symbol="Pa",
        conversion_factor_to_base=Decimal("1000000.0"),
        conversion_offset=Decimal("0.0"),
    )

    res = MeasurementUnitService.calculate_conversion(
        from_unit=unit_mpa,
        to_unit=unit_n_mm2,
        value=Decimal("35.5"),
        confirmed_by_user=True,
    )

    assert res.converted_value == Decimal("35.5")
    assert res.conversion_factor == Decimal("1")


# ------------------------------------------------------------------------------
# 2. Affine Conversion (Temperature Offset)
# ------------------------------------------------------------------------------
def test_temperature_affine_conversion():
    """PROVES: 25 °C converts to 298.15 K, and 300 K converts to 26.85 °C."""
    unit_c = MeasurementUnit(
        symbol="°C",
        dimension="TEMPERATURE",
        base_unit_symbol="K",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("273.15"),
    )
    unit_k = MeasurementUnit(
        symbol="K",
        dimension="TEMPERATURE",
        base_unit_symbol="K",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
    )

    # 25 °C -> K
    res_to_k = MeasurementUnitService.calculate_conversion(
        from_unit=unit_c,
        to_unit=unit_k,
        value=Decimal("25.0"),
        confirmed_by_user=True,
    )
    assert res_to_k.converted_value == Decimal("298.15")

    # 300 K -> °C
    res_to_c = MeasurementUnitService.calculate_conversion(
        from_unit=unit_k,
        to_unit=unit_c,
        value=Decimal("300.0"),
        confirmed_by_user=True,
    )
    assert res_to_c.converted_value == Decimal("26.85")


# ------------------------------------------------------------------------------
# 3. Dimensional Compatibility Enforcement
# ------------------------------------------------------------------------------
def test_incompatible_dimensions_rejected():
    """PROVES: Converting Mass (kg) to Length (mm) raises ValidationError."""
    unit_kg = MeasurementUnit(
        symbol="kg",
        dimension="MASS",
        base_unit_symbol="kg",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
    )
    unit_mm = MeasurementUnit(
        symbol="mm",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("0.001"),
        conversion_offset=Decimal("0.0"),
    )

    with pytest.raises(ValidationError) as exc_info:
        MeasurementUnitService.calculate_conversion(
            from_unit=unit_kg,
            to_unit=unit_mm,
            value=Decimal("10.0"),
        )

    assert "Incompatible dimensions" in str(exc_info.value)
    assert "MASS" in str(exc_info.value)
    assert "LENGTH" in str(exc_info.value)


# ------------------------------------------------------------------------------
# 4. Anti-Silent-Mutation Policy (Decision 13)
# ------------------------------------------------------------------------------
def test_anti_silent_mutation_flags_unconfirmed_conversions():
    """PROVES: If from_unit != to_unit and confirmed_by_user is False,

    requires_user_confirmation evaluates to True.
    """
    unit_kn = MeasurementUnit(
        symbol="kN",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1000.0"),
        conversion_offset=Decimal("0.0"),
    )
    unit_n = MeasurementUnit(
        symbol="N",
        dimension="FORCE",
        base_unit_symbol="N",
        conversion_factor_to_base=Decimal("1.0"),
        conversion_offset=Decimal("0.0"),
    )

    # Without confirmation
    res_unconfirmed = MeasurementUnitService.calculate_conversion(
        from_unit=unit_kn,
        to_unit=unit_n,
        value=Decimal("10.0"),
        confirmed_by_user=False,
    )
    assert res_unconfirmed.requires_user_confirmation is True
    assert "10.0" in res_unconfirmed.formula_used

    # With explicit confirmation
    res_confirmed = MeasurementUnitService.calculate_conversion(
        from_unit=unit_kn,
        to_unit=unit_n,
        value=Decimal("10.0"),
        confirmed_by_user=True,
    )
    assert res_confirmed.requires_user_confirmation is False


def test_identical_unit_shortcut_never_requires_confirmation():
    """PROVES: Converting between identical units (mm to mm) requires no confirmation."""
    unit_mm = MeasurementUnit(
        symbol="mm",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("0.001"),
        conversion_offset=Decimal("0.0"),
    )

    res = MeasurementUnitService.calculate_conversion(
        from_unit=unit_mm,
        to_unit=unit_mm,
        value=Decimal("42.0"),
        confirmed_by_user=False,
    )
    assert res.converted_value == Decimal("42.0")
    assert res.requires_user_confirmation is False


# ------------------------------------------------------------------------------
# 5. Database Service Integration
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_convert_unit_service_database_lookup(db_session: AsyncSession):
    """PROVES: Service resolves seeded master units from database and converts."""
    await set_super_admin_context(db_session, True)

    req = ConvertUnitRequest(
        from_unit_symbol="kN",
        to_unit_symbol="N",
        value=Decimal("2.5"),
        confirmed_by_user=True,
    )

    res = await MeasurementUnitService.convert_unit(db_session, req)
    assert res.from_unit_symbol == "kN"
    assert res.to_unit_symbol == "N"
    assert res.converted_value == Decimal("2500")


@pytest.mark.asyncio
async def test_convert_unit_service_unknown_unit_fails(db_session: AsyncSession):
    """PROVES: Non-existent unit symbol raises NotFoundError."""
    await set_super_admin_context(db_session, True)

    req = ConvertUnitRequest(
        from_unit_symbol="kN",
        to_unit_symbol=f"NON_EXISTENT_{uuid.uuid4().hex[:6]}",
        value=Decimal("1.0"),
    )

    with pytest.raises(NotFoundError):
        await MeasurementUnitService.convert_unit(db_session, req)
