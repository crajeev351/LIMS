"""Part L7.5 Datasheet Submission, Versioning, Review Queue & Retest Tests.

Test Matrix:
1. Datasheet submission: locks record, creates immutable DatasheetRecordVersion snapshot & submission history.
2. Submission validation gate: invalid datasheet cannot be submitted (raises ValidationError).
3. Locked datasheet protection: already submitted datasheet raises ConflictError on duplicate submission.
4. Return for correction: unlocks datasheet, increments version to 2, logs history, enables re-editing.
5. Reopen workflow: supervisor reopens datasheet with reason, unlocks record, increments revision.
6. Module 8 Review Queue integration: lists submitted datasheets awaiting review with pagination.
7. Historical version retrieval: independently queries exact version snapshots (v1, v2).
8. Non-conformance retest initiation: spawns linked child TestRecord with '-R1' suffix in TestRetestRecord.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import ReasonCatalogue, TestRecord
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    DatasheetSubmissionHistory,
    TestExecution,
    TestRetestRecord,
    ValidationPolicy,
)
from app.modules.testing_execution.submission_schemas import (
    DatasheetReopenRequest,
    DatasheetReturnRequest,
    DatasheetSubmitRequest,
    RetestInitiationRequest,
    TechnicalReviewDecision,
    TechnicalReviewDecisionRequest,
)
from app.modules.testing_execution.submission_service import SubmissionService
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
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def sub_env(db_session: AsyncSession) -> dict[str, Any]:
    """Sets up a complete test environment with Tenant, Laboratory, Users, Formula, Template, Datasheet and Reasons."""
    await set_super_admin_context(db_session, True)

    suffix = uuid.uuid4().hex[:8]
    s = f"{suffix}_{uuid.uuid4().hex[:6]}"

    lab_type = (
        (await db_session.execute(text("SELECT id FROM laboratory_types LIMIT 1")))
        .scalars()
        .first()
    )
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_{suffix}",
            name=f"Testing Lab Type {suffix}",
            is_active=True,
        )
        db_session.add(lab_type_obj)
        await db_session.flush()
        lab_type_id = lab_type_obj.id
    elif hasattr(lab_type, "id"):
        lab_type_id = lab_type.id
    else:
        lab_type_id = lab_type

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
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"technician_{suffix}@facility.local",
        normalized_email=f"technician_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    reviewer = User(
        email=f"reviewer_{suffix}@facility.local",
        normalized_email=f"reviewer_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    db_session.add_all([user, reviewer])
    await db_session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Section {s}",
        code=f"SEC_{s[:6].upper()}",
        is_active=True,
    )
    db_session.add(section)
    await db_session.flush()

    # Reason catalogue entries
    return_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        category="RETEST",
        code=f"RET_{s[:6].upper()}",
        title="Sample Dimension Discrepancy",
        requires_explanation=True,
        is_active=True,
    )
    reopen_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        category="RETEST",
        code=f"REOP_{s[:6].upper()}",
        title="Typographical Correction Requested",
        requires_explanation=True,
        is_active=True,
    )
    db_session.add_all([return_reason, reopen_reason])
    await db_session.flush()

    # Customer, Inward, Sample
    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id = uuid.uuid4()
    sample_id = uuid.uuid4()

    await db_session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Customer {suffix}')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{user.id}', 'ACCEPTED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Material {suffix}')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:6]}', 1)"
        )
    )

    # Master Test and Enabled Test
    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Compressive Test', 'MT_{s[:6]}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )

    # Test Request and Item
    req_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
            f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{s[:6]}', '{inw_id}', 'SCHEDULED')"
        )
    )
    tri_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id}', '{tenant.id}', '{req_id}', '{item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )

    # Formula
    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{s[:6].upper()}",
        name="Compressive Evaluator",
        is_active=True,
    )
    db_session.add(formula)
    await db_session.flush()

    formula_version = FormulaVersion(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        formula_id=formula.id,
        version_number=1,
        expression="(load_kn * 1000) / area_mm2",
        ast_representation={},
        input_parameters=[
            {"name": "load_kn", "data_type": "DECIMAL", "required": True},
            {"name": "area_mm2", "data_type": "DECIMAL", "required": True},
        ],
        rounding_places=2,
        status="PUBLISHED",
    )
    db_session.add(formula_version)
    await db_session.flush()

    template_parameters = [
        {
            "id": "load_kn",
            "label": "Max Failure Load",
            "field_type": "DECIMAL",
            "required": True,
            "min_value": "10.0",
            "max_value": "1000.0",
        },
        {
            "id": "area_mm2",
            "label": "Cross Section Area",
            "field_type": "DECIMAL",
            "required": True,
            "min_value": "100.0",
            "max_value": "50000.0",
        },
        {
            "id": formula.code.lower(),
            "label": "Compressive Strength",
            "field_type": "CALCULATED",
            "required": False,
        },
    ]

    template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{suffix.upper()}",
        name=f"Concrete Datasheet {suffix}",
        version=1,
        is_active=True,
        parameters=template_parameters,
    )
    db_session.add(template)
    await db_session.flush()

    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )

    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{user.id}', '{date.today()}', 'ASSIGNED')"
        )
    )

    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=user.id,
        status="IN_PROGRESS",
        started_at=datetime.now(UTC),
    )
    db_session.add(execution)
    await db_session.flush()

    datasheet = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        execution_id=execution.id,
        template_id=template.id,
        template_version=1,
        status="DRAFT",
        version=1,
        is_locked=False,
    )
    db_session.add(datasheet)

    policy = ValidationPolicy(
        tenant_id=tenant.id,
        out_of_range_action="REQUIRE_REASON",
    )
    db_session.add(policy)
    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "reviewer_id": reviewer.id,
        "template_id": template.id,
        "datasheet_id": datasheet.id,
        "test_record_id": tr_id,
        "execution_id": execution.id,
        "return_reason_id": return_reason.id,
        "reopen_reason_id": reopen_reason.id,
    }


@pytest.mark.asyncio
async def test_submit_datasheet_success(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 1: Submitting validated datasheet locks record and archives immutable revision snapshot."""
    # 1. Draft valid inputs
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )

    # 2. Run calculation
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 3. Submit
    version_resp = await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=DatasheetSubmitRequest(remarks="Initial technician submission"),
    )

    assert version_resp.version_number == 1
    assert len(version_resp.field_values_snapshot) >= 2

    # 4. Verify Datasheet state
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    assert ds.is_locked is True
    assert ds.status == "SUBMITTED"

    # 5. Verify Submission History
    hist_stmt = select(DatasheetSubmissionHistory).where(
        DatasheetSubmissionHistory.datasheet_record_id == sub_env["datasheet_id"],
        DatasheetSubmissionHistory.action == "SUBMIT",
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.to_status == "SUBMITTED"

    # 6. Verify TestExecution and TestRecord synchronization
    exec_rec = await db_session.get(TestExecution, sub_env["execution_id"])
    assert exec_rec is not None
    assert exec_rec.status == "COMPLETED"

    tr_rec = await db_session.get(TestRecord, sub_env["test_record_id"])
    assert tr_rec is not None
    assert tr_rec.status == "PENDING_REVIEW"


@pytest.mark.asyncio
async def test_submit_fails_when_validation_fails(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 2: Submitting an invalid datasheet with missing required fields is rejected with ValidationError."""
    # Attempt submit without providing required parameters
    with pytest.raises(ValidationError) as exc_info:
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            user_id=sub_env["user_id"],
        )

    assert "blocking validation error" in str(exc_info.value)

    # Verify datasheet remains unlocked
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    assert ds.is_locked is False
    assert ds.status == "VALIDATION_FAILED"


@pytest.mark.asyncio
async def test_submit_fails_on_already_locked_datasheet(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 3: Attempting to submit a locked datasheet raises ConflictError."""
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    ds.is_locked = True
    ds.status = "SUBMITTED"
    await db_session.commit()

    with pytest.raises(ConflictError) as exc_info:
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            user_id=sub_env["user_id"],
        )

    assert "already locked" in str(exc_info.value)


@pytest.mark.asyncio
async def test_return_for_correction_workflow(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 4: Reviewer returning datasheet unlocks record, increments version counter, and logs history."""
    # 1. Prepare and submit
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 2. Reviewer returns for correction
    ret_res = await SubmissionService.return_for_correction(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["reviewer_id"],
        payload=DatasheetReturnRequest(
            reason_id=sub_env["return_reason_id"],
            remarks="Area measurement does not match physical core diameter.",
        ),
    )

    assert ret_res["status"] == "RETURNED_FOR_CORRECTION"
    assert ret_res["is_locked"] is False
    assert ret_res["current_version_number"] == 2

    # 3. Technician can edit and resubmit under version 2
    p2 = DatasheetDraftSaveRequest(
        version=ret_res["version"],  # optimistic lock matches new version counter
        field_values=[
            FieldValueInput(
                parameter_id="area_mm2", text_value="24800.0", numeric_value=Decimal("24800.0")
            ),
        ],
        change_reason="Corrected core area per reviewer note",
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p2,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    v2_resp = await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=DatasheetSubmitRequest(remarks="Resubmission with corrected diameter area"),
    )

    assert v2_resp.version_number == 2


@pytest.mark.asyncio
async def test_reopen_workflow(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 5: Supervisor reopens submitted/approved datasheet with reason and remarks."""
    # Prepare and submit
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # Reopen
    reopen_res = await SubmissionService.reopen_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["reviewer_id"],
        payload=DatasheetReopenRequest(
            reason_id=sub_env["reopen_reason_id"],
            remarks="Client requested re-verification of loading rate notes.",
        ),
    )

    assert reopen_res["status"] == "REOPENED"
    assert reopen_res["is_locked"] is False
    assert reopen_res["current_version_number"] == 2


@pytest.mark.asyncio
async def test_module8_review_queue(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 6: Module 8 review queue retrieves submitted datasheets with pagination and metadata."""
    # Submit datasheet
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # Query queue
    queue = await SubmissionService.get_review_queue(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        page=1,
        page_size=10,
    )

    assert queue.total_count >= 1
    ds_ids = [item.datasheet_id for item in queue.items]
    assert sub_env["datasheet_id"] in ds_ids


@pytest.mark.asyncio
async def test_version_history_and_snapshot_retrieval(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 7: Immutable historical revisions can be retrieved and inspected."""
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # Retrieve all versions
    versions = await SubmissionService.get_datasheet_versions(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
    )
    assert len(versions) == 1
    assert versions[0].version_number == 1

    # Retrieve version 1 snapshot
    v1 = await SubmissionService.get_version_snapshot(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        version_number=1,
    )
    assert v1.version_number == 1

    # Non-existent version raises NotFoundError
    with pytest.raises(NotFoundError):
        await SubmissionService.get_version_snapshot(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            version_number=99,
        )


@pytest.mark.asyncio
async def test_retest_initiation_full_test_repeat(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test 8: Full test retest generates linked new child TestRecord with '-R1' suffix."""
    retest_resp = await SubmissionService.initiate_retest(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=RetestInitiationRequest(
            retest_type="FULL_TEST_REPEAT",
            reason_id=sub_env["return_reason_id"],
            justification="Specimen failed during loading due to shear crack along curing line.",
        ),
    )

    assert retest_resp.original_test_record_id == sub_env["test_record_id"]
    assert "-R1" in retest_resp.new_test_id_number
    assert retest_resp.status == "PENDING_APPROVAL"

    # Verify link in database
    await set_tenant_context(db_session, sub_env["tenant_id"])
    rec = await db_session.get(TestRetestRecord, retest_resp.retest_record_id)
    assert rec is not None
    assert rec.replacement_test_record_id == retest_resp.new_test_record_id


@pytest.mark.asyncio
async def test_technical_review_decision_approve(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Technical Reviewer approves submitted datasheet -> APPROVED, locked, ready for Quality Verification."""
    # 1. Prepare and submit datasheet
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 2. Technical Reviewer approves
    decision_resp = await SubmissionService.technical_review_decision(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["reviewer_id"],
        payload=TechnicalReviewDecisionRequest(
            decision=TechnicalReviewDecision.APPROVE,
            remarks="Results within specification limits, methodology sound.",
        ),
    )

    assert decision_resp.decision == TechnicalReviewDecision.APPROVE
    assert decision_resp.status == "APPROVED"
    assert decision_resp.is_locked is True
    assert decision_resp.version == 1

    # 3. Verify datasheet state
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    assert ds.status == "APPROVED"
    assert ds.is_locked is True
    assert ds.approved_by_user_id == sub_env["reviewer_id"]

    # 4. Verify TestRecord and TestExecution sync
    tr = await db_session.get(TestRecord, sub_env["test_record_id"])
    assert tr is not None
    assert tr.status == "COMPLETED"

    exec_rec = await db_session.get(TestExecution, sub_env["execution_id"])
    assert exec_rec is not None
    assert exec_rec.status == "COMPLETED"

    # 5. Verify audit history
    hist_stmt = select(DatasheetSubmissionHistory).where(
        DatasheetSubmissionHistory.datasheet_record_id == sub_env["datasheet_id"],
        DatasheetSubmissionHistory.action == "TECHNICAL_REVIEW_APPROVE",
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.from_status == "SUBMITTED"
    assert hist.to_status == "APPROVED"
    assert hist.action_by_user_id == sub_env["reviewer_id"]


@pytest.mark.asyncio
async def test_technical_review_decision_return_for_correction(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Technical Reviewer returns datasheet for correction -> unlocked, version incremented, returned to technician."""
    # 1. Prepare and submit datasheet
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 2. Technical Reviewer returns for correction
    decision_resp = await SubmissionService.technical_review_decision(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["reviewer_id"],
        payload=TechnicalReviewDecisionRequest(
            decision=TechnicalReviewDecision.RETURN_FOR_CORRECTION,
            reason_id=sub_env["return_reason_id"],
            remarks="Area measurement does not match physical core diameter. Please re-measure.",
        ),
    )

    assert decision_resp.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION
    assert decision_resp.status == "RETURNED_FOR_CORRECTION"
    assert decision_resp.is_locked is False
    assert decision_resp.version == 2  # version incremented

    # 3. Verify datasheet state
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    assert ds.status == "RETURNED_FOR_CORRECTION"
    assert ds.is_locked is False
    assert ds.current_version_number == 2

    # 4. Verify TestRecord and TestExecution sync
    tr = await db_session.get(TestRecord, sub_env["test_record_id"])
    assert tr is not None
    assert tr.status == "RETURNED_FOR_CORRECTION"

    exec_rec = await db_session.get(TestExecution, sub_env["execution_id"])
    assert exec_rec is not None
    assert exec_rec.status == "IN_PROGRESS"
    assert exec_rec.completed_at is None

    # 5. Verify audit history
    hist_stmt = select(DatasheetSubmissionHistory).where(
        DatasheetSubmissionHistory.datasheet_record_id == sub_env["datasheet_id"],
        DatasheetSubmissionHistory.action == "TECHNICAL_REVIEW_RETURN",
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.from_status == "SUBMITTED"
    assert hist.to_status == "RETURNED_FOR_CORRECTION"
    assert hist.reason_id == sub_env["return_reason_id"]


@pytest.mark.asyncio
async def test_technical_review_decision_request_clarification(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Technical Reviewer requests clarification -> status CLARIFICATION_REQUESTED, stays locked."""
    # 1. Prepare and submit datasheet
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 2. Technical Reviewer requests clarification
    decision_resp = await SubmissionService.technical_review_decision(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["reviewer_id"],
        payload=TechnicalReviewDecisionRequest(
            decision=TechnicalReviewDecision.REQUEST_CLARIFICATION,
            remarks="Please clarify the loading rate units used in observation row 3.",
        ),
    )

    assert decision_resp.decision == TechnicalReviewDecision.REQUEST_CLARIFICATION
    assert decision_resp.status == "CLARIFICATION_REQUESTED"
    assert decision_resp.is_locked is True  # stays locked for clarification
    assert decision_resp.version == 1

    # 3. Verify datasheet state
    await set_tenant_context(db_session, sub_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, sub_env["datasheet_id"])
    assert ds is not None
    assert ds.status == "CLARIFICATION_REQUESTED"
    assert ds.is_locked is True

    # 4. Verify TestRecord sync
    tr = await db_session.get(TestRecord, sub_env["test_record_id"])
    assert tr is not None
    assert tr.status == "CLARIFICATION_REQUESTED"

    # 5. Verify audit history
    hist_stmt = select(DatasheetSubmissionHistory).where(
        DatasheetSubmissionHistory.datasheet_record_id == sub_env["datasheet_id"],
        DatasheetSubmissionHistory.action == "TECHNICAL_REVIEW_CLARIFICATION",
    )
    hist = (await db_session.execute(hist_stmt)).scalars().first()
    assert hist is not None
    assert hist.from_status == "SUBMITTED"
    assert hist.to_status == "CLARIFICATION_REQUESTED"


@pytest.mark.asyncio
async def test_technical_review_segregation_of_duties(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Segregation of duties - submitter cannot review their own datasheet."""
    # 1. Prepare and submit datasheet as technician
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # 2. Same user tries to review (should fail)
    from app.core.exceptions import ForbiddenError

    with pytest.raises(ForbiddenError) as exc_info:
        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            user_id=sub_env["user_id"],  # SAME USER who submitted
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Attempting to self-approve",
            ),
        )

    assert "Segregation of duties violation" in str(exc_info.value)
    assert "cannot review a datasheet you submitted" in str(exc_info.value)


@pytest.mark.asyncio
async def test_technical_review_decision_invalid_status(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Technical review decision fails if datasheet not in SUBMITTED status."""
    # Try to review a DRAFT datasheet (not submitted)
    from app.core.exceptions import ConflictError

    with pytest.raises(ConflictError) as exc_info:
        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            user_id=sub_env["reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Attempting to review draft",
            ),
        )

    assert "Must be 'SUBMITTED'" in str(exc_info.value)


@pytest.mark.asyncio
async def test_technical_review_role_enforcement(
    db_session: AsyncSession,
    sub_env: dict[str, Any],
) -> None:
    """Test L8.2: Only Technical Managers, Section Heads, Lab Admins can perform technical review."""
    # Setup: prepare and submit datasheet
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="500.0", numeric_value=Decimal("500.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="25000.0", numeric_value=Decimal("25000.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=sub_env["tenant_id"],
        datasheet_id=sub_env["datasheet_id"],
        user_id=sub_env["user_id"],
    )

    # Create a user without supervisor role (regular technician)
    from app.core.exceptions import ForbiddenError
    from app.modules.users.models import User

    non_supervisor = User(
        email=f"non_supervisor_{uuid.uuid4().hex[:6]}@facility.local",
        normalized_email=f"non_supervisor_{uuid.uuid4().hex[:6]}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    db_session.add(non_supervisor)
    await db_session.flush()

    # Non-supervisor tries to review
    with pytest.raises(ForbiddenError) as exc_info:
        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=sub_env["tenant_id"],
            datasheet_id=sub_env["datasheet_id"],
            user_id=non_supervisor.id,
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Non-supervisor attempting review",
            ),
            is_supervisor=False,
        )

    assert "Only Technical Managers" in str(exc_info.value)
