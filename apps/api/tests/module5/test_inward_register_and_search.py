"""Part 5.8 Inward Register, Multi-Criteria Search, Specimen Search & Detail Tests.

Verifies:
1. Centralized inward register retrieval with multi-criteria filtering (status, customer, date range, delivery mode).
2. Register server-side pagination with accurate total counts and page counts.
3. CSV register export with formula injection sanitization (=, +, -, @) and UTF-8 BOM.
4. Universal inward search across inward numbers, tracking numbers, customer names, and blind-indexed mobile/GSTIN.
5. Specimen search by barcode value, sample name, and requested test catalogue name.
6. Comprehensive 10-dimension Inward Detail View aggregation (PDF Section 10).
7. Strict cross-tenant isolation on register and search operations.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.schemas import (
    InwardAcceptanceDecisionRequest,
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardRequestedTestCreate,
    SampleCreate,
)
from app.modules.inward.service import InwardService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership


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


async def setup_register_fixture(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, uuid.UUID, uuid.UUID]:
    """Provisions lab, tenant, user with profile, customer, and enabled test catalogue entries."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_REG_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Register {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Register Facility {s}",
        legal_name=f"Register Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"reg_lab_{s}@limstest.local",
        address_line1="101 Logistics Boulevard",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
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

    user = User(
        email=f"clerk_{s}@limstest.local",
        normalized_email=f"clerk_{s}@limstest.local",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$fake_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    session.add(membership)
    await session.flush()

    profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=membership.id,
        employee_id=f"EMP-{s[:6].upper()}",
        full_name=f"Receiving Clerk {s}",
        official_email=f"clerk_{s}@limstest.local",
        mobile_number="+919876543210",
        designation="Inward Receiving Officer",
    )
    session.add(profile)
    await session.flush()

    # Create Customer via CustomerService
    await set_tenant_context(session, tenant.id)
    cust_req = CustomerCreateRequest(
        name=f"Infrastructure Corp {s}",
        customer_type="COMPANY",
        category="TIER_1_CORPORATE",
        gstin="27AAPCU9999F1Z5",
        pan="AAPCU9999F",
        email=f"billing_{s}@infracorp.local",
        mobile="+919876543210",
        billing_address="Plot 55 Industrial Estate",
        city="Mumbai",
        state="Maharashtra",
        postal_code="400055",
    )
    customer = await CustomerService.create_customer(session, tenant.id, cust_req, user.id)

    # Provision Master Test and Enabled Test
    await set_super_admin_context(session, True)
    mt = MasterTest(
        code=f"MT-REG-{uuid.uuid4().hex[:8].upper()}",
        name=f"Compressive Strength Test {s}",
        discipline="MECHANICAL_CIVIL",
        is_active=True,
    )
    session.add(mt)
    await session.flush()

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mt.id,
        is_enabled=True,
        standard_price=Decimal("1500.00"),
    )
    session.add(enabled_test)
    await session.flush()
    await session.commit()

    return lab, tenant, user, customer.id, enabled_test.id


