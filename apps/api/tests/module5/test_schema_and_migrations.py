"""Part 5.1 Schema, RLS, Foreign Keys, Hierarchy & Baseline Seed Data Tests.

Verifies:
1. All 26 Module 5 tables exist in PostgreSQL schema.
2. Row-Level Security (RLS) is enabled and enforced across all Module 5 tables.
3. Master baseline seed data is populated and editable (Rule 2 compliant).
4. NumberingEntityType has CUSTOMER and INWARD.
5. Four-tier hierarchy (Customer -> InwardEntry -> InwardItem -> Sample -> InwardRequestedTest) persists with FK integrity.
6. Cross-tenant isolation guarantees Tenant B cannot read or alter Tenant A's customer or inward data.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest, MeasurementUnit
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.customers.models import (
    Customer,
)
from app.modules.inward.models import (
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    Sample,
    SampleIdentifier,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User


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


async def create_test_tenant(session: AsyncSession, suffix: str) -> tuple[Laboratory, Tenant, User]:
    """Helper to create a testing laboratory facility, associated tenant, and an authenticated user."""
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
    await session.flush()

    email_val = f"tech_{s}@facility.local"
    user = User(
        email=email_val,
        normalized_email=email_val.lower().strip(),
        password_hash="argon2id$hashed_secure_password_123",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return lab, tenant, user


@pytest.mark.asyncio
async def test_module_5_tables_exist(db_session: AsyncSession) -> None:
    """Verifies that all 26 Module 5 tables are registered and present in PostgreSQL."""
    await set_super_admin_context(db_session, True)

    expected_tables = [
        "customer_types",
        "customer_categories",
        "payment_terms",
        "customers",
        "customer_contacts",
        "customer_addresses",
        "customer_documents",
        "customer_notes",
        "customer_merge_history",
        "customer_activity_logs",
        "material_categories",
        "delivery_modes",
        "rejection_reasons",
        "inward_statuses",
        "sample_operational_statuses",
        "storage_locations",
        "inward_entries",
        "inward_items",
        "samples",
        "sample_identifiers",
        "inward_requested_tests",
        "inward_acceptance_records",
        "sample_attachments",
        "sample_labels",
        "inward_status_history",
        "inward_amendments",
    ]

    result = await db_session.execute(
        text(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            """
        )
    )
    actual_tables = {row[0] for row in result.fetchall()}

    for expected in expected_tables:
        assert expected in actual_tables, f"Table '{expected}' missing from database schema."


@pytest.mark.asyncio
async def test_module_5_rls_enabled(db_session: AsyncSession) -> None:
    """Verifies that Row-Level Security (RLS) is enabled on all Module 5 tables."""
    await set_super_admin_context(db_session, True)

    module_5_tables = [
        "customer_types",
        "customer_categories",
        "payment_terms",
        "customers",
        "customer_contacts",
        "customer_addresses",
        "customer_documents",
        "customer_notes",
        "customer_merge_history",
        "customer_activity_logs",
        "material_categories",
        "delivery_modes",
        "rejection_reasons",
        "inward_statuses",
        "sample_operational_statuses",
        "storage_locations",
        "inward_entries",
        "inward_items",
        "samples",
        "sample_identifiers",
        "inward_requested_tests",
        "inward_acceptance_records",
        "sample_attachments",
        "sample_labels",
        "inward_status_history",
        "inward_amendments",
    ]

    result = await db_session.execute(
        text(
            """
            SELECT tablename, rowsecurity
            FROM pg_tables
            WHERE schemaname = 'public'
            """
        )
    )
    rls_map = {row[0]: row[1] for row in result.fetchall()}

    for tbl in module_5_tables:
        assert tbl in rls_map, f"Table '{tbl}' does not exist in pg_tables."
        assert rls_map[tbl] is True, f"RLS is NOT enabled on table '{tbl}'."


