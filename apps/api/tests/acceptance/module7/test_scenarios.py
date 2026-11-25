"""Module 7 End-to-End Acceptance Test Suite (TS-7.1 to TS-7.32).

Compliance:
- NABL ISO/IEC 17025:2017 Control Traceability
- Zero Hardcoding Rule Block (Rule 2)
- All 32 Named Acceptance Scenarios
"""

from __future__ import annotations

import decimal
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.equipment.models import Instrument, InstrumentCalibration
from app.modules.formulas.models import (
    CalculationFormula,
    FormulaVersion,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.automation_tasks import TestingAutomationService
from app.modules.testing_execution.calculation_schemas import (
    CalculationTriggerRequest,
)
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
    ObservationInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.device_adapter import (
    SerialScaleDeviceAdapter,
    TcpUtmDeviceAdapter,
)
from app.modules.testing_execution.equipment_schemas import (
    DeviceReadingIngestRequest,
    EquipmentUsageRecordRequest,
    TestDeviationCreateRequest,
)
from app.modules.testing_execution.equipment_service import EquipmentService
from app.modules.testing_execution.models import (
    ExecutionSettings,
)
from app.modules.testing_execution.schemas import (
    ExecutionCompletePayload,
    ExecutionIssuePayload,
    ExecutionPausePayload,
    ExecutionResumePayload,
    ExecutionStartPayload,
    SampleVerificationCheckItem,
    SampleVerificationPayload,
)
from app.modules.testing_execution.service import ExecutionService
from app.modules.testing_execution.submission_schemas import (
    DatasheetReopenRequest,
    DatasheetReturnRequest,
    DatasheetSubmitRequest,
    RetestInitiationRequest,
)
from app.modules.testing_execution.submission_service import SubmissionService
from app.modules.users.models import LaboratorySection, User


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated session fixture per acceptance test."""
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


async def provision_acceptance_env(session: AsyncSession, prefix: str) -> dict[str, Any]:
    """Provisions complete multi-tier LIMS environment for acceptance scenarios."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(code=f"TYP_{prefix[:4]}", name=f"Type {prefix}")
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    uid = uuid.uuid4().hex[:8]
    s = f"{prefix}_{uid}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Acceptance Lab {s}",
        legal_name=f"Acceptance Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"acc_{s}@lab.local",
        address_line1="Plot 42 Biotech Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # Technician user
    tech_user = User(
        email=f"tech_{s}@lab.local",
        normalized_email=f"tech_{s}@lab.local".lower(),
        password_hash="argon2_hashed",
        is_active=True,
    )
    session.add(tech_user)

    # Supervisor user
    sup_user = User(
        email=f"sup_{s}@lab.local",
        normalized_email=f"sup_{s}@lab.local".lower(),
        password_hash="argon2_hashed",
        is_active=True,
    )
    session.add(sup_user)

    # Unauthorized user
    other_user = User(
        email=f"unauth_{s}@lab.local",
        normalized_email=f"unauth_{s}@lab.local".lower(),
        password_hash="argon2_hashed",
        is_active=True,
    )
    session.add(other_user)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Mechanical Section {s}",
        code=f"SEC_{uid.upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # Customer and Inward hierarchy
    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id = uuid.uuid4()
    sample_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{uid.upper()}', 'Client {prefix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{uid.upper()}', '{cust_id}', '{tech_user.id}', 'ACCEPTED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Steel Specimen {prefix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{uid.upper()}', 1)"
        )
    )

    # Master test & enabled test
    mt_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{mt_id}', 'Tensile Strength Acceptance', 'MT_{uid.upper()}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{mt_id}', '{section.id}', true)"
        )
    )

    # Datasheet template with parameters
    tpl_id = uuid.uuid4()
    params = [
        {"id": "width", "label": "Specimen Width", "field_type": "DECIMAL", "required": True},
        {
            "id": "thickness",
            "label": "Specimen Thickness",
            "field_type": "DECIMAL",
            "required": True,
        },
        {
            "id": "max_load",
            "label": "Maximum Failure Load",
            "field_type": "DECIMAL",
            "required": True,
        },
        {
            "id": f"form_{uid.lower()}",
            "label": "Tensile Strength",
            "field_type": "CALCULATED",
            "required": False,
        },
    ]
    tpl = DatasheetTemplate(
        id=tpl_id,
        tenant_id=tenant.id,
        code=f"TPL_{uid.upper()}",
        name=f"Template {prefix}",
        version=1,
        is_published=True,
        parameters=params,
    )
    session.add(tpl)

    # Formula & Version
    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{uid.upper()}",
        name=f"Formula {prefix}",
        is_active=True,
    )
    session.add(formula)
    await session.flush()

    formula_version = FormulaVersion(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        formula_id=formula.id,
        version_number=1,
        expression="(max_load * 1000) / (width * thickness)",
        ast_representation={},
        input_parameters=[
            {"name": "max_load", "data_type": "DECIMAL", "required": True},
            {"name": "width", "data_type": "DECIMAL", "required": True},
            {"name": "thickness", "data_type": "DECIMAL", "required": True},
        ],
        rounding_places=2,
        status="PUBLISHED",
        is_locked=True,
    )
    session.add(formula_version)

    # Execution settings
    settings_obj = ExecutionSettings(
        tenant_id=tenant.id,
        required_sample_verification_checks=[
            "IDENTITY",
            "CONDITION",
            "CONTAINER",
            "SEAL",
            "QUANTITY",
        ],
        allow_technician_pause=True,
        max_pause_duration_hours=24,
        equipment_calibration_enforcement="STRICT",
        max_attachment_size_mb=25,
        allowed_attachment_mimes=["image/jpeg", "image/png", "application/pdf"],
    )
    session.add(settings_obj)

    # Reason items in reason_catalogue
    pause_reason_id = uuid.uuid4()
    hold_reason_id = uuid.uuid4()
    retest_reason_id = uuid.uuid4()
    return_reason_id = uuid.uuid4()
    reopen_reason_id = uuid.uuid4()
    cal_reason_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO reason_catalogue (id, tenant_id, category, code, title, description, is_active) "
            f"VALUES "
            f"('{pause_reason_id}', '{tenant.id}', 'PAUSE', 'PWR_{uid[:4].upper()}', 'Power Interruption', 'Power cut', true), "
            f"('{hold_reason_id}', '{tenant.id}', 'HOLD', 'DEF_{uid[:4].upper()}', 'Specimen Defect', 'Defect noted', true), "
            f"('{retest_reason_id}', '{tenant.id}', 'RETEST', 'VIB_{uid[:4].upper()}', 'Machine Vibration', 'Vibration detected', true), "
            f"('{return_reason_id}', '{tenant.id}', 'RETURN', 'INC_{uid[:4].upper()}', 'Incomplete Observations', 'Missing replicates', true), "
            f"('{reopen_reason_id}', '{tenant.id}', 'REOPEN', 'AUD_{uid[:4].upper()}', 'Audit Query', 'Post-approval query', true), "
            f"('{cal_reason_id}', '{tenant.id}', 'CALIBRATION_OVERRIDE', 'CAL_{uid[:4].upper()}', 'Calibration Override', 'Emergency override', true)"
        )
    )

    # Test Request & Item
    req_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) "
            f"VALUES ('{req_id}', '{tenant.id}', '{inw_id}', 'REQ_{uid.upper()}', 'CONFIRMED')"
        )
    )
    tri_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id}', '{tenant.id}', '{req_id}', '{item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )

    # Test Record
    tr_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TR_{uid.upper()}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{tpl_id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO test_record_samples (id, tenant_id, test_record_id, sample_id, specimen_sub_index, contribution_role) "
            f"VALUES ('{uuid.uuid4()}', '{tenant.id}', '{tr_id}', '{sample_id}', 1, 'PRIMARY')"
        )
    )

    # Job Card & Item
    card_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{card_id}', '{tenant.id}', 'JC_{uid.upper()}', '{section.id}', '{tech_user.id}', '{date.today()}', 'ASSIGNED')"
        )
    )
    sched_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id}', '{tenant.id}', '{tr_id}', '{section.id}', '{date.today()}', '{date.today()}', '09:00', '11:00', 120)"
        )
    )
    jci_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id}', '{tenant.id}', '{card_id}', '{tr_id}', '{sched_id}', '{sample_id}', 1)"
        )
    )

    # Instrument
    inst = Instrument(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        section_id=section.id,
        instrument_id=f"EQ-UTM-{uid.upper()}",
        name=f"UTM Machine {prefix}",
        serial_number=f"SN-{uid.upper()}",
        status="ACTIVE",
        current_calibration_due=date.today() + timedelta(days=90),
        is_active=True,
    )
    session.add(inst)

    valid_cal = InstrumentCalibration(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        instrument_id=inst.id,
        certificate_number=f"CAL-VALID-{uid[:4].upper()}",
        calibration_date=date.today() - timedelta(days=30),
        due_date=date.today() + timedelta(days=90),
        calibrated_by_agency="Accredited Metrology Lab",
        status="VALID",
    )
    session.add(valid_cal)
    await session.commit()

    return {
        "tenant_id": tenant.id,
        "lab_id": lab.id,
        "tech_user_id": tech_user.id,
        "sup_user_id": sup_user.id,
        "other_user_id": other_user.id,
        "section_id": section.id,
        "job_card_id": card_id,
        "test_record_id": tr_id,
        "template_id": tpl_id,
        "formula_id": formula.id,
        "formula_code": formula.code.lower(),
        "formula_version_id": formula_version.id,
        "instrument_id": inst.id,
        "pause_reason_id": pause_reason_id,
        "hold_reason_id": hold_reason_id,
        "retest_reason_id": retest_reason_id,
        "return_reason_id": return_reason_id,
        "reopen_reason_id": reopen_reason_id,
        "cal_reason_id": cal_reason_id,
    }


