"""Part L7.4 Safe Formula Calculation Engine & Quality Validation Tests.

Test Matrix:
1. Pinned AST formula evaluation: arbitrary-precision calculation & immutable ledger persistence.
2. Missing required formula variable: error logged in CalculationRecord.
3. Mathematical domain/zero-division error: handled gracefully in calculation ledger.
4. Pre-submission validation succeeds: all mandatory fields present & in-range -> READY_TO_SUBMIT.
5. Pre-submission validation fails: missing mandatory parameter -> VALIDATION_FAILED.
6. Out-of-range action REQUIRE_REASON: blocks when reason missing, passes when reason provided.
7. Out-of-range action WARN and MANDATORY_APPROVAL policies verified.
8. Concurrency guard: locked datasheet blocks calculation and validation.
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
from app.core.exceptions import ConflictError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationFormula, CalculationRecord, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.calculation_schemas import CalculationTriggerRequest
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetRecord,
    TestExecution,
    ValidationPolicy,
)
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
async def calc_env(db_session: AsyncSession) -> dict[str, Any]:
    """Sets up a complete environment with Tenant, Laboratory, Users, Pinned Formula, Template, and Datasheet."""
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
    db_session.add(user)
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

    # Calculation Formula Master and Pinned Version
    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{s[:6].upper()}",
        name="Compressive Strength Evaluator",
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

    # Template with limits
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
        {
            "id": "ambient_temp",
            "label": "Ambient Temperature",
            "field_type": "DECIMAL",
            "required": False,
            "min_value": "15.0",
            "max_value": "35.0",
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

    # Test Record with pinned formula
    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )

    # Job Card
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

    # Default ValidationPolicy
    policy = ValidationPolicy(
        tenant_id=tenant.id,
        out_of_range_action="REQUIRE_REASON",
    )
    db_session.add(policy)
    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "template_id": template.id,
        "formula_id": formula.id,
        "formula_code": formula.code.lower(),
        "formula_version_id": formula_version.id,
        "datasheet_id": datasheet.id,
        "test_record_id": tr_id,
    }


@pytest.mark.asyncio
async def test_calculate_datasheet_success(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 1: Pinned formula AST evaluation computes exact decimal result and records immutable CalculationRecord."""
    # 1. Draft observations
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="22500.0", numeric_value=Decimal("22500.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    # 2. Trigger calculation
    calc_resp = await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=CalculationTriggerRequest(rounding_places=2),
    )

    assert calc_resp.status == "SUCCESS"
    assert len(calc_resp.results) == 1
    # (450 * 1000) / 22500 = 450000 / 22500 = 20.00
    assert calc_resp.results[0].calculated_value == Decimal("20.00")

    # 3. Verify CalculationRecord persisted
    stmt = select(CalculationRecord).where(CalculationRecord.id == calc_resp.calculation_record_id)
    rec = (await db_session.execute(stmt)).scalars().first()
    assert rec is not None
    assert rec.status == "SUCCESS"
    assert rec.rounding_places == 2

    # 4. Verify calculated field upserted into DatasheetFieldValue
    fv_stmt = select(DatasheetFieldValue).where(
        DatasheetFieldValue.datasheet_record_id == calc_env["datasheet_id"],
        DatasheetFieldValue.parameter_id == calc_env["formula_code"],
    )
    fv = (await db_session.execute(fv_stmt)).scalars().first()
    assert fv is not None
    assert fv.is_calculated is True
    assert fv.numeric_value == 20.0