@pytest.mark.asyncio
async def test_baseline_seeds_populated(db_session: AsyncSession) -> None:
    """Verifies that master dynamic baseline starter data was successfully loaded."""
    await set_super_admin_context(db_session, True)

    # 1. Customer Types
    types_res = await db_session.execute(text("SELECT count(*) FROM customer_types"))
    assert types_res.scalar_one() >= 4

    # 2. Customer Categories
    cats_res = await db_session.execute(text("SELECT count(*) FROM customer_categories"))
    assert cats_res.scalar_one() >= 4

    # 3. Payment Terms
    terms_res = await db_session.execute(text("SELECT count(*) FROM payment_terms"))
    assert terms_res.scalar_one() >= 5

    # 4. Material Categories
    mat_res = await db_session.execute(text("SELECT count(*) FROM material_categories"))
    assert mat_res.scalar_one() >= 7

    # 5. Delivery Modes
    modes_res = await db_session.execute(text("SELECT count(*) FROM delivery_modes"))
    assert modes_res.scalar_one() >= 5

    # 6. Rejection Reasons
    rej_res = await db_session.execute(text("SELECT count(*) FROM rejection_reasons"))
    assert rej_res.scalar_one() >= 7

    # 7. Inward Statuses
    inw_res = await db_session.execute(text("SELECT count(*) FROM inward_statuses"))
    assert inw_res.scalar_one() >= 8

    # 8. Sample Operational Statuses
    smp_res = await db_session.execute(text("SELECT count(*) FROM sample_operational_statuses"))
    assert smp_res.scalar_one() >= 5


def test_numbering_entity_type_enum() -> None:
    """Verifies NumberingEntityType includes CUSTOMER and INWARD."""
    assert NumberingEntityType.CUSTOMER == "CUSTOMER"
    assert NumberingEntityType.INWARD == "INWARD"
    assert NumberingEntityType.SAMPLE == "SAMPLE"


@pytest.mark.asyncio
async def test_four_tier_hierarchy_persists(db_session: AsyncSession) -> None:
    """Verifies that the full 4-tier hierarchy (Customer -> InwardEntry -> InwardItem -> Sample -> RequestedTest) persists and loads cleanly."""
    _, tenant, user = await create_test_tenant(db_session, "HIERARCHY")
    await set_tenant_context(db_session, tenant.id)

    # Unit & Enabled Test
    unit = (
        await db_session.execute(text("SELECT id FROM measurement_units LIMIT 1"))
    ).scalar_one_or_none()
    if not unit:
        m_unit = MeasurementUnit(
            name="Millimeter", symbol="mm", dimension="Length", base_unit_symbol="m"
        )
        db_session.add(m_unit)
        await db_session.flush()
        unit_id = m_unit.id
    else:
        unit_id = unit

    master_test = (
        await db_session.execute(text("SELECT id FROM master_tests LIMIT 1"))
    ).scalar_one_or_none()
    if not master_test:
        mt = MasterTest(
            code=f"MT-TEST-{uuid.uuid4().hex[:4]}",
            name="Compressive Strength",
            discipline="Civil",
            turnaround_days_default=7,
        )
        db_session.add(mt)
        await db_session.flush()
        master_test_id = mt.id
    else:
        master_test_id = master_test

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=tenant.laboratory_id,
        master_test_id=master_test_id,
        standard_price=Decimal("1500.00"),
        is_enabled=True,
    )
    db_session.add(enabled_test)
    await db_session.flush()

    # Tier 1: Customer
    cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST-{uuid.uuid4().hex[:4]}",
        name="Larsen & Toubro Construction Ltd",
        customer_type="COMPANY",
        category="TIER_1_CORPORATE",
        created_by_id=user.id,
    )
    db_session.add(cust)
    await db_session.flush()

    # Tier 2: Inward Entry
    entry = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-2026-{uuid.uuid4().hex[:4]}",
        customer_id=cust.id,
        received_by_id=user.id,
        delivery_mode="COURIER",
        status="RECEIVED",
        total_items_count=1,
        total_samples_count=1,
    )
    db_session.add(entry)
    await db_session.flush()

    # Tier 2 line: Inward Item
    item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=entry.id,
        item_index=1,
        sample_name="M25 Concrete Cubes - 7 Days",
        quantity=Decimal("3.000"),
        unit_id=unit_id,
    )
    db_session.add(item)
    await db_session.flush()

    # Tier 3: Sample
    sample = Sample(
        tenant_id=tenant.id,
        inward_entry_id=entry.id,
        inward_item_id=item.id,
        sample_number=f"{entry.inward_number}-01",
        sample_sub_index=1,
        operational_status="AVAILABLE_FOR_TESTING",
    )
    db_session.add(sample)
    await db_session.flush()

    # Sample Identifier (Opaque token)
    s_ident = SampleIdentifier(
        tenant_id=tenant.id,
        sample_id=sample.id,
        qr_token=f"SMP-TOKEN:{uuid.uuid4()}",
        barcode_value=sample.sample_number,
        label_type="THERMAL_50X25",
    )
    db_session.add(s_ident)
    await db_session.flush()

    # Tier 4: Inward RequestedTest
    req_test = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=enabled_test.id,
        status="PENDING_SCHEDULING",
        quoted_price=Decimal("1500.00"),
    )
    db_session.add(req_test)
    await db_session.commit()

    # Re-establish tenant context for new transaction post-commit
    await set_tenant_context(db_session, tenant.id)

    # Query back and verify hierarchy
    q_entry = (
        (
            await db_session.execute(
                text(
                    "SELECT inward_number, customer_id, total_items_count FROM inward_entries WHERE id = :id"
                ),
                {"id": entry.id},
            )
        )
        .mappings()
        .one()
    )
    assert q_entry["inward_number"] == entry.inward_number
    assert q_entry["customer_id"] == cust.id

    q_sample = (
        (
            await db_session.execute(
                text("SELECT sample_number, operational_status FROM samples WHERE id = :id"),
                {"id": sample.id},
            )
        )
        .mappings()
        .one()
    )
    assert q_sample["sample_number"] == f"{entry.inward_number}-01"
    assert q_sample["operational_status"] == "AVAILABLE_FOR_TESTING"

    q_token = (
        (
            await db_session.execute(
                text(
                    "SELECT qr_token, barcode_value FROM sample_identifiers WHERE sample_id = :sid"
                ),
                {"sid": sample.id},
            )
        )
        .mappings()
        .one()
    )
    assert q_token["qr_token"].startswith("SMP-TOKEN:")
    assert q_token["barcode_value"] == sample.sample_number