@pytest.mark.asyncio
async def test_inward_register_multi_criteria_filtering(db_session: AsyncSession) -> None:
    """Verifies filtering by status, customer, date range, and delivery mode on inward register."""
    session = db_session
    suffix = "filt"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    # Create Entry 1: COURIER, RECEIVED
    now = datetime.now(UTC)
    req1 = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="COURIER",
        courier_name="Blue Dart",
        tracking_number="BD-100200300",
        customer_ref_number="DC-2026-001",
        received_date=now - timedelta(days=2),
        status="RECEIVED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Concrete Cubes M30",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry1 = await InwardService.create_inward_entry(session, tenant.id, req1, user.id)

    # Create Entry 2: HAND_DELIVERY, ACCEPTED
    req2 = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="CHALLAN-99",
        received_date=now - timedelta(days=1),
        status="ACCEPTED",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Effluent Water Sample",
                quantity=Decimal("2.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="URGENT",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry2 = await InwardService.create_inward_entry(session, tenant.id, req2, user.id)

    # 1. Test single status filter
    reg_acc = await InwardService.get_inward_register(
        session, tenant.id, status="ACCEPTED", page=1, page_size=10
    )
    assert reg_acc.total == 1
    assert reg_acc.items[0].inward_number == entry2.inward_number
    assert reg_acc.items[0].status == "ACCEPTED"
    assert "Effluent Water" in reg_acc.items[0].materials_summary
    assert reg_acc.items[0].requested_tests_count == 1

    # 2. Test comma-separated status filter (RECEIVED,ACCEPTED)
    reg_multi = await InwardService.get_inward_register(
        session, tenant.id, status="RECEIVED,ACCEPTED", page=1, page_size=10
    )
    assert reg_multi.total == 2

    # 3. Test delivery_mode filter
    reg_courier = await InwardService.get_inward_register(
        session, tenant.id, delivery_mode="COURIER", page=1, page_size=10
    )
    assert reg_courier.total == 1
    assert reg_courier.items[0].inward_number == entry1.inward_number
    assert reg_courier.items[0].delivery_mode == "COURIER"

    # 4. Test customer_id filter
    reg_cust = await InwardService.get_inward_register(
        session, tenant.id, customer_id=customer_id, page=1, page_size=10
    )
    assert reg_cust.total == 2

    # 5. Test date range filter (only entry 1 in window)
    d_start = now - timedelta(days=3)
    d_end = now - timedelta(days=1, hours=12)
    reg_date = await InwardService.get_inward_register(
        session, tenant.id, date_from=d_start, date_to=d_end, page=1, page_size=10
    )
    assert reg_date.total == 1
    assert reg_date.items[0].inward_number == entry1.inward_number


@pytest.mark.asyncio
async def test_inward_register_pagination(db_session: AsyncSession) -> None:
    """Verifies server-side pagination, offset calculations, and total page math."""
    session = db_session
    suffix = "page"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    # Provision 5 inward entries
    created_ids = []
    for i in range(5):
        req = InwardEntryCreateRequest(
            customer_id=customer_id,
            delivery_mode="HAND_DELIVERY",
            customer_ref_number=f"PAGE-REF-{i + 1}",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name=f"Specimen Batch {i + 1}",
                    quantity=Decimal("1.000"),
                    samples=[SampleCreate(sample_sub_index=1)],
                )
            ],
        )
        entry = await InwardService.create_inward_entry(session, tenant.id, req, user.id)
        created_ids.append(entry.id)

    # Page 1 with page_size=2
    p1 = await InwardService.get_inward_register(session, tenant.id, page=1, page_size=2)
    assert p1.total == 5
    assert len(p1.items) == 2
    assert p1.page == 1
    assert p1.total_pages == 3

    # Page 3 with page_size=2
    p3 = await InwardService.get_inward_register(session, tenant.id, page=3, page_size=2)
    assert p3.total == 5
    assert len(p3.items) == 1
    assert p3.page == 3


@pytest.mark.asyncio
async def test_inward_register_csv_export_and_formula_injection_defense(
    db_session: AsyncSession,
) -> None:
    """Verifies CSV register export with formula injection defense and UTF-8 BOM."""
    session = db_session
    suffix = "csv_sec"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    # Create inward with potential formula injection in reference and material names
    req = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="=SUM(A1:A10)",  # Formula injection payload
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="@DDE('calc','a')",  # Formula injection payload
                quantity=Decimal("5.000"),
                samples=[SampleCreate(sample_sub_index=1)],
            )
        ],
    )
    await InwardService.create_inward_entry(session, tenant.id, req, user.id)

    csv_bytes, media_type, filename = await InwardService.export_inward_register(
        session, tenant.id, export_format="csv"
    )

    assert media_type.startswith("text/csv")
    assert filename.startswith("inward_register_")
    assert filename.endswith(".csv")

    # Verify UTF-8 BOM is present
    assert csv_bytes.startswith(b"\xef\xbb\xbf")

    csv_text = csv_bytes.decode("utf-8")
    lines = csv_text.strip().split("\r\n")
    if len(lines) == 1:
        lines = csv_text.strip().split("\n")

    # Header check
    assert "Inward Number" in lines[0]
    assert "Customer Name" in lines[0]
    assert "Materials Summary" in lines[0]

    # Verify formula sanitization: leading = and @ must be escaped with single quote '
    data_content = "\n".join(lines[1:])
    assert "'=SUM(A1:A10)" in data_content
    assert "'@DDE('calc','a')" in data_content


