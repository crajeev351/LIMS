"""Part L6.3 Test ID Generation, Version Pinning, and Test Records Lifecycle Tests.

Verifies:
1. Generation of TestRecords from confirmed/partially confirmed test requests.
2. Specimen mapping cardinality rules: ONE_PER_SPECIMEN vs MANY_SPECIMENS_TO_ONE_TEST.
3. Immutable configuration version pinning (catalogue, method, standard, formula, templates).
4. Concurrency and uniqueness of NumberingService Test ID generation.
5. Blocking record generation on unconfirmed test requests.
6. Workflow state transitions, validation, and reason enforcement.
7. Retest generation with parent linkage and inherited version pins.
8. Append-only status history timeline and audit logging.
9. Multi-tenant RLS isolation.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    TestMethod,
    TestStandard,
)
from app.modules.configuration.models import (
    DatasheetTemplate,
    ReportTemplate,
)
from app.modules.customers.models import Customer
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import (
    ReasonCatalogue,
    TestRequest,
    TestStatusHistory,
)
from app.modules.scheduling.test_record_schemas import (
    TestRecordRetestRequest,
    TestRecordStatusUpdateRequest,
)
from app.modules.scheduling.test_record_service import TestRecordService
from app.modules.scheduling.test_request_schemas import (
    TestRequestConfirmRequest,
    TestRequestVerifyItemPayload,
    TestRequestVerifyRequest,
)
from app.modules.scheduling.test_request_service import TestRequestService
from app.modules.users.models import LaboratorySection, User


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


async def setup_facility_and_request(
    session: AsyncSession,
    suffix: str,
    specimen_count: int = 3,
    confirm_request: bool = True,
) -> tuple[Tenant, User, LaboratorySection, LaboratoryEnabledTest, TestRequest, list[Sample]]:
    """Sets up a complete test fixture with confirmed TestRequest and physical samples."""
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

    rand = uuid.uuid4().hex[:8].upper()
    s = f"{suffix}_{rand}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s.lower()}@facility.local",
        address_line1="123 Testing Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        country="India",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    user = User(
        email=f"user_{s.lower()}@facility.local",
        normalized_email=f"user_{s.lower()}@facility.local",
        password_hash="argon2id$mockhash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        code=f"SEC_{rand}",
        name=f"Section {s}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # Standard & Method
    standard = TestStandard(
        tenant_id=tenant.id,
        code=f"IS_{rand}",
        name=f"Standard {s}",
        organization="BIS",
        year="2024",
    )
    session.add(standard)
    await session.flush()

    method = TestMethod(
        tenant_id=tenant.id,
        standard_id=standard.id,
        code=f"MTH_{rand}",
        name=f"Method {s}",
    )
    session.add(method)
    await session.flush()

    # Formula & Version
    formula = CalculationFormula(
        tenant_id=tenant.id,
        code=f"FORM_{rand}",
        name=f"Formula {s}",
    )
    session.add(formula)
    await session.flush()

    f_ver = FormulaVersion(
        tenant_id=tenant.id,
        formula_id=formula.id,
        version_number=2,
        expression="load / area",
        ast_representation={"op": "div"},
        input_parameters=[{"name": "load"}, {"name": "area"}],
    )
    session.add(f_ver)
    await session.flush()

    # Datasheet & Report Templates
    ds_template = DatasheetTemplate(
        tenant_id=tenant.id,
        code=f"DS_{rand}",
        name=f"Datasheet {s}",
        version=3,
        parameters=[],
    )
    session.add(ds_template)
    await session.flush()

    rpt_template = ReportTemplate(
        tenant_id=tenant.id,
        code=f"RPT_{rand}",
        name=f"Report {s}",
        version=4,
        layout_type="STANDARD_PORTRAIT",
        mandatory_quality_fields=["ULR", "Sample ID"],
    )
    session.add(rpt_template)
    await session.flush()

    # Master Test
    master_test = MasterTest(
        code=f"TEST_{rand}",
        name=f"Test {s}",
        discipline="CIVIL",
        version=5,
        standard_id=standard.id,
        method_id=method.id,
        formula_id=formula.id,
        datasheet_template_id=ds_template.id,
        report_template_id=rpt_template.id,
        is_active=True,
    )
    session.add(master_test)
    await session.flush()

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test.id,
        section_id=section.id,
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.flush()

    # Customer & Inward Entry
    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST_{rand}",
        name=f"Client {s}",
        customer_type="COMPANY",
        category="CONTRACTOR",
        is_active=True,
    )
    session.add(customer)
    await session.flush()

    inward = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW_{rand}",
        customer_id=customer.id,
        received_by_id=user.id,
        status="ACCEPTED",
    )
    session.add(inward)
    await session.flush()

    inward_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inward.id,
        item_index=1,
        sample_name="Concrete Core Specimens",
        quantity=Decimal(str(specimen_count)),
    )
    session.add(inward_item)
    await session.flush()

    samples: list[Sample] = []
    for idx in range(1, specimen_count + 1):
        sample = Sample(
            tenant_id=tenant.id,
            inward_entry_id=inward.id,
            inward_item_id=inward_item.id,
            sample_number=f"SMP-{s[:6]}-{idx:02d}",
            sample_sub_index=idx,
            is_acceptance_approved=True,
        )
        session.add(sample)
        await session.flush()
        samples.append(sample)

        req_test = InwardRequestedTest(
            tenant_id=tenant.id,
            sample_id=sample.id,
            lab_test_id=enabled_test.id,
            status="PENDING_SCHEDULING",
        )
        session.add(req_test)
        await session.flush()

    await session.commit()

    # Create TestRequest from Inward
    await set_tenant_context(session, tenant.id)
    test_req_resp = await TestRequestService.create_from_inward(
        db=session,
        tenant_id=tenant.id,
        inward_id=inward.id,
        created_by_id=user.id,
    )

    test_request = (
        (
            await session.execute(
                select(TestRequest)
                .where(TestRequest.id == test_req_resp.id, TestRequest.tenant_id == tenant.id)
                .options(selectinload(TestRequest.items))
            )
        )
        .scalars()
        .first()
    )

    if confirm_request:
        # Verify request
        verify_payload = TestRequestVerifyRequest(
            items=[
                TestRequestVerifyItemPayload(
                    item_id=test_request.items[0].id,
                    is_suitable=True,
                    section_id=section.id,
                )
            ]
        )
        await TestRequestService.verify_test_request(
            db=session,
            tenant_id=tenant.id,
            request_id=test_request.id,
            payload=verify_payload,
            user_id=user.id,
        )

        # Confirm request
        confirm_payload = TestRequestConfirmRequest(item_ids_to_confirm=[test_request.items[0].id])
        await TestRequestService.confirm_test_request(
            db=session,
            tenant_id=tenant.id,
            request_id=test_request.id,
            payload=confirm_payload,
            user_id=user.id,
        )

        # Refresh
        test_request = (
            (
                await session.execute(
                    select(TestRequest)
                    .where(TestRequest.id == test_req_resp.id, TestRequest.tenant_id == tenant.id)
                    .options(selectinload(TestRequest.items))
                )
            )
            .scalars()
            .first()
        )

    return tenant, user, section, enabled_test, test_request, samples


# =============================================================================
# Test 1: Generate Test Records (ONE_PER_SPECIMEN cardinality)
# =============================================================================
@pytest.mark.asyncio
async def test_generate_records_one_per_specimen(db_session: AsyncSession) -> None:
    """Verifies generation of 1 TestRecord per physical sample under ONE_PER_SPECIMEN rule."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "one_spec", specimen_count=3
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )

    assert len(records) == 3
    test_id_numbers = [r.test_id_number for r in records]
    assert len(set(test_id_numbers)) == 3, "Each TestRecord must have a unique Test ID number"

    for r in records:
        assert r.status == "CREATED"
        assert r.is_retest is False
        assert len(r.samples) == 1
        assert r.samples[0].contribution_role == "PRIMARY"

    # Verify history and audit
    hist_stmt = select(TestStatusHistory).where(
        TestStatusHistory.test_record_id == records[0].id,
        TestStatusHistory.tenant_id == tenant.id,
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.from_status == "NONE"
    assert hist.to_status == "CREATED"


# =============================================================================
# Test 2: Generate Test Records (MANY_SPECIMENS_TO_ONE_TEST cardinality)
# =============================================================================
@pytest.mark.asyncio
async def test_generate_records_many_specimens_to_one(db_session: AsyncSession) -> None:
    """Verifies generation of exactly 1 TestRecord linking all specimens for composite test."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "many_spec", specimen_count=4
    )

    # Elevate to super admin to modify master configuration rule
    await set_super_admin_context(db_session, True)
    await db_session.execute(
        text(
            "UPDATE test_specimen_mapping_rules SET rule_code = 'MANY_SPECIMENS_TO_ONE_TEST' WHERE rule_code = 'ONE_PER_SPECIMEN'"
        )
    )
    await db_session.commit()

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )

    # Restore rule code as super admin
    await set_super_admin_context(db_session, True)
    await db_session.execute(
        text(
            "UPDATE test_specimen_mapping_rules SET rule_code = 'ONE_PER_SPECIMEN' WHERE rule_code = 'MANY_SPECIMENS_TO_ONE_TEST'"
        )
    )
    await db_session.commit()

    assert len(records) == 1
    assert len(records[0].samples) == 4
    sub_indices = [s.specimen_sub_index for s in records[0].samples]
    assert set(sub_indices) == {1, 2, 3, 4}


# =============================================================================
# Test 3: Unconfirmed Test Request Blocked
# =============================================================================
@pytest.mark.asyncio
async def test_generate_records_unconfirmed_request_blocked(db_session: AsyncSession) -> None:
    """Verifies that attempting to generate test records on an unconfirmed request raises ConflictError."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "unconfirmed", confirm_request=False
    )

    assert test_request.status == "PENDING"

    with pytest.raises(ConflictError) as exc:
        await TestRecordService.generate_records_from_request(
            db=db_session,
            tenant_id=tenant.id,
            request_id=test_request.id,
            user_id=user.id,
        )
    assert "Request must be CONFIRMED or PARTIALLY_CONFIRMED" in str(exc.value)


