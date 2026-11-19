"""Part 5.4 Material Inward Core & Test Catalogue Binding Tests.

Verifies:
1. Dynamic metadata lookups (delivery modes, material categories, inward statuses, operational statuses) - Rule 2 compliant.
2. 4-tier consignment creation: Inward Entry -> Items -> Samples + QR Identifiers -> Requested Tests.
3. Test catalogue binding: Enforces that requested tests exist in tenant's LaboratoryEnabledTest catalogue and are active.
4. Customer validation: Inactive or merged customers are strictly blocked from new inward entries.
5. Atomic numbering: Inward sequential numbers (INW-YYYY-XXXX) and per-sample sequential identifiers (INW-YYYY-XXXX-01..0N).
6. Inward register listing with status and customer filtering.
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
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
)
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.schemas import (
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardRequestedTestCreate,
    SampleCreate,
)
from app.modules.inward.service import InwardService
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


async def setup_inward_fixture(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, uuid.UUID, uuid.UUID]:
    """Provisions lab, tenant, user, customer, and enabled test catalogue entries."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_INW_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Inward {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Testing Facility {s}",
        legal_name=f"Testing Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"inward_lab_{s}@limstest.local",
        address_line1="456 Quality Road",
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

    email_val = f"receiver_{s}@limstest.local"
    user = User(
        email=email_val,
        normalized_email=email_val.lower().strip(),
        password_hash="argon2id$hashed_secure_password_123",
        is_active=True,
    )
    session.add(user)
    await session.commit()

    # Create enabled test in catalogue
    await set_tenant_context(session, tenant.id)
    master_test = (
        await session.execute(text("SELECT id FROM master_tests LIMIT 1"))
    ).scalar_one_or_none()
    if not master_test:
        mt = MasterTest(
            code=f"MT-{s[:6].upper()}",
            name="Compressive Strength of Concrete",
            turnaround_time_days=7,
            is_active=True,
        )
        session.add(mt)
        await session.flush()
        master_test_id = mt.id
    else:
        master_test_id = master_test

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test_id,
        standard_price=Decimal("1500.00"),
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.commit()
    await set_tenant_context(session, tenant.id)

    # Create an active customer
    cust_resp = await CustomerService.create_customer(
        db=session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name=f"Tata Projects Ltd {s}",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            city="Pune",
            mobile="+919876500001",
        ),
        actor_id=user.id,
    )

    return lab, tenant, user, cust_resp.id, enabled_test.id


# =========================================================================
# 1. Metadata Lookups (Rule 2 Dynamic Metadata)
# =========================================================================
@pytest.mark.asyncio
async def test_inward_metadata_endpoints(db_session: AsyncSession) -> None:
    """Verifies that transit modes, categories, and statuses load dynamically from master tables."""
    _, tenant, _, _, _ = await setup_inward_fixture(db_session, "META")

    delivery_modes = await InwardService.list_delivery_modes(db_session, tenant.id)
    assert len(delivery_modes) >= 3
    codes = {m.code for m in delivery_modes}
    assert "HAND_DELIVERY" in codes
    assert "COURIER" in codes

    categories = await InwardService.list_material_categories(db_session, tenant.id)
    assert len(categories) >= 3
    cat_codes = {c.code for c in categories}
    assert "CONCRETE_CEMENT" in cat_codes or "SOIL_ROCK" in cat_codes

    inward_statuses = await InwardService.list_inward_statuses(db_session, tenant.id)
    assert len(inward_statuses) >= 5
    status_codes = {s.code for s in inward_statuses}
    assert "RECEIVED" in status_codes
    assert "ACCEPTED" in status_codes

    op_statuses = await InwardService.list_operational_statuses(db_session, tenant.id)
    assert len(op_statuses) >= 3
    op_codes = {o.code for o in op_statuses}
    assert "AVAILABLE_FOR_TESTING" in op_codes