def make_valid_verification_payload() -> SampleVerificationPayload:
    return SampleVerificationPayload(
        checks=[
            SampleVerificationCheckItem(
                check_code="IDENTITY", passed=True, remarks="Matches label"
            ),
            SampleVerificationCheckItem(check_code="CONDITION", passed=True, remarks="Intact"),
            SampleVerificationCheckItem(check_code="CONTAINER", passed=True, remarks="Sealed box"),
            SampleVerificationCheckItem(
                check_code="SEAL", passed=True, remarks="Security seal intact"
            ),
            SampleVerificationCheckItem(
                check_code="QUANTITY", passed=True, remarks="3 specimens confirmed"
            ),
        ],
        overall_passed=True,
        remarks="Physical verification completed satisfactorily",
    )


# ==============================================================================
# ACCEPTANCE SUITE SCENARIOS (TS-7.1 TO TS-7.32)
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_ts_7_1_technician_workbench_scoping(db_session: AsyncSession) -> None:
    """TS-7.1: Personalized technician workbench displays only assigned cards and executions."""
    env = await provision_acceptance_env(db_session, "ts71")
    dashboard = await ExecutionService.get_technician_dashboard(
        db=db_session, tenant_id=env["tenant_id"], user_id=env["tech_user_id"]
    )
    assert dashboard.assigned_count >= 1
    assert any(c["id"] == str(env["job_card_id"]) for c in dashboard.assigned_job_cards)

    # Other user must see zero assignments
    other_db = await ExecutionService.get_technician_dashboard(
        db=db_session, tenant_id=env["tenant_id"], user_id=env["other_user_id"]
    )
    assert other_db.assigned_count == 0


