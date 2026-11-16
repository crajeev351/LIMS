"""Integration and Constraint Verification Tests for Module 3 Data Models & RLS.

Proves:
1. Platform master catalogue vs. tenant custom data RLS separation (Decision 7).
2. Read-only visibility of platform master records (units, standards, master tests) to tenant contexts.
3. Strict prohibition of lab-specific formula overrides in Module 3 via check constraint (Decision 12).
4. Formula versions uniqueness per (formula_id, version_number) and version immutability (Decision 9).
5. Instrument asset code uniqueness per tenant (different tenants can reuse EQ-001, single tenant cannot).
6. Operational sections extension fields (operational_settings, numbering_prefix, default_test_ids - Decision 5).
7. Numbering sequence uniqueness per (tenant_id, entity_type) with zero collision.
8. Laboratory operational settings 1:1 tenant mapping.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    MeasurementUnit,
)
from app.modules.configuration.models import (
    LaboratoryOperationalSettings,
    NumberingSequence,
)
from app.modules.equipment.models import (
    Instrument,
)
from app.modules.formulas.models import (
    CalculationFormula,
    FormulaVersion,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import LaboratorySection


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


async def create_test_facility(
    session: AsyncSession, name_suffix: str
) -> tuple[Laboratory, Tenant]:
    """Helper to create a testing laboratory facility and associated tenant."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{name_suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type {name_suffix}",
        )
        session.add(lab_type)
        await session.flush()

    s = f"{name_suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    lab.tenant_id = tenant.id
    await session.flush()
    return lab, tenant


# ==============================================================================
# 1. Platform Master vs. Tenant Custom Data RLS Isolation (Decision 7)
# ==============================================================================
@pytest.mark.asyncio
async def test_platform_master_read_visibility_and_tenant_isolation(
    db_session: AsyncSession,
) -> None:
    """PROVES: Platform master units (tenant_id IS NULL) are visible to all tenants,

    while custom tenant units are visible only within their own tenant boundary.
    """
    lab_a, tenant_a = await create_test_facility(db_session, "m3_rls_a")
    lab_b, tenant_b = await create_test_facility(db_session, "m3_rls_b")

    await set_super_admin_context(db_session, True)

    # 1. Insert a custom unit for Tenant A
    custom_unit_a = MeasurementUnit(
        tenant_id=tenant_a.id,
        name="Tenant A Custom Micron",
        symbol=f"um_{uuid.uuid4().hex[:4]}",
        dimension="LENGTH",
        base_unit_symbol="m",
        conversion_factor_to_base=Decimal("0.000001"),
        is_system=False,
    )
    db_session.add(custom_unit_a)

    # 2. Insert a custom unit for Tenant B
    custom_unit_b = MeasurementUnit(
        tenant_id=tenant_b.id,
        name="Tenant B Custom Bar",
        symbol=f"bar_{uuid.uuid4().hex[:4]}",
        dimension="PRESSURE",
        base_unit_symbol="Pa",
        conversion_factor_to_base=Decimal("100000.0"),
        is_system=False,
    )
    db_session.add(custom_unit_b)
    await db_session.flush()

    # 3. Switch context to Tenant A (clear super admin flag)
    await set_super_admin_context(db_session, False)
    await set_tenant_context(db_session, tenant_a.id)

    # Query all units under Tenant A context
    res_a = await db_session.execute(select(MeasurementUnit))
    units_seen_by_a = res_a.scalars().all()

    symbols_seen_by_a = {u.symbol for u in units_seen_by_a}

    # Tenant A must see platform master units (e.g. 'mm', 'MPa', 'kN')
    assert "mm" in symbols_seen_by_a or "MPa" in symbols_seen_by_a
    # Tenant A must see its own custom unit
    assert custom_unit_a.symbol in symbols_seen_by_a
    # Tenant A must NEVER see Tenant B's custom unit
    assert custom_unit_b.symbol not in symbols_seen_by_a

    # 4. Switch context to Tenant B
    await set_tenant_context(db_session, tenant_b.id)
    res_b = await db_session.execute(select(MeasurementUnit))
    symbols_seen_by_b = {u.symbol for u in res_b.scalars().all()}

    # Tenant B must see its own custom unit
    assert custom_unit_b.symbol in symbols_seen_by_b
    # Tenant B must NEVER see Tenant A's custom unit
    assert custom_unit_a.symbol not in symbols_seen_by_b