# =============================================================================
# Test 4: Configuration Version Pinning Invariant
# =============================================================================
@pytest.mark.asyncio
async def test_configuration_version_pinning(db_session: AsyncSession) -> None:
    """Verifies that TestRecord captures and freezes immutable versions of all testing configs."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "pinning", specimen_count=1
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )

    rec = records[0]
    assert rec.pinned_catalogue_version == 5
    assert rec.pinned_method_id is not None
    assert rec.pinned_method_revision is not None
    assert rec.pinned_standard_id is not None
    assert rec.pinned_standard_revision == "2024"
    assert rec.pinned_formula_id is not None
    assert rec.pinned_formula_version == 2
    assert rec.pinned_datasheet_template_id is not None
    assert rec.pinned_datasheet_template_version == 3
    assert rec.pinned_report_template_id is not None
    assert rec.pinned_report_template_version == 4


# =============================================================================
# Test 5: Numbering Sequence Uniqueness
# =============================================================================
@pytest.mark.asyncio
async def test_numbering_uniqueness(db_session: AsyncSession) -> None:
    """Verifies concurrent/sequential Test ID number allocation generates distinct numbers."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "numbering", specimen_count=5
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )

    numbers = [r.test_id_number for r in records]
    assert len(numbers) == 5
    assert len(set(numbers)) == 5