@pytest.mark.asyncio
async def test_scenario_ts_7_2_sample_verification_gate(db_session: AsyncSession) -> None:
    """TS-7.2: Execution cannot start if physical sample verification checklist is failed."""
    env = await provision_acceptance_env(db_session, "ts72")
    payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=SampleVerificationPayload(
            checks=[
                SampleVerificationCheckItem(check_code="IDENTITY", passed=True),
                SampleVerificationCheckItem(
                    check_code="CONDITION", passed=False, remarks="Chipped"
                ),
                SampleVerificationCheckItem(check_code="CONTAINER", passed=True),
                SampleVerificationCheckItem(check_code="SEAL", passed=True),
                SampleVerificationCheckItem(check_code="QUANTITY", passed=True),
            ],
            overall_passed=False,
            remarks="Defective sample",
        ),
    )
    with pytest.raises(ValidationError) as exc:
        await ExecutionService.start_execution(
            db=db_session, tenant_id=env["tenant_id"], user_id=env["tech_user_id"], payload=payload
        )
    assert "Physical sample verification failed" in str(exc.value)


@pytest.mark.asyncio
async def test_scenario_ts_7_3_technician_cross_access_restriction(
    db_session: AsyncSession,
) -> None:
    """TS-7.3: Technician cannot start execution on a job card assigned to another user."""
    env = await provision_acceptance_env(db_session, "ts73")
    payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
    )
    with pytest.raises(ForbiddenError):
        await ExecutionService.start_execution(
            db=db_session, tenant_id=env["tenant_id"], user_id=env["other_user_id"], payload=payload
        )