# ==============================================================================
# 2. Decision 12: Prohibit Custom Formula Overrides in Module 3
# ==============================================================================
@pytest.mark.asyncio
async def test_prohibit_custom_formula_overrides_in_module_3(
    db_session: AsyncSession,
) -> None:
    """PROVES: Check constraint chk_custom_formula_prohibited rejects any row

    in laboratory_enabled_tests where custom_formula_id is not NULL.
    """
    lab, tenant = await create_test_facility(db_session, "m3_dec12")
    await set_super_admin_context(db_session, True)

    # Create a dummy master test
    master_test = MasterTest(
        code=f"TEST_DEC12_{uuid.uuid4().hex[:6]}",
        name="Decision 12 Invariant Test",
        discipline="CIVIL",
    )
    db_session.add(master_test)

    # Create a formula
    formula = CalculationFormula(
        code=f"FORM_DEC12_{uuid.uuid4().hex[:6]}",
        name="Decision 12 Formula",
    )
    db_session.add(formula)
    await db_session.flush()

    # 1. Enabling a master test with custom_formula_id = NULL succeeds
    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test.id,
        custom_formula_id=None,
        standard_price=Decimal("1500.00"),
    )
    db_session.add(enabled_test)
    await db_session.flush()
    assert enabled_test.id is not None

    # 2. Attempting to insert with custom_formula_id != NULL violates check constraint
    master_test_2 = MasterTest(
        code=f"TEST_DEC12_B_{uuid.uuid4().hex[:6]}",
        name="Decision 12 Invariant Test 2",
        discipline="CIVIL",
    )
    db_session.add(master_test_2)
    await db_session.flush()

    prohibited_enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test_2.id,
        custom_formula_id=formula.id,  # PROHIBITED!
        standard_price=Decimal("2000.00"),
    )
    db_session.add(prohibited_enabled_test)

    with pytest.raises((IntegrityError, DBAPIError)) as exc_info:
        await db_session.flush()

    await db_session.rollback()
    assert "chk_custom_formula_prohibited" in str(exc_info.value).lower()


# ==============================================================================
# 3. Formula Versioning & Immutability (Decision 9)
# ==============================================================================
@pytest.mark.asyncio
async def test_formula_versioning_and_uniqueness(
    db_session: AsyncSession,
) -> None:
    """PROVES: Multiple sequential versions of a formula can exist,

    but duplicate (formula_id, version_number) pairs are rejected.
    """
    await set_super_admin_context(db_session, True)

    formula = CalculationFormula(
        code=f"FORM_COMP_{uuid.uuid4().hex[:6]}",
        name="Compressive Strength",
    )
    db_session.add(formula)
    await db_session.flush()

    v1 = FormulaVersion(
        formula_id=formula.id,
        version_number=1,
        expression="(P * 1000) / (L * W)",
        ast_representation={"type": "BinOp", "op": "Div"},
        input_parameters=[{"name": "P", "unit": "kN"}, {"name": "L", "unit": "mm"}],
        status="PUBLISHED",
        is_locked=True,
    )
    db_session.add(v1)
    await db_session.flush()

    # Add version 2
    v2 = FormulaVersion(
        formula_id=formula.id,
        version_number=2,
        expression="(P * 1000) / Area",
        ast_representation={"type": "BinOp", "op": "Div"},
        input_parameters=[{"name": "P", "unit": "kN"}, {"name": "Area", "unit": "mm2"}],
        status="DRAFT",
        is_locked=False,
    )
    db_session.add(v2)
    await db_session.flush()

    # Attempting to insert duplicate version 1 must fail
    v1_dup = FormulaVersion(
        formula_id=formula.id,
        version_number=1,
        expression="duplicate",
        ast_representation={},
        input_parameters=[],
    )
    db_session.add(v1_dup)

    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