@pytest.mark.asyncio
async def test_calculate_datasheet_missing_variable(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 2: Missing required formula variable records ERROR in CalculationRecord without crashing."""
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            # area_mm2 is omitted
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    calc_resp = await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert calc_resp.status == "ERROR"
    assert "Missing required variable" in str(calc_resp.error_message)


@pytest.mark.asyncio
async def test_calculate_datasheet_zero_division(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 3: Zero-division in formula expression records ERROR in CalculationRecord."""
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="0.0", numeric_value=Decimal("0.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    calc_resp = await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert calc_resp.status == "ERROR"
    assert "division by zero" in str(calc_resp.error_message).lower()


@pytest.mark.asyncio
async def test_validate_datasheet_passes_within_spec(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 4: Full pre-submission validation passes when required inputs are in-range and calculated."""
    # 1. Save valid inputs
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="22500.0", numeric_value=Decimal("22500.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    # 2. Run calculation
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    # 3. Validate
    val_resp = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert val_resp.is_valid is True
    assert val_resp.status == "READY_TO_SUBMIT"
    assert len(val_resp.blocking_errors) == 0


@pytest.mark.asyncio
async def test_validate_datasheet_fails_on_missing_required(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 5: Pre-submission validation fails when mandatory template parameters are unrecorded."""
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            # area_mm2 is missing
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    val_resp = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert val_resp.is_valid is False
    assert val_resp.status == "VALIDATION_FAILED"
    codes = [e.code for e in val_resp.blocking_errors]
    assert "MISSING_REQUIRED_FIELD" in codes


@pytest.mark.asyncio
async def test_out_of_range_action_require_reason(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 6: Out-of-range observation blocks submission if reason is missing, but passes once justified."""
    # 1. Save out-of-range value (ambient_temp min=15, max=35, input=42.0)
    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="22500.0", numeric_value=Decimal("22500.0")
            ),
            FieldValueInput(
                parameter_id="ambient_temp", text_value="42.0", numeric_value=Decimal("42.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )

    # Calculate
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    # Validate without justification reason -> fails
    val_resp = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert val_resp.is_valid is False
    codes = [e.code for e in val_resp.blocking_errors]
    assert "OUT_OF_RANGE_REASON_REQUIRED" in codes

    # Supply justification reason on the field
    await set_tenant_context(db_session, calc_env["tenant_id"])
    fv_stmt = select(DatasheetFieldValue).where(
        DatasheetFieldValue.datasheet_record_id == calc_env["datasheet_id"],
        DatasheetFieldValue.parameter_id == "ambient_temp",
    )
    fv = (await db_session.execute(fv_stmt)).scalars().first()
    assert fv is not None
    fv.out_of_range_reason = "Summer afternoon field test condition with solar gain"
    await db_session.commit()

    # Re-validate with justification reason -> passes!
    val_resp2 = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    assert val_resp2.is_valid is True
    assert val_resp2.status == "READY_TO_SUBMIT"


@pytest.mark.asyncio
async def test_out_of_range_action_warn_and_mandatory_approval(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 7: Validation applies configured WARN and MANDATORY_APPROVAL policies correctly."""
    # Configure policy as WARN
    await set_tenant_context(db_session, calc_env["tenant_id"])
    pol_stmt = select(ValidationPolicy).where(ValidationPolicy.tenant_id == calc_env["tenant_id"])
    policy = (await db_session.execute(pol_stmt)).scalars().first()
    assert policy is not None
    policy.out_of_range_action = "WARN"
    await db_session.commit()

    p = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="load_kn", text_value="450.0", numeric_value=Decimal("450.0")
            ),
            FieldValueInput(
                parameter_id="area_mm2", text_value="22500.0", numeric_value=Decimal("22500.0")
            ),
            FieldValueInput(
                parameter_id="ambient_temp", text_value="42.0", numeric_value=Decimal("42.0")
            ),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
        payload=p,
    )
    await CalculationService.calculate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )

    warn_resp = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )
    assert warn_resp.is_valid is True
    warning_codes = [w.code for w in warn_resp.warnings]
    assert "OUT_OF_RANGE_WARNING" in warning_codes

    # Switch policy to MANDATORY_APPROVAL
    await set_tenant_context(db_session, calc_env["tenant_id"])
    policy.out_of_range_action = "MANDATORY_APPROVAL"
    await db_session.commit()

    appr_resp = await CalculationService.validate_datasheet(
        db=db_session,
        tenant_id=calc_env["tenant_id"],
        datasheet_id=calc_env["datasheet_id"],
        user_id=calc_env["user_id"],
    )
    assert appr_resp.is_valid is True
    assert appr_resp.requires_supervisor_approval is True


@pytest.mark.asyncio
async def test_locked_datasheet_blocks_calculation_and_validation(
    db_session: AsyncSession,
    calc_env: dict[str, Any],
) -> None:
    """Test 8: Locked datasheet raises ConflictError if calculation or validation is attempted."""
    await set_tenant_context(db_session, calc_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, calc_env["datasheet_id"])
    assert ds is not None
    ds.is_locked = True
    await db_session.commit()

    with pytest.raises(ConflictError) as exc_calc:
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=calc_env["tenant_id"],
            datasheet_id=calc_env["datasheet_id"],
            user_id=calc_env["user_id"],
        )
    assert "locked" in str(exc_calc.value).lower()

    with pytest.raises(ConflictError) as exc_val:
        await CalculationService.validate_datasheet(
            db=db_session,
            tenant_id=calc_env["tenant_id"],
            datasheet_id=calc_env["datasheet_id"],
            user_id=calc_env["user_id"],
        )
    assert "locked" in str(exc_val.value).lower()