@pytest.mark.asyncio
async def test_scenario_ts_7_4_execution_start_and_status_sync(db_session: AsyncSession) -> None:
    """TS-7.4: Execution start synchronizes JobCard and TestRecord to IN_PROGRESS."""
    env = await provision_acceptance_env(db_session, "ts74")
    payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
    )
    res = await ExecutionService.start_execution(
        db=db_session, tenant_id=env["tenant_id"], user_id=env["tech_user_id"], payload=payload
    )
    assert res.status == "IN_PROGRESS"
    assert res.started_at is not None


@pytest.mark.asyncio
async def test_scenario_ts_7_5_and_7_6_pause_resume_duration(db_session: AsyncSession) -> None:
    """TS-7.5 & TS-7.6: Interruption pause with reason catalogue audit, and resume duration accumulation."""
    env = await provision_acceptance_env(db_session, "ts75")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    # Pause
    paused = await ExecutionService.pause_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=ExecutionPausePayload(
            reason_id=env["pause_reason_id"], remarks="Waiting for power"
        ),
    )
    assert paused.status == "PAUSED"

    # Resume
    resumed = await ExecutionService.resume_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=ExecutionResumePayload(remarks="Power restored"),
    )
    assert resumed.status == "IN_PROGRESS"


@pytest.mark.asyncio
async def test_scenario_ts_7_7_execution_on_hold_issue(db_session: AsyncSession) -> None:
    """TS-7.7: Raising operational issue transitions execution to ON_HOLD."""
    env = await provision_acceptance_env(db_session, "ts77")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    held = await ExecutionService.raise_issue(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=ExecutionIssuePayload(
            reason_id=env["hold_reason_id"], remarks="Microcracks detected"
        ),
    )
    assert held.status == "ON_HOLD"


@pytest.mark.asyncio
async def test_scenario_ts_7_8_execution_completion(db_session: AsyncSession) -> None:
    """TS-7.8: Completion of physical test execution freezes stopwatch timestamp."""
    env = await provision_acceptance_env(db_session, "ts78")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    comp = await ExecutionService.complete_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=ExecutionCompletePayload(remarks="Test completed"),
    )
    assert comp.status == "COMPLETED"
    assert comp.completed_at is not None


@pytest.mark.asyncio
async def test_scenario_ts_7_9_to_7_14_dynamic_datasheet_and_concurrency(
    db_session: AsyncSession,
) -> None:
    """TS-7.9 through TS-7.14: Dynamic datasheet rendering, multi-specimen tabular entry, optimistic locking."""
    env = await provision_acceptance_env(db_session, "ts79")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    schema = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db_session, tenant_id=env["tenant_id"], execution_id=start_res.id
    )
    assert schema.version == 1
    assert len(schema.parameters) == 4

    # TS-7.11 & TS-7.12: Save draft observations
    save_payload = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="width", numeric_value=decimal.Decimal("25.0")),
            FieldValueInput(parameter_id="thickness", numeric_value=decimal.Decimal("10.0")),
            FieldValueInput(parameter_id="max_load", numeric_value=decimal.Decimal("125.0")),
        ],
        observations=[
            ObservationInput(
                row_index=1, specimen_identifier="SP-1", observation_data={"load": 125.0}
            ),
        ],
        change_reason="Initial reading entry",
    )
    saved = await DatasheetService.save_draft(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=schema.datasheet_id,
        user_id=env["tech_user_id"],
        payload=save_payload,
    )
    assert saved.version == 2

    # TS-7.13: Optimistic concurrency conflict when using stale version
    with pytest.raises(ConflictError):
        await DatasheetService.save_draft(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=schema.datasheet_id,
            user_id=env["tech_user_id"],
            payload=DatasheetDraftSaveRequest(version=1, field_values=[]),
        )

    # TS-7.14: Field mutation audit trail
    history = await DatasheetService.get_field_history(
        db=db_session, tenant_id=env["tenant_id"], datasheet_id=schema.datasheet_id
    )
    assert len(history) >= 3