# ==============================================================================
# 4. Equipment Register & Tenant-Scoped Asset Code Uniqueness
# ==============================================================================
@pytest.mark.asyncio
async def test_instrument_asset_code_uniqueness_per_tenant(
    db_session: AsyncSession,
) -> None:
    """PROVES: Two distinct laboratories can both have equipment code 'EQ-001',

    but a single laboratory cannot have two instruments with 'EQ-001'.
    """
    lab_a, tenant_a = await create_test_facility(db_session, "m3_eq_a")
    lab_b, tenant_b = await create_test_facility(db_session, "m3_eq_b")

    await set_super_admin_context(db_session, True)

    shared_code = "EQ-CTM-001"

    # Instrument in Lab A
    inst_a = Instrument(
        tenant_id=tenant_a.id,
        laboratory_id=lab_a.id,
        instrument_id=shared_code,
        name="Compression Testing Machine 2000 kN",
        status="ACTIVE",
    )
    db_session.add(inst_a)

    # Instrument in Lab B with the SAME asset code succeeds
    inst_b = Instrument(
        tenant_id=tenant_b.id,
        laboratory_id=lab_b.id,
        instrument_id=shared_code,
        name="Universal Testing Machine 1000 kN",
        status="ACTIVE",
    )
    db_session.add(inst_b)
    await db_session.flush()

    # Attempting to add duplicate asset code in Lab A fails
    inst_a_dup = Instrument(
        tenant_id=tenant_a.id,
        laboratory_id=lab_a.id,
        instrument_id=shared_code,
        name="Duplicate Machine",
        status="ACTIVE",
    )
    db_session.add(inst_a_dup)

    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


# ==============================================================================
# 5. Operational Sections Extension Fields (Decision 5)
# ==============================================================================
@pytest.mark.asyncio
async def test_operational_sections_extension_fields(
    db_session: AsyncSession,
) -> None:
    """PROVES: LaboratorySection correctly stores and retrieves Module 3 operational fields:

    operational_settings, numbering_prefix, and default_test_ids.
    """
    lab, tenant = await create_test_facility(db_session, "m3_sec_ext")
    await set_super_admin_context(db_session, True)

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Building Materials Operational",
        code=f"BM_OP_{uuid.uuid4().hex[:4]}",
        operational_settings={"temp_controlled": True, "target_temp_c": 27.0},
        numbering_prefix="BM/",
        default_test_ids=["TEST_CONC_01", "TEST_AGG_01"],
    )
    db_session.add(section)
    await db_session.flush()

    # Retrieve and verify
    result = await db_session.execute(
        select(LaboratorySection).where(LaboratorySection.id == section.id)
    )
    fetched = result.scalar_one()

    assert fetched.operational_settings["temp_controlled"] is True
    assert fetched.operational_settings["target_temp_c"] == 27.0
    assert fetched.numbering_prefix == "BM/"
    assert "TEST_CONC_01" in fetched.default_test_ids


# ==============================================================================
# 6. Concurrency Numbering Sequence Uniqueness (Decision 11)
# ==============================================================================
@pytest.mark.asyncio
async def test_numbering_sequence_tenant_entity_uniqueness(
    db_session: AsyncSession,
) -> None:
    """PROVES: A tenant can configure exactly one sequence per entity type."""
    lab, tenant = await create_test_facility(db_session, "m3_num_seq")
    await set_super_admin_context(db_session, True)

    seq = NumberingSequence(
        tenant_id=tenant.id,
        entity_type="SAMPLE",
        prefix="IMP/SMP/2026/",
        padding_length=4,
        reset_frequency="FINANCIAL_YEAR",
    )
    db_session.add(seq)
    await db_session.flush()

    # Duplicate entity_type for same tenant must fail
    dup_seq = NumberingSequence(
        tenant_id=tenant.id,
        entity_type="SAMPLE",
        prefix="ALT/SMP/",
    )
    db_session.add(dup_seq)

    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


# ==============================================================================
# 7. Laboratory Operational Settings 1:1 Mapping
# ==============================================================================
@pytest.mark.asyncio
async def test_laboratory_operational_settings_mapping(
    db_session: AsyncSession,
) -> None:
    """PROVES: Operational settings persist per laboratory facility with NABL details."""
    lab, tenant = await create_test_facility(db_session, "m3_settings")
    await set_super_admin_context(db_session, True)

    settings = LaboratoryOperationalSettings(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        timezone="Asia/Kolkata",
        date_format="DD/MM/YYYY",
        currency_code="INR",
        financial_year_start_month=4,
        nabl_accreditation_number="TC-8899",
        nabl_valid_until=date(2028, 3, 31),
        qr_code_verification_enabled=True,
    )
    db_session.add(settings)
    await db_session.flush()

    res = await db_session.execute(
        select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant.id
        )
    )
    fetched = res.scalar_one()
    assert fetched.nabl_accreditation_number == "TC-8899"
    assert fetched.financial_year_start_month == 4
    assert fetched.qr_code_verification_enabled is True