@pytest.mark.asyncio
async def test_inward_search_autocomplete_and_blind_index(db_session: AsyncSession) -> None:
    """Verifies rapid universal search across inward numbers, tracking numbers, and blind-indexed mobile/GSTIN."""
    session = db_session
    suffix = "srch"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    # Customer has mobile: +919876543210 and GSTIN: 27AAPCU9999F1Z5
    req = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="COURIER",
        courier_name="DHL Express",
        tracking_number="DHL-987654321",
        customer_ref_number="PO-GLOBAL-2026",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Structural Steel Reinforcement Bars",
                quantity=Decimal("10.000"),
                samples=[SampleCreate(sample_sub_index=1)],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant.id, req, user.id)

    # 1. Search by tracking number
    res_track = await InwardService.search_inward(session, tenant.id, "DHL-987")
    assert len(res_track) >= 1
    assert res_track[0].inward_id == entry.id
    assert res_track[0].matched_field == "COURIER_TRACKING"

    # 2. Search by customer ref number
    res_ref = await InwardService.search_inward(session, tenant.id, "PO-GLOBAL")
    assert len(res_ref) >= 1
    assert res_ref[0].inward_id == entry.id
    assert res_ref[0].matched_field == "CUSTOMER_REF"

    # 3. Search by inward number prefix
    res_inw = await InwardService.search_inward(session, tenant.id, entry.inward_number[:8])
    assert len(res_inw) >= 1
    assert res_inw[0].inward_id == entry.id
    assert res_inw[0].matched_field == "INWARD_NUMBER"

    # 4. Search by customer 10-digit mobile number via HMAC Blind Index!
    res_mobile = await InwardService.search_inward(session, tenant.id, "9876543210")
    assert len(res_mobile) >= 1
    assert res_mobile[0].inward_id == entry.id
    assert res_mobile[0].matched_field == "CUSTOMER_MOBILE"

    # 5. Search by customer GSTIN via HMAC Blind Index!
    res_gstin = await InwardService.search_inward(session, tenant.id, "27AAPCU9999F1Z5")
    assert len(res_gstin) >= 1
    assert res_gstin[0].inward_id == entry.id
    assert res_gstin[0].matched_field == "CUSTOMER_GSTIN"