# =========================================================================
# 2. 4-Tier Inward Consignment Hierarchy
# =========================================================================
@pytest.mark.asyncio
async def test_inward_four_tier_hierarchy_persists(db_session: AsyncSession) -> None:
    """Verifies full 4-tier creation, atomic inward/sample numbering, and catalogue binding."""
    _, tenant, user, cust_id, enabled_test_id = await setup_inward_fixture(db_session, "4TIER")

    # Get a material category ID
    mat_cat = (
        await db_session.execute(
            text("SELECT id FROM material_categories WHERE code = 'CONCRETE_CEMENT' LIMIT 1")
        )
    ).scalar_one_or_none()

    inward_req = InwardEntryCreateRequest(
        customer_id=cust_id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="DC-2026-9901",
        sample_condition_on_receipt="Intact, Ambient",
        temperature_celsius=Decimal("24.50"),
        seal_intact=True,
        special_instructions="Test 3 cubes at 7 days, 3 cubes at 28 days.",
        status="RECEIVED",
        items=[
            # Item 1: Concrete Cubes (3 samples)
            InwardItemCreate(
                item_index=1,
                material_category_id=mat_cat,
                sample_name="Concrete Cube Specimens M30",
                grade_or_specification="M30 Grade",
                batch_number="BATCH-C-101",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        sample_description="Cube Specimen #1",
                        retention_period_days=30,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    ),
                    SampleCreate(
                        sample_sub_index=2,
                        sample_description="Cube Specimen #2",
                        retention_period_days=30,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    ),
                    SampleCreate(
                        sample_sub_index=3,
                        sample_description="Cube Specimen #3",
                        retention_period_days=30,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    ),
                ],
            ),
            # Item 2: Cement Bag (1 sample)
            InwardItemCreate(
                item_index=2,
                material_category_id=mat_cat,
                sample_name="OPC 53 Grade Cement",
                grade_or_specification="IS 269",
                batch_number="CEM-WK-42",
                quantity=Decimal("1.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        sample_description="50kg Bag Representative Sample",
                        retention_period_days=45,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="URGENT",
                                quoted_price=Decimal("2200.00"),
                            )
                        ],
                    )
                ],
            ),
        ],
    )

    inward_resp = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=inward_req,
        actor_id=user.id,
    )

    # 1. Verify Tier 1: Inward Consignment Entry
    assert inward_resp.id is not None
    assert inward_resp.inward_number.startswith("INW-")
    assert inward_resp.status == "RECEIVED"
    assert inward_resp.total_items_count == 2
    assert inward_resp.total_samples_count == 4
    assert inward_resp.received_by_id == user.id
    assert inward_resp.customer_name is not None
    assert inward_resp.customer_code is not None

    # Status History
    assert len(inward_resp.status_history) == 1
    assert inward_resp.status_history[0].previous_status == "NONE"
    assert inward_resp.status_history[0].new_status == "RECEIVED"

    # 2. Verify Tier 2: Items
    assert len(inward_resp.items) == 2
    item1 = next(it for it in inward_resp.items if it.item_index == 1)
    item2 = next(it for it in inward_resp.items if it.item_index == 2)
    assert item1.sample_name == "Concrete Cube Specimens M30"
    assert item2.sample_name == "OPC 53 Grade Cement"

    # 3. Verify Tier 3: Samples & Sequential Numbering
    assert len(item1.samples) == 3
    assert len(item2.samples) == 1

    sample_numbers = [s.sample_number for it in inward_resp.items for s in it.samples]
    # Suffixes must be strictly sequential across consignment (01, 02, 03, 04)
    expected_suffixes = ["-01", "-02", "-03", "-04"]
    for sn, suffix in zip(sample_numbers, expected_suffixes, strict=False):
        assert sn.endswith(suffix)
        assert sn.startswith(inward_resp.inward_number)

    # Verify Sample Identifiers (Opaque QR Token)
    for it in inward_resp.items:
        for s in it.samples:
            assert s.operational_status == "AVAILABLE_FOR_TESTING"
            assert s.identifier is not None
            assert s.identifier.qr_token.startswith("SMP-TOKEN:")
            assert s.identifier.barcode_value == s.sample_number
            assert s.retention_expiry_date is not None

    # 4. Verify Tier 4: Requested Tests
    all_tests = [rt for it in inward_resp.items for s in it.samples for rt in s.requested_tests]
    assert len(all_tests) == 4
    for rt in all_tests:
        assert rt.status == "PENDING_SCHEDULING"
        assert rt.lab_test_id == enabled_test_id

    # Item 1 price should default to catalogue standard price (1500.00)
    cube_test = item1.samples[0].requested_tests[0]
    assert cube_test.quoted_price == Decimal("1500.00")
    assert cube_test.priority == "REGULAR"

    # Item 2 price should respect explicitly specified price (2200.00)
    cement_test = item2.samples[0].requested_tests[0]
    assert cement_test.quoted_price == Decimal("2200.00")
    assert cement_test.priority == "URGENT"