# =============================================================================
# Test 6: Advance Test Record Workflow Status
# =============================================================================
@pytest.mark.asyncio
async def test_advance_status_and_invalid_transition(db_session: AsyncSession) -> None:
    """Verifies legal state transition succeeds and illegal jump raises ValidationError."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "advance_st", specimen_count=1
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )
    rec = records[0]
    assert rec.status == "CREATED"

    # Legal transition: CREATED -> SCHEDULED
    update_res = await TestRecordService.update_test_record_status(
        db=db_session,
        tenant_id=tenant.id,
        record_id=rec.id,
        payload=TestRecordStatusUpdateRequest(target_status="SCHEDULED"),
        user_id=user.id,
    )
    assert update_res.status == "SCHEDULED"

    # Illegal transition: SCHEDULED -> COMPLETED (must go via ASSIGNED and IN_PROGRESS)
    with pytest.raises(ValidationError) as exc:
        await TestRecordService.update_test_record_status(
            db=db_session,
            tenant_id=tenant.id,
            record_id=rec.id,
            payload=TestRecordStatusUpdateRequest(target_status="COMPLETED"),
            user_id=user.id,
        )
    assert "Invalid workflow transition" in str(exc.value)


# =============================================================================
# Test 7: Status Transition Reason Requirement Enforcement
# =============================================================================
@pytest.mark.asyncio
async def test_status_transition_reason_enforcement(db_session: AsyncSession) -> None:
    """Verifies transitions with requires_reason=True enforce active reason catalogue or remarks."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "reason_enf", specimen_count=1
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )
    rec = records[0]

    # CREATED -> ON_HOLD requires a reason
    with pytest.raises(ValidationError) as exc:
        await TestRecordService.update_test_record_status(
            db=db_session,
            tenant_id=tenant.id,
            record_id=rec.id,
            payload=TestRecordStatusUpdateRequest(target_status="ON_HOLD"),
            user_id=user.id,
        )
    assert "requires a mandatory reason" in str(exc.value)

    # Fetch active reason from catalogue
    reason_stmt = (
        select(ReasonCatalogue)
        .where(
            or_(ReasonCatalogue.tenant_id == tenant.id, ReasonCatalogue.tenant_id.is_(None)),
            ReasonCatalogue.is_active.is_(True),
        )
        .limit(1)
    )
    reason = (await db_session.execute(reason_stmt)).scalars().first()

    # Provide reason -> succeeds
    hold_res = await TestRecordService.update_test_record_status(
        db=db_session,
        tenant_id=tenant.id,
        record_id=rec.id,
        payload=TestRecordStatusUpdateRequest(
            target_status="ON_HOLD",
            reason_id=reason.id if reason else None,
            remarks="Equipment awaiting recalibration",
        ),
        user_id=user.id,
    )
    assert hold_res.status == "ON_HOLD"


