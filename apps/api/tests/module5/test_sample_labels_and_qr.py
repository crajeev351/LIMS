"""Part 5.7 Barcode & Label Generation, Opaque QR Token Resolution & Audit Tests.

Verifies:
1. Dynamic label format metadata retrieval from database master (Rule 2).
2. Opaque QR token resolution and zero sensitive data leakage in QR payload.
3. Strict cross-tenant isolation on QR token scanning.
4. Single sample label generation with print-ready SVG barcode and QR HTML layout.
5. Controlled reprint workflow with mandatory audit reason logging.
6. Batch consignment label generation for counter operations.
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
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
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


async def setup_labels_fixture(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, uuid.UUID, uuid.UUID]:
    """Provisions lab, tenant, user, customer, and enabled test catalogue entries."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_LBL_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Labels {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Label Facility {s}",
        legal_name=f"Label Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lbl_lab_{s}@limstest.local",
        address_line1="789 Print Tech Park",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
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

    email_val = f"tech_{s}@limstest.local"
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
            code=f"MT-LBL-{s[:6].upper()}",
            name="Tensile Strength of Reinforcement Steel",
            turnaround_time_days=5,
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
        standard_price=Decimal("1200.00"),
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.commit()
    await set_tenant_context(session, tenant.id)

    cust_resp = await CustomerService.create_customer(
        db=session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name=f"Shapoorji Pallonji & Co {s}",
            customer_type="COMPANY",
            category="TIER_1_CORPORATE",
            city="Bengaluru",
            mobile="+919845011223",
        ),
        actor_id=user.id,
    )

    return lab, tenant, user, cust_resp.id, enabled_test.id


# =========================================================================
# 1. Label Format Metadata Lookup
# =========================================================================
@pytest.mark.asyncio
async def test_label_formats_metadata(db_session: AsyncSession) -> None:
    """Verifies retrieval of dynamic label formats from database master."""
    _, tenant, _, _, _ = await setup_labels_fixture(db_session, "FMT_META")

    formats = await InwardService.list_label_formats(db_session, tenant.id)
    assert len(formats) >= 3

    format_codes = [f.code for f in formats]
    assert "THERMAL_50X25" in format_codes
    assert "THERMAL_100X50" in format_codes
    assert "A4_SHEET_GRID_24" in format_codes

    th50 = next(f for f in formats if f.code == "THERMAL_50X25")
    assert th50.width_mm == Decimal("50.00")
    assert th50.height_mm == Decimal("25.00")
    assert th50.unit == "mm"
    assert th50.is_active is True


# =========================================================================
# 2. Opaque QR Token Resolution & Security
# =========================================================================
@pytest.mark.asyncio
async def test_sample_opaque_qr_resolution(db_session: AsyncSession) -> None:
    """Verifies server-side resolution of high-entropy opaque QR token."""
    _, tenant, user, cust_id, enabled_test_id = await setup_labels_fixture(db_session, "QR_RESOLV")

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Reinforcement Steel TMT Fe 550D",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )

    sample = created.items[0].samples[0]
    token = sample.identifier.qr_token
    assert token.startswith("SMP-TOKEN:")

    # Verify zero sensitive info in the QR string itself
    assert "PAN" not in token
    assert "GSTIN" not in token
    assert "@" not in token
    assert "Shapoorji" not in token

    # Resolve token server-side
    resolved = await InwardService.resolve_sample_by_token(db_session, tenant.id, token)
    assert resolved.sample_id == sample.id
    assert resolved.sample_number == sample.identifier.barcode_value
    assert resolved.sample_name == "Reinforcement Steel TMT Fe 550D"
    assert resolved.inward_number == created.inward_number
    assert "Shapoorji" in resolved.customer_name
    assert len(resolved.requested_tests) == 1


# =========================================================================
# 3. Cross-Tenant Token Resolution Guard
# =========================================================================
@pytest.mark.asyncio
async def test_cross_tenant_token_resolution_blocked(db_session: AsyncSession) -> None:
    """Verifies that Tenant B cannot scan or resolve Tenant A's specimen QR token."""
    _, tenant_a, user_a, cust_a, test_a = await setup_labels_fixture(db_session, "T_A")
    _, tenant_b, user_b, _, _ = await setup_labels_fixture(db_session, "T_B")

    # Tenant A creates inward consignment
    created_a = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant_a.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_a,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Specimen A",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[InwardRequestedTestCreate(lab_test_id=test_a)],
                        )
                    ],
                )
            ],
        ),
        actor_id=user_a.id,
    )
    token_a = created_a.items[0].samples[0].identifier.qr_token

    # Tenant B attempts to resolve Tenant A's token
    with pytest.raises(ValueError, match="not found or access is unauthorized"):
        await InwardService.resolve_sample_by_token(db_session, tenant_b.id, token_a)