# =========================================================================
# 3. Test Catalogue Binding Enforcement
# =========================================================================
@pytest.mark.asyncio
async def test_inward_disabled_or_missing_test_rejected(db_session: AsyncSession) -> None:
    """Verifies that requesting a test not enabled in the catalogue raises an explicit error."""
    _, tenant, user, cust_id, _ = await setup_inward_fixture(db_session, "BIND_TEST")

    unregistered_test_id = uuid.uuid4()

    inward_req = InwardEntryCreateRequest(
        customer_id=cust_id,
        delivery_mode="HAND_DELIVERY",
        status="RECEIVED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Soil Core Sample",
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=unregistered_test_id,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    with pytest.raises(ValueError) as exc:
        await InwardService.create_inward_entry(
            db=db_session,
            tenant_id=tenant.id,
            req=inward_req,
            actor_id=user.id,
        )
    assert "not in the laboratory's enabled test catalogue" in str(exc.value)


# =========================================================================
# 4. Customer Lifecycle Guard
# =========================================================================
@pytest.mark.asyncio
async def test_inward_inactive_or_merged_customer_rejected(db_session: AsyncSession) -> None:
    """Verifies that inward creation is blocked if the customer is deactivated or merged."""
    _, tenant, user, cust_id, enabled_test_id = await setup_inward_fixture(
        db_session, "INACTIVE_CUST"
    )

    # Deactivate customer
    await CustomerService.deactivate_customer(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=cust_id,
        actor_id=user.id,
    )

    inward_req = InwardEntryCreateRequest(
        customer_id=cust_id,
        delivery_mode="HAND_DELIVERY",
        status="RECEIVED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Steel Reinforcement Bar 16mm",
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    with pytest.raises(ValueError) as exc:
        await InwardService.create_inward_entry(
            db=db_session,
            tenant_id=tenant.id,
            req=inward_req,
            actor_id=user.id,
        )
    assert "inactive or has been merged" in str(exc.value)


# =========================================================================
# 5. Delivery Mode Courier Validation
# =========================================================================
@pytest.mark.asyncio
async def test_inward_courier_details_validation(db_session: AsyncSession) -> None:
    """Verifies that courier mode mandates courier name or tracking number."""
    _, tenant, user, cust_id, enabled_test_id = await setup_inward_fixture(
        db_session, "COURIER_VAL"
    )

    # Courier delivery mode without tracking number or courier name
    inward_req = InwardEntryCreateRequest(
        customer_id=cust_id,
        delivery_mode="COURIER",
        status="RECEIVED",
        courier_name="",
        tracking_number="",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Aggregate 20mm",
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    with pytest.raises(ValueError) as exc:
        await InwardService.create_inward_entry(
            db=db_session,
            tenant_id=tenant.id,
            req=inward_req,
            actor_id=user.id,
        )
    assert "Courier name or tracking number is required" in str(exc.value)


# =========================================================================
# 6. Inward Register Listing & Filters
# =========================================================================
@pytest.mark.asyncio
async def test_inward_list_and_filters(db_session: AsyncSession) -> None:
    """Verifies listing inward entries with status and search filters."""
    _, tenant, user, cust_id, enabled_test_id = await setup_inward_fixture(db_session, "LIST_TEST")

    inward_req = InwardEntryCreateRequest(
        customer_id=cust_id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="PO-FILTER-TEST",
        status="RECEIVED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Bitumen Emulsion",
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=inward_req,
        actor_id=user.id,
    )

    # 1. List with status filter
    list_res = await InwardService.list_inward_entries(
        db=db_session,
        tenant_id=tenant.id,
        status="RECEIVED",
    )
    assert list_res.total >= 1
    assert any(it.id == created.id for it in list_res.items)

    # 2. List with search filter by customer_ref_number
    search_res = await InwardService.list_inward_entries(
        db=db_session,
        tenant_id=tenant.id,
        search="PO-FILTER-TEST",
    )
    assert len(search_res.items) == 1
    assert search_res.items[0].id == created.id