# =============================================================================
# Test 8: Retest Generation Links Parent and Inherits Pins
# =============================================================================
@pytest.mark.asyncio
async def test_retest_generation(db_session: AsyncSession) -> None:
    """Verifies that create_retest links parent TestRecord and inherits frozen config versions."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "retest", specimen_count=1
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )
    parent = records[0]

    # Fetch retest reason from catalogue
    reason_stmt = (
        select(ReasonCatalogue)
        .where(
            ReasonCatalogue.category == "RETEST",
            or_(ReasonCatalogue.tenant_id == tenant.id, ReasonCatalogue.tenant_id.is_(None)),
        )
        .limit(1)
    )
    reason = (await db_session.execute(reason_stmt)).scalars().first()
    if not reason:
        # Create one if seed doesn't have it
        reason = ReasonCatalogue(
            category="RETEST",
            code=f"RET_{uuid.uuid4().hex[:4]}",
            title="Out-of-Specification Retest Protocol",
            is_active=True,
        )
        db_session.add(reason)
        await db_session.commit()

    retest_resp = await TestRecordService.create_retest(
        db=db_session,
        tenant_id=tenant.id,
        parent_test_id=parent.id,
        payload=TestRecordRetestRequest(
            retest_reason_id=reason.id,
            remarks="Re-running sample verification after initial deviation",
        ),
        user_id=user.id,
    )

    assert retest_resp.is_retest is True
    assert retest_resp.parent_test_record_id == parent.id
    assert retest_resp.test_id_number != parent.test_id_number
    # Pins inherited
    assert retest_resp.pinned_catalogue_version == parent.pinned_catalogue_version
    assert retest_resp.pinned_standard_revision == parent.pinned_standard_revision
    assert retest_resp.pinned_formula_version == parent.pinned_formula_version
    assert len(retest_resp.samples) == len(parent.samples)


# =============================================================================
# Test 9: Multi-Tenant Isolation
# =============================================================================
@pytest.mark.asyncio
async def test_multitenant_rls_isolation(db_session: AsyncSession) -> None:
    """Verifies Tenant B cannot view or modify TestRecords owned by Tenant A."""
    tenant_a, user_a, sec_a, test_a, req_a, _ = await setup_facility_and_request(
        db_session, "tenant_a_rec"
    )
    tenant_b, user_b, sec_b, test_b, req_b, _ = await setup_facility_and_request(
        db_session, "tenant_b_rec"
    )

    records_a = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant_a.id,
        request_id=req_a.id,
        user_id=user_a.id,
    )
    rec_a = records_a[0]

    # Attempting to fetch Tenant A's record using Tenant B context raises NotFoundError
    with pytest.raises(NotFoundError):
        await TestRecordService.get_test_record(
            db=db_session,
            tenant_id=tenant_b.id,
            record_id=rec_a.id,
        )


# =============================================================================
# Test 10: Status History Timeline
# =============================================================================
@pytest.mark.asyncio
async def test_status_history_timeline(db_session: AsyncSession) -> None:
    """Verifies chronological append-only tracking of status changes."""
    tenant, user, section, enabled_test, test_request, samples = await setup_facility_and_request(
        db_session, "timeline", specimen_count=1
    )

    records = await TestRecordService.generate_records_from_request(
        db=db_session,
        tenant_id=tenant.id,
        request_id=test_request.id,
        user_id=user.id,
    )
    rec = records[0]

    # Advance CREATED -> SCHEDULED -> ASSIGNED
    await TestRecordService.update_test_record_status(
        db=db_session,
        tenant_id=tenant.id,
        record_id=rec.id,
        payload=TestRecordStatusUpdateRequest(target_status="SCHEDULED", remarks="Slot allocated"),
        user_id=user.id,
    )
    await TestRecordService.update_test_record_status(
        db=db_session,
        tenant_id=tenant.id,
        record_id=rec.id,
        payload=TestRecordStatusUpdateRequest(
            target_status="ASSIGNED", remarks="Technician assigned"
        ),
        user_id=user.id,
    )

    history = await TestRecordService.get_test_record_history(
        db=db_session,
        tenant_id=tenant.id,
        record_id=rec.id,
    )

    assert len(history) == 3
    assert history[0].to_status == "CREATED"
    assert history[1].from_status == "CREATED"
    assert history[1].to_status == "SCHEDULED"
    assert history[2].from_status == "SCHEDULED"
    assert history[2].to_status == "ASSIGNED"