# =========================================================================
# 4. Single Specimen Label Generation & Audit
# =========================================================================
@pytest.mark.asyncio
async def test_single_sample_label_generation(db_session: AsyncSession) -> None:
    """Verifies generation of printable label with SVG barcode/QR and audit entry."""
    _, tenant, user, cust_id, enabled_test_id = await setup_labels_fixture(db_session, "SGL_LBL")

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Fly Ash Cement Specimen",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )
    sample_id = created.items[0].samples[0].id

    # Print label in THERMAL_50X25 format
    label_resp = await InwardService.print_sample_label(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        label_format="THERMAL_50X25",
        print_quantity=1,
        actor_id=user.id,
    )

    assert label_resp.sample_id == sample_id
    assert label_resp.label_format == "THERMAL_50X25"
    assert label_resp.print_count == 1
    assert label_resp.is_reprint is False
    assert label_resp.reprint_reason is None
    assert "<svg" in label_resp.printable_content_html
    assert "Fly Ash Cement" in label_resp.printable_content_html
    assert created.inward_number in label_resp.printable_content_html

    # Check history
    history = await InwardService.list_sample_labels_history(db_session, tenant.id, sample_id)
    assert len(history) == 1
    assert history[0].id == label_resp.id


# =========================================================================
# 5. Controlled Label Reprint Workflow
# =========================================================================
@pytest.mark.asyncio
async def test_sample_label_reprint_workflow(db_session: AsyncSession) -> None:
    """Verifies that label reprint requires mandatory justification and increments counter."""
    _, tenant, user, cust_id, enabled_test_id = await setup_labels_fixture(db_session, "REPRINT_WF")

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Cube Specimen 150mm",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )
    sample_id = created.items[0].samples[0].id

    # 1. Initial Print
    lbl1 = await InwardService.print_sample_label(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        label_format="THERMAL_50X25",
        actor_id=user.id,
    )
    assert lbl1.print_count == 1
    assert lbl1.is_reprint is False

    # 2. Reprint without reason must fail
    with pytest.raises(ValueError, match="reprint justification"):
        await InwardService.reprint_sample_label(
            db=db_session,
            tenant_id=tenant.id,
            sample_id=sample_id,
            label_format="THERMAL_50X25",
            reprint_reason="",
            actor_id=user.id,
        )

    # 3. Controlled Reprint with valid reason
    lbl2 = await InwardService.reprint_sample_label(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        label_format="THERMAL_50X25",
        reprint_reason="Label damaged by moisture during water-bath curing",
        actor_id=user.id,
    )
    assert lbl2.print_count == 2
    assert lbl2.is_reprint is True
    assert lbl2.reprint_reason == "Label damaged by moisture during water-bath curing"
    assert "REPRINT #2" in lbl2.printable_content_html

    # 4. Verify history audit trail contains both records
    history = await InwardService.list_sample_labels_history(db_session, tenant.id, sample_id)
    assert len(history) == 2
    assert history[0].is_reprint is True
    assert history[1].is_reprint is False


# =========================================================================
# 6. Batch Consignment Label Generation
# =========================================================================
@pytest.mark.asyncio
async def test_batch_label_generation(db_session: AsyncSession) -> None:
    """Verifies batch label printing for all samples across an inward consignment."""
    _, tenant, user, cust_id, enabled_test_id = await setup_labels_fixture(db_session, "BATCH_LBL")

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Batch Sample A",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        ),
                        SampleCreate(
                            sample_sub_index=2,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        ),
                    ],
                ),
                InwardItemCreate(
                    item_index=2,
                    sample_name="Batch Sample B",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        ),
                    ],
                ),
            ],
        ),
        actor_id=user.id,
    )

    # Batch print all labels
    batch_resp = await InwardService.batch_print_inward_labels(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        label_format="THERMAL_100X50",
        actor_id=user.id,
    )

    assert batch_resp.inward_id == created.id
    assert batch_resp.total_labels == 3
    assert len(batch_resp.labels) == 3
    for lbl in batch_resp.labels:
        assert lbl.label_format == "THERMAL_100X50"
        assert lbl.print_count == 1
        assert "<svg" in lbl.printable_content_html