@pytest.mark.asyncio
async def test_scenario_ts_7_15_to_7_17_ast_formula_arbitrary_precision(
    db_session: AsyncSession,
) -> None:
    """TS-7.15 to TS-7.17: AST calculation with Decimal arithmetic and formula version pinning."""
    env = await provision_acceptance_env(db_session, "ts715")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    ds = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db_session, tenant_id=env["tenant_id"], execution_id=start_res.id
    )

    # Save inputs: width=25, thickness=10, max_load=125
    # Formula: (max_load * 1000) / (width * thickness) = (125000) / 250 = 500.0000 MPa
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=DatasheetDraftSaveRequest(
            version=ds.version,
            field_values=[
                FieldValueInput(parameter_id="width", numeric_value=decimal.Decimal("25.0")),
                FieldValueInput(parameter_id="thickness", numeric_value=decimal.Decimal("10.0")),
                FieldValueInput(parameter_id="max_load", numeric_value=decimal.Decimal("125.0")),
            ],
        ),
    )

    calc_res = await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=CalculationTriggerRequest(rounding_places=4),
    )
    assert calc_res.status == "SUCCESS"
    assert calc_res.outputs[env["formula_code"]] == "500.0000"


@pytest.mark.asyncio
async def test_scenario_ts_7_18_to_7_22_validation_submission_review_queue(
    db_session: AsyncSession,
) -> None:
    """TS-7.18 to TS-7.22: Pre-submission validation, immutable snapshot creation, lock enforcement, review queue."""
    env = await provision_acceptance_env(db_session, "ts718")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    ds = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db_session, tenant_id=env["tenant_id"], execution_id=start_res.id
    )

    # Populate required fields
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=DatasheetDraftSaveRequest(
            version=ds.version,
            field_values=[
                FieldValueInput(parameter_id="width", numeric_value=decimal.Decimal("25.0")),
                FieldValueInput(parameter_id="thickness", numeric_value=decimal.Decimal("10.0")),
                FieldValueInput(parameter_id="max_load", numeric_value=decimal.Decimal("125.0")),
            ],
        ),
    )

    # Calculate formula output
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )

    # 1. Validation check
    val = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )
    assert val.is_valid is True

    # 2. Submit datasheet
    sub = await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=DatasheetSubmitRequest(remarks="Formal test submission"),
    )
    assert sub.version_number == 1

    # 3. Locking enforcement: modifications now blocked
    with pytest.raises(ConflictError):
        await DatasheetService.save_draft(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=ds.datasheet_id,
            user_id=env["tech_user_id"],
            payload=DatasheetDraftSaveRequest(version=1, field_values=[]),
        )

    # 4. Review Queue presence
    queue = await SubmissionService.get_review_queue(
        db=db_session, tenant_id=env["tenant_id"], page=1, page_size=10
    )
    assert any(item.datasheet_id == ds.datasheet_id for item in queue.items)


@pytest.mark.asyncio
async def test_scenario_ts_7_23_and_7_24_return_and_reopen_lifecycle(
    db_session: AsyncSession,
) -> None:
    """TS-7.23 & TS-7.24: Reviewer return for correction and supervisor reopening workflows."""
    env = await provision_acceptance_env(db_session, "ts723")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    ds = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db_session, tenant_id=env["tenant_id"], execution_id=start_res.id
    )

    # Populate required fields
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=DatasheetDraftSaveRequest(
            version=ds.version,
            field_values=[
                FieldValueInput(parameter_id="width", numeric_value=decimal.Decimal("25.0")),
                FieldValueInput(parameter_id="thickness", numeric_value=decimal.Decimal("10.0")),
                FieldValueInput(parameter_id="max_load", numeric_value=decimal.Decimal("125.0")),
            ],
        ),
    )

    # Calculate formula output
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )

    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )

    # Return for correction
    ret = await SubmissionService.return_for_correction(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["sup_user_id"],
        payload=DatasheetReturnRequest(
            reason_id=env["return_reason_id"], remarks="Please verify width measurement"
        ),
    )
    assert ret["status"] == "RETURNED_FOR_CORRECTION"
    assert ret["current_version_number"] == 2

    # Re-calculate and Re-submit and then Reopen
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )
    await SubmissionService.submit_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
    )
    reopen = await SubmissionService.reopen_datasheet(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["sup_user_id"],
        payload=DatasheetReopenRequest(
            reason_id=env["reopen_reason_id"], remarks="Reopening for audit inspection"
        ),
    )
    assert reopen["status"] == "REOPENED"


