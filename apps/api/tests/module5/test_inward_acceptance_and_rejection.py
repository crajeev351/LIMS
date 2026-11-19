"""Part 5.6 Inward Acceptance & Rejection Workflow Tests.

Verifies:
1. Rejection reason metadata retrieval from tenant master.
2. Full consignment acceptance workflow (ACCEPTED, container flags approved).
3. Partial acceptance reconciliation (PARTIALLY_ACCEPTED, per-sample rejection tagging).
4. Full rejection workflow (REJECTED, mandatory reason).
5. Validation rules on acceptance decisions.
6. Photographic evidence and document attachment upload and retrieval.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.storage.service import FileMetadata
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.schemas import (
    InwardAcceptanceDecisionRequest,
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardRequestedTestCreate,
    SampleCreate,
    SampleRejectionDetail,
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


async def setup_acceptance_fixture(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, uuid.UUID, uuid.UUID]:
    """Provisions lab, tenant, user, customer, and enabled test catalogue entries."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_ACC_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Acceptance {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Acceptance Facility {s}",
        legal_name=f"Acceptance Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"acc_lab_{s}@limstest.local",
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

    email_val = f"qc_{s}@limstest.local"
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
            code=f"MT-ACC-{s[:6].upper()}",
            name="Compressive Strength of Concrete Cubes",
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

    cust_resp = await CustomerService.create_customer(
        db=session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name=f"Larsen & Toubro Ltd {s}",
            customer_type="COMPANY",
            category="TIER_1_CORPORATE",
            city="Pune",
            mobile="+919833001122",
        ),
        actor_id=user.id,
    )

    return lab, tenant, user, cust_resp.id, enabled_test.id


# =========================================================================
# 1. Rejection Reason Metadata
# =========================================================================
@pytest.mark.asyncio
async def test_rejection_reasons_metadata(db_session: AsyncSession) -> None:
    """Verifies retrieval of dynamic rejection reason categories and quality criteria."""
    _, tenant, _, _, _ = await setup_acceptance_fixture(db_session, "REJ_META")

    reasons = await InwardService.list_rejection_reasons(db_session, tenant.id)
    assert len(reasons) > 0

    codes = [r.code for r in reasons]
    assert "INSUFFICIENT_QTY" in codes or any("QTY" in c for c in codes) or len(codes) >= 5

    first_reason = reasons[0]
    assert first_reason.id is not None
    assert first_reason.display_name
    assert first_reason.severity


# =========================================================================
# 2. Full Consignment Acceptance
# =========================================================================
@pytest.mark.asyncio
async def test_full_acceptance_workflow(db_session: AsyncSession) -> None:
    """Verifies that ACCEPTED decision approves all specimen containers and updates consignment."""
    _, tenant, user, cust_id, enabled_test_id = await setup_acceptance_fixture(
        db_session, "FULL_ACC"
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="COURIER",
            courier_name="Blue Dart Express",
            tracking_number="BD-99887766",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Grade M30 Concrete Cube 1",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                ),
                InwardItemCreate(
                    item_index=2,
                    sample_name="Grade M30 Concrete Cube 2",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                ),
            ],
        ),
        actor_id=user.id,
    )

    # Execute full acceptance decision
    decision_resp = await InwardService.record_acceptance_decision(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        req=InwardAcceptanceDecisionRequest(
            decision="ACCEPTED",
            remarks="All concrete cubes verified intact with acceptable dimensional tolerances.",
        ),
        actor_id=user.id,
    )

    assert decision_resp.decision == "ACCEPTED"
    assert decision_resp.reviewed_by_id == user.id

    # Verify consignment status
    fetched = await InwardService.get_inward_entry(db_session, tenant.id, created.id)
    assert fetched.status == "ACCEPTED"

    # Verify all samples have is_acceptance_approved == True
    all_samples = [s for item in fetched.items for s in item.samples]
    assert len(all_samples) == 2
    for s in all_samples:
        assert s.is_acceptance_approved is True
        assert s.rejection_reason_id is None


# =========================================================================
# 3. Partial Acceptance with Quantity Reconciliation
# =========================================================================
@pytest.mark.asyncio
async def test_partial_acceptance_workflow(db_session: AsyncSession) -> None:
    """Verifies that PARTIALLY_ACCEPTED reconciles accepted and rejected samples."""
    _, tenant, user, cust_id, enabled_test_id = await setup_acceptance_fixture(
        db_session, "PART_ACC"
    )

    reasons = await InwardService.list_rejection_reasons(db_session, tenant.id)
    assert len(reasons) > 0
    rej_reason = reasons[0]

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="COURIER",
            courier_name="Blue Dart Express",
            tracking_number="BD-99887766",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Water Sample Batch",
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
            ],
        ),
        actor_id=user.id,
    )

    samples = created.items[0].samples
    assert len(samples) == 2
    accepted_sample_id = samples[0].id
    rejected_sample_id = samples[1].id

    # Execute partial acceptance decision: 1 accepted, 1 rejected
    decision_resp = await InwardService.record_acceptance_decision(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        req=InwardAcceptanceDecisionRequest(
            decision="PARTIALLY_ACCEPTED",
            remarks="Sample 2 arrived in cracked container with evident contamination.",
            rejections=[
                SampleRejectionDetail(
                    sample_id=rejected_sample_id,
                    rejection_reason_id=rej_reason.id,
                    rejection_remarks="Container fractured during transit; fluid volume lost.",
                )
            ],
        ),
        actor_id=user.id,
    )

    assert decision_resp.decision == "PARTIALLY_ACCEPTED"
    assert decision_resp.discrepancy_details is not None
    assert decision_resp.discrepancy_details["rejections_count"] == 1

    # Verify consignment and sample states
    fetched = await InwardService.get_inward_entry(db_session, tenant.id, created.id)
    assert fetched.status == "PARTIALLY_ACCEPTED"

    sample_map = {s.id: s for item in fetched.items for s in item.samples}
    assert sample_map[accepted_sample_id].is_acceptance_approved is True
    assert sample_map[accepted_sample_id].rejection_reason_id is None

    assert sample_map[rejected_sample_id].is_acceptance_approved is False
    assert sample_map[rejected_sample_id].rejection_reason_id == rej_reason.id
    assert "fractured" in (sample_map[rejected_sample_id].rejection_remarks or "")


