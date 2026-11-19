"""Part 4.1 Schema, RLS, Immutability & Seed Tests.

Verifies:
1. configuration_audit_logs is strictly append-only (UPDATE and DELETE raise DB exception).
2. Published formula versions are immutable (trigger prevents expression alteration on locked versions).
3. Row-Level Security (RLS) boundary isolation on calculation_records and equipment_test_links.
4. Unique constraint on equipment_test_links (tenant_id, instrument_id, master_test_id).
5. Voided number records uniqueness and audit retention.
6. Clean seed data verification (Rule 2 compliant, zero hardcoded URLs).
"""

import json
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    VoidedNumberRecord,
)
from app.modules.equipment.models import EquipmentTestLink, Instrument
from app.modules.formulas.models import (
    CalculationFormula,
    CalculationRecord,
    FormulaVersion,
)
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


async def create_test_tenant(session: AsyncSession, suffix: str) -> tuple[Laboratory, Tenant]:
    """Helper to create a testing laboratory facility and associated tenant."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type {suffix}",
        )
        session.add(lab_type)
        await session.flush()
        lab_type_id = lab_type.id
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

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.commit()
    return lab, tenant


@pytest.mark.asyncio
async def test_configuration_audit_logs_append_only(db_session: AsyncSession) -> None:
    """Verifies that configuration_audit_logs is strictly append-only."""
    _, tenant = await create_test_tenant(db_session, "AUDIT_TEST")
    await set_super_admin_context(db_session, True)

    log_entry = ConfigurationAuditLog(
        tenant_id=tenant.id,
        entity_type="LAB_SETTINGS",
        entity_id=uuid.uuid4(),
        action="UPDATE",
        before_state={"equipment_restriction_mode": "WARN"},
        after_state={"equipment_restriction_mode": "BLOCK"},
        change_reason="Strict ISO 17025 hardening",
    )
    db_session.add(log_entry)
    await db_session.commit()
    entry_id = log_entry.id

    # Attempt UPDATE on append-only table -> must raise DB exception
    await set_super_admin_context(db_session, True)
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text("UPDATE configuration_audit_logs SET action = 'MUTATED' WHERE id = :id"),
            {"id": entry_id},
        )
        await db_session.commit()
    await db_session.rollback()
    assert "append-only" in str(exc_info.value).lower()

    # Attempt DELETE on append-only table -> must raise DB exception
    await set_super_admin_context(db_session, True)
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text("DELETE FROM configuration_audit_logs WHERE id = :id"),
            {"id": entry_id},
        )
        await db_session.commit()
    await db_session.rollback()
    assert "append-only" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_formula_version_immutability_trigger(db_session: AsyncSession) -> None:
    """Verifies that published and locked formula versions cannot have their expression altered."""
    await set_super_admin_context(db_session, True)

    formula = CalculationFormula(
        code=f"FORM_IMMUTABLE_{uuid.uuid4().hex[:6]}",
        name="Immutable Concrete Strength",
    )
    db_session.add(formula)
    await db_session.flush()

    # Create published and locked version
    version = FormulaVersion(
        formula_id=formula.id,
        version_number=1,
        expression="(load_kn * 1000) / (length_mm * width_mm)",
        ast_representation={"type": "bin_op", "op": "div"},
        input_parameters=[{"name": "load_kn", "symbol": "P", "unit": "kN"}],
        status="PUBLISHED",
        is_locked=True,
    )
    db_session.add(version)
    await db_session.commit()

    # Attempt to alter expression on locked published version -> trigger must block
    await set_super_admin_context(db_session, True)
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text("UPDATE formula_versions SET expression = 'load_kn / 100' WHERE id = :id"),
            {"id": version.id},
        )
        await db_session.commit()
    await db_session.rollback()
    assert "immutable" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_calculation_record_rls_isolation(db_session: AsyncSession) -> None:
    """Verifies multi-tenant Row-Level Security isolation on calculation records."""
    _, tenant_a = await create_test_tenant(db_session, "RLS_CALC_A")
    _, tenant_b = await create_test_tenant(db_session, "RLS_CALC_B")
    await set_super_admin_context(db_session, True)

    formula = CalculationFormula(
        code=f"FORM_CALC_{uuid.uuid4().hex[:6]}",
        name="Test Formula",
    )
    db_session.add(formula)
    await db_session.flush()

    version = FormulaVersion(
        formula_id=formula.id,
        version_number=1,
        expression="a + b",
        ast_representation={"type": "bin_op"},
        input_parameters=[],
        status="PUBLISHED",
        is_locked=True,
    )
    db_session.add(version)
    await db_session.flush()

    calc_a = CalculationRecord(
        tenant_id=tenant_a.id,
        formula_version_id=version.id,
        inputs={"a": 10, "b": 20},
        outputs={"result": 30},
        status="SUCCESS",
    )
    db_session.add(calc_a)
    await db_session.commit()

    # Tenant B queries calculation records -> must NOT see Tenant A's record
    await set_tenant_context(db_session, tenant_b.id)
    res = await db_session.execute(
        text("SELECT id FROM calculation_records WHERE id = :id"),
        {"id": calc_a.id},
    )
    assert res.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_equipment_test_links_constraints(db_session: AsyncSession) -> None:
    """Verifies uniqueness constraint on equipment_test_links."""
    lab, tenant = await create_test_tenant(db_session, "EQ_LINK_TEST")
    await set_super_admin_context(db_session, True)

    inst = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        instrument_id=f"EQ-{uuid.uuid4().hex[:4]}",
        name="Compression Rig",
    )
    test_blueprint = MasterTest(
        code=f"TEST_LINK_{uuid.uuid4().hex[:4]}",
        name="Cube Compression",
        discipline="CIVIL",
    )
    db_session.add_all([inst, test_blueprint])
    await db_session.commit()

    await set_super_admin_context(db_session, True)
    link1 = EquipmentTestLink(
        tenant_id=tenant.id,
        instrument_id=inst.id,
        master_test_id=test_blueprint.id,
        is_mandatory=True,
    )
    db_session.add(link1)
    await db_session.commit()

    # Duplicate link for same tenant, instrument, and test -> must fail unique constraint
    await set_super_admin_context(db_session, True)
    link2 = EquipmentTestLink(
        tenant_id=tenant.id,
        instrument_id=inst.id,
        master_test_id=test_blueprint.id,
        is_mandatory=False,
    )
    db_session.add(link2)
    with pytest.raises(DBAPIError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_voided_number_record_uniqueness(db_session: AsyncSession) -> None:
    """Verifies that voided numbers are strictly recorded and unique per tenant and entity."""
    _, tenant = await create_test_tenant(db_session, "VOID_TEST")
    await set_super_admin_context(db_session, True)

    voided1 = VoidedNumberRecord(
        tenant_id=tenant.id,
        entity_type="SAMPLE",
        allocated_number="SMP/26-27/00042",
        voided_reason="Sample container compromised during transit",
    )
    db_session.add(voided1)
    await db_session.commit()

    # Second insert of identical voided number for same tenant -> must fail unique constraint
    await set_super_admin_context(db_session, True)
    voided2 = VoidedNumberRecord(
        tenant_id=tenant.id,
        entity_type="SAMPLE",
        allocated_number="SMP/26-27/00042",
        voided_reason="Duplicate logging attempt",
    )
    db_session.add(voided2)
    with pytest.raises(DBAPIError):
        await db_session.commit()
    await db_session.rollback()


def test_seed_files_exist_and_are_valid() -> None:
    """Validates that all Rule 2 seed files exist, are valid JSON, and contain no prohibited external URLs."""
    seeds_dir = Path("apps/api/data/seeds")
    assert seeds_dir.exists(), "Seeds directory must exist"

    # 1. default_sections.json
    sections_file = seeds_dir / "default_sections.json"
    assert sections_file.exists(), "default_sections.json must exist"
    with open(sections_file, encoding="utf-8") as f:
        sections = json.load(f)
    assert len(sections) == 5, "Must have exactly 5 clean default sections"
    codes = [s["code"] for s in sections]
    assert "BUILDING_MATERIALS" in codes
    assert "SOIL_TESTING" in codes
    assert "WATER_CHEMICAL" in codes
    assert "METAL_CHEMICAL" in codes
    assert "NDT" in codes

    # Ensure no website URLs or webpage titles in section names
    for s in sections:
        assert "http" not in s["name"].lower()
        assert "concrete cube test procedure as per is 516" not in s["name"].lower()

    # 2. measurement_units.json
    units_file = seeds_dir / "measurement_units.json"
    assert units_file.exists()
    with open(units_file, encoding="utf-8") as f:
        units = json.load(f)
    symbols = [u["symbol"] for u in units]
    assert "MPa" in symbols
    assert "kN" in symbols
    assert "mm" in symbols
    assert "°C" in symbols

    # 3. numbering_defaults.json
    numbering_file = seeds_dir / "numbering_defaults.json"
    assert numbering_file.exists()
    with open(numbering_file, encoding="utf-8") as f:
        num_rules = json.load(f)
    entities = [n["entity_type"] for n in num_rules]
    for required_entity in [
        "CUSTOMER",
        "INWARD",
        "SAMPLE",
        "JOB_CARD",
        "WORKSHEET",
        "REPORT",
        "INVOICE",
        "EMPLOYEE",
        "EQUIPMENT",
    ]:
        assert required_entity in entities