@pytest.mark.asyncio
async def test_sample_search_by_barcode_and_test_name(db_session: AsyncSession) -> None:
    """Verifies specimen search by physical barcode, specimen name, and requested test catalogue name."""
    session = db_session
    suffix = "smp_srch"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    req = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-SPECIMEN-01",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Cured Fly Ash Brick Specimen",
                grade_or_specification="Grade A (IS 12894)",
                batch_number="BATCH-FAB-2026-X",
                quantity=Decimal("3.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant.id, req, user.id)
    sample_item = entry.items[0].samples[0]
    barcode = sample_item.sample_number

    # 1. Search by exact sample barcode
    res_barcode = await InwardService.search_samples(session, tenant.id, barcode)
    assert len(res_barcode) == 1
    assert res_barcode[0].sample_id == sample_item.id
    assert res_barcode[0].sample_number == barcode
    assert res_barcode[0].sample_name == "Cured Fly Ash Brick Specimen"

    # 2. Search by batch number
    res_batch = await InwardService.search_samples(session, tenant.id, "FAB-2026-X")
    assert len(res_batch) == 1
    assert res_batch[0].sample_id == sample_item.id

    # 3. Search by requested test name keyword (e.g. "Compressive")
    res_test = await InwardService.search_samples(session, tenant.id, "Compressive")
    assert len(res_test) >= 1
    assert any(s.sample_id == sample_item.id for s in res_test)
    matching_item = next(s for s in res_test if s.sample_id == sample_item.id)
    assert any("Compressive" in t for t in matching_item.requested_tests)

    # 4. Filter by operational status
    res_status = await InwardService.search_samples(
        session, tenant.id, barcode, operational_status="AVAILABLE_FOR_TESTING"
    )
    assert len(res_status) == 1
    res_none = await InwardService.search_samples(
        session, tenant.id, barcode, operational_status="CONSUMED_DISPOSED"
    )
    assert len(res_none) == 0


@pytest.mark.asyncio
async def test_comprehensive_inward_detail_10_dimensions(db_session: AsyncSession) -> None:
    """Verifies all 10 dimensions aggregated in InwardDetailResponse per PDF Section 10."""
    session = db_session
    suffix = "detail"
    _, tenant, user, customer_id, enabled_test_id = await setup_register_fixture(session, suffix)
    await set_tenant_context(session, tenant.id)

    # 1. Create Inward
    req = InwardEntryCreateRequest(
        customer_id=customer_id,
        delivery_mode="COURIER",
        courier_name="TrackOn Logistics",
        tracking_number="TRK-881920",
        customer_ref_number="GATEPASS-441",
        sample_condition_on_receipt="Intact, ambient temperature",
        temperature_celsius=Decimal("24.50"),
        seal_intact=True,
        special_instructions="Store away from direct moisture",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="River Sand Specimen",
                grade_or_specification="Zone II (IS 383)",
                quantity=Decimal("15.000"),
                samples=[
                    SampleCreate(
                        sample_sub_index=1,
                        requested_tests=[
                            InwardRequestedTestCreate(
                                lab_test_id=enabled_test_id,
                                priority="REGULAR",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    entry = await InwardService.create_inward_entry(session, tenant.id, req, user.id)
    sample_id = entry.items[0].samples[0].id

    # 2. Record formal acceptance decision
    acc_req = InwardAcceptanceDecisionRequest(
        decision="ACCEPTED",
        remarks="All specimens verified in sound condition with seal intact.",
    )
    await InwardService.record_acceptance_decision(session, tenant.id, entry.id, acc_req, user.id)

    # 3. Upload photo attachment (mocking storage service)
    fake_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    mock_meta = AsyncMock()
    mock_meta.object_key = f"tenants/{tenant.id}/inward/test.png"
    mock_meta.size_bytes = len(fake_png)
    mock_meta.content_type = "image/png"
    mock_meta.sha256 = "mocksha256hash"
    mock_meta.original_filename = "sample_condition.png"

    with patch("app.modules.inward.service.get_storage_service") as mock_get_storage:
        mock_storage = AsyncMock()
        mock_storage.upload_file.return_value = mock_meta
        mock_get_storage.return_value = mock_storage

        await InwardService.upload_attachment(
            db=session,
            tenant_id=tenant.id,
            inward_id=entry.id,
            file_bytes=fake_png,
            filename="sample_condition.png",
            attachment_category="SAMPLE_PHOTO_RECEIPT",
            sample_id=sample_id,
            actor_id=user.id,
        )

    # 4. Print label
    await InwardService.print_sample_label(
        db=session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        label_format="THERMAL_50X25",
        print_quantity=1,
        actor_id=user.id,
    )

    # 5. Fetch 10-dimension Inward Detail View
    detail = await InwardService.get_inward_detail(session, tenant.id, entry.id)

    # Dimension 1: Customer details with masked sensitive attributes
    assert detail.customer.id == customer_id
    assert "Infrastructure Corp" in detail.customer.name
    assert detail.customer.masked_gstin.startswith("27AAP")  # Masked e.g. 27AAP****1Z5
    assert "****" in detail.customer.masked_gstin
    assert "***" in detail.customer.masked_pan
    assert "***" in detail.customer.masked_mobile
    assert "@" in detail.customer.masked_email
    assert detail.customer.city == "Mumbai"

    # Dimension 2: Receiving information
    assert detail.receiving_info.delivery_mode == "COURIER"
    assert detail.receiving_info.courier_name == "TrackOn Logistics"
    assert detail.receiving_info.tracking_number == "TRK-881920"
    assert detail.receiving_info.customer_ref_number == "GATEPASS-441"
    assert detail.receiving_info.temperature_celsius == Decimal("24.50")
    assert detail.receiving_info.seal_intact is True
    assert "Receiving Clerk" in detail.receiving_info.received_by_name

    # Dimension 3: Material items
    assert len(detail.items) == 1
    assert detail.items[0].sample_name == "River Sand Specimen"
    assert detail.items[0].quantity == Decimal("15.000")

    # Dimension 4: Individual samples & tests
    assert len(detail.items[0].samples) == 1
    sample_res = detail.items[0].samples[0]
    assert sample_res.id == sample_id
    assert sample_res.identifier is not None
    assert sample_res.is_acceptance_approved is True
    assert len(sample_res.requested_tests) == 1

    # Dimension 5: Requested tests
    req_test = sample_res.requested_tests[0]
    assert req_test.lab_test_id == enabled_test_id
    assert "Compressive" in (req_test.test_name or "")

    # Dimension 6: Acceptance history
    assert len(detail.acceptance_records) >= 1
    assert detail.acceptance_records[0].decision == "ACCEPTED"

    # Dimension 7: Attachments
    assert len(detail.attachments) == 1
    assert detail.attachments[0].file_name == "sample_condition.png"
    assert detail.attachments[0].attachment_category == "SAMPLE_PHOTO_RECEIPT"

    # Dimension 8: Printed labels history
    assert len(detail.printed_labels) >= 1
    assert detail.printed_labels[0].sample_id == sample_id
    assert detail.printed_labels[0].label_format == "THERMAL_50X25"

    # Dimension 9: Employee status transition history
    assert len(detail.status_history) >= 2  # DRAFT/RECEIVED -> ACCEPTED

    # Dimension 10: Downstream lock
    assert detail.is_downstream_locked is False


@pytest.mark.asyncio
async def test_cross_tenant_isolation_on_register_and_search(db_session: AsyncSession) -> None:
    """Verifies Tenant A cannot view or search Tenant B's inward entries, samples, or export data."""
    session = db_session
    # Setup Tenant A
    _, tenant_a, user_a, cust_a, test_a = await setup_register_fixture(session, "t_a")
    # Setup Tenant B
    _, tenant_b, user_b, cust_b, test_b = await setup_register_fixture(session, "t_b")

    # Create inward in Tenant A
    await set_tenant_context(session, tenant_a.id)
    req_a = InwardEntryCreateRequest(
        customer_id=cust_a,
        delivery_mode="HAND_DELIVERY",
        customer_ref_number="REF-TENANT-A-SECRET",
        items=[
            InwardItemCreate(
                item_index=1,
                sample_name="Tenant A Secret Sample",
                quantity=Decimal("1.000"),
                samples=[SampleCreate(sample_sub_index=1)],
            )
        ],
    )
    entry_a = await InwardService.create_inward_entry(session, tenant_a.id, req_a, user_a.id)

    # In Tenant B session:
    await set_tenant_context(session, tenant_b.id)

    # 1. Register search in Tenant B must not return Tenant A's entry
    reg_b = await InwardService.get_inward_register(session, tenant_b.id)
    assert not any(item.inward_id == entry_a.id for item in reg_b.items)

    # 2. Universal search in Tenant B must not match Tenant A's reference
    srch_b = await InwardService.search_inward(session, tenant_b.id, "SECRET")
    assert len(srch_b) == 0

    # 3. Sample search in Tenant B must not match Tenant A's sample
    smp_b = await InwardService.search_samples(session, tenant_b.id, "Tenant A Secret")
    assert len(smp_b) == 0

    # 4. Direct detail lookup of Tenant A's inward in Tenant B must fail with ValueError
    with pytest.raises(ValueError):
        await InwardService.get_inward_detail(session, tenant_b.id, entry_a.id)