@pytest.mark.asyncio
async def test_scenario_ts_7_25_non_conformance_retest_initiation(db_session: AsyncSession) -> None:
    """TS-7.25: Retest initiation spawns child TestRecord with -R1 suffix linked to parent."""
    env = await provision_acceptance_env(db_session, "ts725")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    ds = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db_session, tenant_id=env["tenant_id"], execution_id=start_res.id
    )
    retest_res = await SubmissionService.initiate_retest(
        db=db_session,
        tenant_id=env["tenant_id"],
        datasheet_id=ds.datasheet_id,
        user_id=env["tech_user_id"],
        payload=RetestInitiationRequest(
            retest_type="FULL_TEST_REPEAT",
            reason_id=env["retest_reason_id"],
            justification="Machine vibration disrupted baseline load measurement",
        ),
    )
    assert retest_res.new_test_id_number.endswith("-R1")
    assert retest_res.original_test_record_id == env["test_record_id"]


@pytest.mark.asyncio
async def test_scenario_ts_7_26_and_7_27_equipment_and_calibration_lockout(
    db_session: AsyncSession,
) -> None:
    """TS-7.26 & TS-7.27: Equipment usage recording and calibration lockout with supervisor override."""
    env = await provision_acceptance_env(db_session, "ts726")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )

    # Valid equipment usage
    usage = await EquipmentService.record_equipment_usage(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=EquipmentUsageRecordRequest(instrument_id=env["instrument_id"]),
    )
    assert usage.instrument_id == env["instrument_id"]

    # Expired instrument with supervisor override
    exp_inst = Instrument(
        id=uuid.uuid4(),
        tenant_id=env["tenant_id"],
        laboratory_id=env["lab_id"],
        section_id=env["section_id"],
        instrument_id=f"EQ-EXP-{env['instrument_id'].hex[:6].upper()}",
        name="Expired Balance",
        serial_number=f"SN-EXP-{env['instrument_id'].hex[:6].upper()}",
        status="OUT_OF_SERVICE",
        current_calibration_due=date.today() - timedelta(days=10),
        is_active=True,
    )
    db_session.add(exp_inst)
    await db_session.flush()

    # Expired without override -> ValidationError
    cal = InstrumentCalibration(
        id=uuid.uuid4(),
        tenant_id=env["tenant_id"],
        instrument_id=exp_inst.id,
        certificate_number="CAL-EXP",
        calibration_date=date.today() - timedelta(days=120),
        due_date=date.today() - timedelta(days=30),
        calibrated_by_agency="External Metrology",
        status="EXPIRED",
    )
    db_session.add(cal)
    await db_session.flush()
    with pytest.raises(ValidationError):
        await EquipmentService.record_equipment_usage(
            db=db_session,
            tenant_id=env["tenant_id"],
            execution_id=start_res.id,
            user_id=env["tech_user_id"],
            payload=EquipmentUsageRecordRequest(instrument_id=exp_inst.id),
        )

    # Expired WITH supervisor override -> Success
    overridden = await EquipmentService.record_equipment_usage(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["sup_user_id"],
        payload=EquipmentUsageRecordRequest(
            instrument_id=exp_inst.id,
            override_applied=True,
            override_reason="Calibrated against tertiary working weight standard",
        ),
        is_supervisor=True,
    )
    assert overridden.override_applied is True


@pytest.mark.asyncio
async def test_scenario_ts_7_28_evidence_upload_sha256(db_session: AsyncSession) -> None:
    """TS-7.28: Test evidence attachment with magic bytes inspection and SHA-256 validation."""
    env = await provision_acceptance_env(db_session, "ts728")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    # Valid PNG magic bytes
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    att = await EquipmentService.upload_attachment(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        file_name="specimen_break.png",
        content_bytes=png_bytes,
        caption="Specimen fracture inspection",
        attachment_type="EVIDENCE_PHOTO",
    )
    assert att.mime_type == "image/png"
    assert len(att.sha256_hash) == 64