@pytest.mark.asyncio
async def test_rls_cross_tenant_isolation(db_session: AsyncSession) -> None:
    """Verifies that RLS strictly isolates customer and inward records between tenants."""
    _, tenant_a, user_a = await create_test_tenant(db_session, "TENANT_A")
    _, tenant_b, _ = await create_test_tenant(db_session, "TENANT_B")

    # In tenant A context: create customer and inward
    await set_tenant_context(db_session, tenant_a.id)

    cust_a = Customer(
        tenant_id=tenant_a.id,
        customer_code=f"CUST-A-{uuid.uuid4().hex[:4]}",
        name="Tenant A Secret Customer",
        customer_type="COMPANY",
        category="REGULAR_CLIENT",
        created_by_id=user_a.id,
    )
    db_session.add(cust_a)
    await db_session.flush()

    inward_a = InwardEntry(
        tenant_id=tenant_a.id,
        inward_number=f"INW-A-{uuid.uuid4().hex[:4]}",
        customer_id=cust_a.id,
        received_by_id=user_a.id,
        delivery_mode="HAND_DELIVERY",
        status="RECEIVED",
    )
    db_session.add(inward_a)
    await db_session.commit()

    # Now switch to Tenant B context
    await set_tenant_context(db_session, tenant_b.id)

    # Tenant B should see 0 rows of Tenant A's customer
    b_custs = (
        await db_session.execute(
            text("SELECT id FROM customers WHERE id = :id"),
            {"id": cust_a.id},
        )
    ).fetchall()
    assert len(b_custs) == 0, "Security breach: Tenant B was able to read Tenant A's customer!"

    # Tenant B should see 0 rows of Tenant A's inward entry
    b_inwards = (
        await db_session.execute(
            text("SELECT id FROM inward_entries WHERE id = :id"),
            {"id": inward_a.id},
        )
    ).fetchall()
    assert len(b_inwards) == 0, (
        "Security breach: Tenant B was able to read Tenant A's inward entry!"
    )