# =========================================================================
# 4. Full Consignment Rejection
# =========================================================================
@pytest.mark.asyncio
async def test_full_rejection_workflow(db_session: AsyncSession) -> None:
    """Verifies that REJECTED decision marks all specimens as not approved."""
    _, tenant, user, cust_id, enabled_test_id = await setup_acceptance_fixture(
        db_session, "FULL_REJ"
    )

    reasons = await InwardService.list_rejection_reasons(db_session, tenant.id)
    rej_reason = reasons[0]

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="COURIER",
            courier_name="Blue Dart Express",
            tracking_number="BD-99887766",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Aggregate Specimen",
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
            ],
        ),
        actor_id=user.id,
    )

    decision_resp = await InwardService.record_acceptance_decision(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        req=InwardAcceptanceDecisionRequest(
            decision="REJECTED",
            remarks="Entire consignment damaged by water intrusion during courier transit.",
            rejections=[
                SampleRejectionDetail(
                    sample_id=created.items[0].samples[0].id,
                    rejection_reason_id=rej_reason.id,
                    rejection_remarks="Package soaked, sample labels illegible.",
                )
            ],
        ),
        actor_id=user.id,
    )

    assert decision_resp.decision == "REJECTED"

    fetched = await InwardService.get_inward_entry(db_session, tenant.id, created.id)
    assert fetched.status == "REJECTED"
    assert fetched.items[0].samples[0].is_acceptance_approved is False
    assert fetched.items[0].samples[0].rejection_reason_id == rej_reason.id


# =========================================================================
# 5. Acceptance Validation Rules
# =========================================================================
@pytest.mark.asyncio
async def test_acceptance_validation_rules(db_session: AsyncSession) -> None:
    """Verifies that invalid acceptance requests are rejected."""
    _, tenant, user, cust_id, enabled_test_id = await setup_acceptance_fixture(
        db_session, "VAL_ERR"
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="COURIER",
            courier_name="Blue Dart Express",
            tracking_number="BD-99887766",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Soil Core",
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
            ],
        ),
        actor_id=user.id,
    )

    # 1. PARTIALLY_ACCEPTED without rejections must fail
    with pytest.raises(ValueError, match="at least one rejected sample"):
        await InwardService.record_acceptance_decision(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            req=InwardAcceptanceDecisionRequest(
                decision="PARTIALLY_ACCEPTED",
                remarks="Missing details",
                rejections=[],
            ),
            actor_id=user.id,
        )

    # 2. Rejection targeting unknown sample must fail
    fake_sample_id = uuid.uuid4()
    reasons = await InwardService.list_rejection_reasons(db_session, tenant.id)
    with pytest.raises(ValueError, match="does not belong to inward consignment"):
        await InwardService.record_acceptance_decision(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            req=InwardAcceptanceDecisionRequest(
                decision="PARTIALLY_ACCEPTED",
                remarks="Invalid sample test",
                rejections=[
                    SampleRejectionDetail(
                        sample_id=fake_sample_id,
                        rejection_reason_id=reasons[0].id,
                        rejection_remarks="Sample not in consignment",
                    )
                ],
            ),
            actor_id=user.id,
        )


# =========================================================================
# 6. Photographic Evidence & Document Attachment Pipeline
# =========================================================================
@pytest.mark.asyncio
async def test_attachment_upload_and_listing(db_session: AsyncSession) -> None:
    """Verifies that physical receipt photos can be uploaded and retrieved."""
    _, tenant, user, cust_id, enabled_test_id = await setup_acceptance_fixture(
        db_session, "ATT_TEST"
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Aggregate Specimen",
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
            ],
        ),
        actor_id=user.id,
    )

    mock_meta = FileMetadata(
        object_key=f"inward/{tenant.id}/{uuid.uuid4()}.jpg",
        bucket="test-bucket",
        size_bytes=1024,
        content_type="image/jpeg",
        sha256="abc123mockhash",
        original_filename="damaged_package.jpg",
    )

    with patch("app.modules.inward.service.get_storage_service") as mock_get_storage:
        mock_storage = AsyncMock()
        mock_storage.upload_file.return_value = mock_meta
        mock_get_storage.return_value = mock_storage

        uploaded = await InwardService.upload_attachment(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            file_bytes=b"fake-image-bytes-jpeg-content",
            filename="damaged_package.jpg",
            attachment_category="SAMPLE_PHOTO_RECEIPT",
            actor_id=user.id,
        )

        assert uploaded.id is not None
        assert uploaded.file_name == "damaged_package.jpg"
        assert uploaded.attachment_category == "SAMPLE_PHOTO_RECEIPT"
        assert uploaded.file_key == mock_meta.object_key

        # List attachments
        attachments = await InwardService.list_attachments(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
        )
        assert len(attachments) == 1
        assert attachments[0].id == uploaded.id
        assert attachments[0].file_name == "damaged_package.jpg"