@pytest.mark.asyncio
async def test_scenario_ts_7_29_method_deviation_logging(db_session: AsyncSession) -> None:
    """TS-7.29: Method deviation logging and severity categorization (ISO 17025 Clause 7.10)."""
    env = await provision_acceptance_env(db_session, "ts729")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    dev = await EquipmentService.record_deviation(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=TestDeviationCreateRequest(
            deviation_type="PROCEDURAL",
            severity="MAJOR",
            description="Strain rate adjusted from 2 mm/min to 1.5 mm/min due to machine grip slippage",
            immediate_action_taken="Regripped specimen with serrated inserts",
        ),
    )
    assert dev.severity == "MAJOR"
    assert dev.deviation_type == "PROCEDURAL"


@pytest.mark.asyncio
async def test_scenario_ts_7_30_hardware_stream_ingestion(db_session: AsyncSession) -> None:
    """TS-7.30: Hardware stream parsing through device adapters (Serial Scale & TCP UTM)."""
    env = await provision_acceptance_env(db_session, "ts730")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    # Serial scale
    scale_stream = b"ST,GS,+00045.20g\r\n"
    scale_adapter = SerialScaleDeviceAdapter()
    scale_reading = scale_adapter.parse_payload(scale_stream)
    assert scale_reading["value"] == decimal.Decimal("45.20")
    assert scale_reading["unit"] == "g"

    # TCP UTM
    import json

    tcp_json = json.dumps({"load_kn": 125.80, "displacement_mm": 4.22})
    utm_adapter = TcpUtmDeviceAdapter()
    utm_reading = utm_adapter.parse_payload(tcp_json.encode("utf-8"))
    assert utm_reading["load_kn"] == decimal.Decimal("125.80")

    # Ingest into execution
    ingest = await EquipmentService.ingest_device_reading(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=DeviceReadingIngestRequest(
            adapter_type="TCP_UTM",
            raw_payload=tcp_json,
            target_parameter_id="max_load",
        ),
    )
    assert ingest.parsed_reading == decimal.Decimal("125.80")


@pytest.mark.asyncio
async def test_scenario_ts_7_31_rls_tenant_boundary_isolation(db_session: AsyncSession) -> None:
    """TS-7.31: PostgreSQL Row-Level Security (RLS) strictly isolates tenant execution records."""
    env_a = await provision_acceptance_env(db_session, "ts731a")
    env_b = await provision_acceptance_env(db_session, "ts731b")

    # Start execution in Tenant A
    start_a = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env_a["tenant_id"],
        user_id=env_a["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env_a["job_card_id"],
            test_record_id=env_a["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )

    # In Tenant B context, querying Tenant A's execution must yield NotFound / empty
    await set_tenant_context(db_session, env_b["tenant_id"])
    b_rows = (
        await db_session.execute(text(f"SELECT id FROM test_executions WHERE id = '{start_a.id}'"))
    ).fetchall()
    assert len(b_rows) == 0


@pytest.mark.asyncio
async def test_scenario_ts_7_32_automation_overdue_and_pause_monitoring(
    db_session: AsyncSession,
) -> None:
    """TS-7.32: Background task monitors pause duration and overdue tests, dispatching notifications."""
    env = await provision_acceptance_env(db_session, "ts732")
    start_res = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        user_id=env["tech_user_id"],
        payload=ExecutionStartPayload(
            job_card_id=env["job_card_id"],
            test_record_id=env["test_record_id"],
            verification=make_valid_verification_payload(),
        ),
    )
    # Pause execution
    await ExecutionService.pause_execution(
        db=db_session,
        tenant_id=env["tenant_id"],
        execution_id=start_res.id,
        user_id=env["tech_user_id"],
        payload=ExecutionPausePayload(
            reason_id=env["pause_reason_id"], remarks="Waiting for tooling"
        ),
    )

    # Set pause threshold low (e.g. 0 hours) to simulate limit breach
    await db_session.execute(
        text(
            f"UPDATE execution_settings SET max_pause_duration_hours = 0 "
            f"WHERE tenant_id = '{env['tenant_id']}'"
        )
    )
    await db_session.commit()

    # Run pause monitor
    alerts = await TestingAutomationService.scan_prolonged_paused_executions(
        session=db_session, tenant_id=env["tenant_id"]
    )
    assert alerts["breaches_flagged"] >= 1
