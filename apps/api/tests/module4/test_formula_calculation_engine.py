"""Part 4.6 Formula & Calculation Engine Integration and Security Tests.

Proves:
1. AST injection fuzzing protection (zero arbitrary python execution, zero getattr/import bypass).
2. Pure arbitrary-precision Decimal arithmetic (zero float drift, deterministic rounding).
3. Segregation of duties: author cannot approve or publish their own formula version.
4. Published version immutability and calculation ledger recording (ISO 17025 compliance).
5. Dimensional parameter validation and conversion compatibility.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.units_service import MeasurementUnitService
from app.modules.formulas.evaluator import evaluate_formula
from app.modules.formulas.exceptions import FormulaEngineError
from app.modules.formulas.lifecycle_service import FormulaLifecycleService
from app.modules.formulas.models import CalculationRecord, FormulaApproval
from app.modules.formulas.parser import validate_and_parse_ast
from app.modules.formulas.schemas import (
    CreateFormulaRequest,
    InputParameterSchema,
    UpdateFormulaDraftRequest,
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


@pytest.fixture
async def lab_fixture(db_session: AsyncSession) -> dict:
    """Creates a laboratory, tenant, and two distinct users for segregation of duties tests."""
    await set_super_admin_context(db_session)

    type_res = await db_session.execute(select(LaboratoryType).limit(1))
    lab_type = type_res.scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            id=uuid.uuid4(),
            code=f"TYPE_{uuid.uuid4().hex[:6]}",
            name="Testing Facility",
        )
        db_session.add(lab_type)
        await db_session.flush()

    lab_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    lab = Laboratory(
        id=lab_id,
        name="Formula Testing Lab",
        legal_name="Formula Testing Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"formula_{uuid.uuid4().hex[:6]}@lab.test",
        address_line1="123 Science Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab_id,
        slug=f"tenant-formula-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    # Author User
    author_id = uuid.uuid4()
    author_email = f"author_{uuid.uuid4().hex[:6]}@lab.test"
    author_user = User(
        id=author_id,
        email=author_email,
        normalized_email=author_email.lower().strip(),
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(author_user)

    # Approver User (Segregation of Duties)
    approver_id = uuid.uuid4()
    approver_email = f"approver_{uuid.uuid4().hex[:6]}@lab.test"
    approver_user = User(
        id=approver_id,
        email=approver_email,
        normalized_email=approver_email.lower().strip(),
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(approver_user)
    await db_session.flush()
    await db_session.commit()

    return {
        "tenant_id": tenant_id,
        "lab_id": lab_id,
        "author_id": author_id,
        "approver_id": approver_id,
    }


def test_ast_injection_fuzzing_blocked() -> None:
    """Verifies that malicious Python code injection expressions are completely rejected."""
    malicious_payloads = [
        "__import__('os').system('dir')",
        "__import__('sys').exit(1)",
        "open('secrets.txt', 'r')",
        "eval('1 + 1')",
        "exec('x = 1')",
        "(lambda: 42)()",
        "[c for c in ().__class__.__base__.__subclasses__()]",
        "str.__class__.__mro__[1].__subclasses__()",
        "load.__class__.__bases__[0]",
        "getattr(load, '__doc__')",
        "hasattr(load, '__dict__')",
        "import math",
        "from math import sqrt",
        "while True: pass",
        "def exploit(): return 1",
    ]

    for payload in malicious_payloads:
        with pytest.raises(FormulaEngineError):
            validate_and_parse_ast(payload)


def test_arbitrary_precision_decimal_rounding() -> None:
    """Verifies arbitrary-precision Decimal arithmetic and zero float drift."""
    # Classical float drift test: 0.1 + 0.2 in float is 0.30000000000000004
    expr1 = "a + b"
    res1 = evaluate_formula(expr1, {"a": "0.1", "b": "0.2"}, rounding_places=4)
    assert res1 == Decimal("0.3000")

    # Concrete compressive strength test formula: (load_kn * 1000) / (length_mm * width_mm)
    expr2 = "(load_kn * 1000) / (length_mm * width_mm)"
    inputs = {
        "load_kn": Decimal("675.50"),
        "length_mm": Decimal("150.00"),
        "width_mm": Decimal("150.00"),
    }
    # 675500 / 22500 = 30.022222222... -> rounded to 2 places = 30.02
    res2 = evaluate_formula(expr2, inputs, rounding_places=2)
    assert res2 == Decimal("30.02")


@pytest.mark.asyncio
async def test_segregation_of_duties_author_cannot_approve(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies segregation of duties: author cannot approve/publish their own formula version."""
    author_id = lab_fixture["author_id"]
    approver_id = lab_fixture["approver_id"]

    await set_super_admin_context(db_session)

    code = f"FORM_FLEX_{uuid.uuid4().hex[:6].upper()}"
    create_req = CreateFormulaRequest(
        code=code,
        name="Flexural Strength of Concrete Beams",
        expression="(P * L) / (b * (d ** 2))",
        input_parameters=[
            InputParameterSchema(
                name="P", symbol="P", unit_symbol="N", data_type="NUMERIC", required=True
            ),
            InputParameterSchema(
                name="L", symbol="L", unit_symbol="mm", data_type="NUMERIC", required=True
            ),
            InputParameterSchema(
                name="b", symbol="b", unit_symbol="mm", data_type="NUMERIC", required=True
            ),
            InputParameterSchema(
                name="d", symbol="d", unit_symbol="mm", data_type="NUMERIC", required=True
            ),
        ],
        rounding_places=2,
    )

    formula = await FormulaLifecycleService.create_formula(
        db=db_session,
        payload=create_req,
        tenant_id=None,
        user_id=author_id,
    )
    await db_session.commit()

    version_id = formula.versions[0].id

    # 1. Author attempts to publish own version -> MUST be rejected
    await set_super_admin_context(db_session)
    with pytest.raises(ForbiddenError) as exc_info:
        await FormulaLifecycleService.publish_version(
            db=db_session,
            formula_id=formula.id,
            version_id=version_id,
            user_id=author_id,
            change_summary="Author self-approval attempt",
            tenant_id=None,
        )
    assert "Segregation of duties violation" in str(exc_info.value)

    # 2. Independent Technical Reviewer / Approver publishes -> MUST succeed
    await set_super_admin_context(db_session)
    published = await FormulaLifecycleService.publish_version(
        db=db_session,
        formula_id=formula.id,
        version_id=version_id,
        user_id=approver_id,
        change_summary="Approved by Technical Reviewer",
        tenant_id=None,
    )
    await db_session.commit()

    assert published.current_version_id == version_id
    assert published.versions[0].status == "PUBLISHED"
    assert published.versions[0].is_locked is True

    # Verify FormulaApproval audit records
    await set_super_admin_context(db_session)
    approvals_stmt = (
        select(FormulaApproval)
        .where(FormulaApproval.formula_version_id == version_id)
        .order_by(FormulaApproval.action_timestamp.asc())
    )
    approvals = (await db_session.execute(approvals_stmt)).scalars().all()
    assert len(approvals) == 2
    assert approvals[0].stage == "SUBMITTED"
    assert approvals[0].action_by_user_id == author_id
    assert approvals[1].stage == "PUBLISHED"
    assert approvals[1].action_by_user_id == approver_id


@pytest.mark.asyncio
async def test_published_version_immutability_and_calculation_recording(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies that published versions cannot be updated and calculation snapshots are recorded."""
    tenant_id = lab_fixture["tenant_id"]
    author_id = lab_fixture["author_id"]
    approver_id = lab_fixture["approver_id"]

    await set_super_admin_context(db_session)
    code = f"FORM_MOIST_{uuid.uuid4().hex[:6].upper()}"
    formula = await FormulaLifecycleService.create_formula(
        db=db_session,
        payload=CreateFormulaRequest(
            code=code,
            name="Soil Moisture Content",
            expression="((w2 - w3) / (w3 - w1)) * 100",
            input_parameters=[
                InputParameterSchema(
                    name="w1", symbol="W1", unit_symbol="g", data_type="NUMERIC", required=True
                ),
                InputParameterSchema(
                    name="w2", symbol="W2", unit_symbol="g", data_type="NUMERIC", required=True
                ),
                InputParameterSchema(
                    name="w3", symbol="W3", unit_symbol="g", data_type="NUMERIC", required=True
                ),
            ],
            rounding_places=2,
        ),
        tenant_id=None,
        user_id=author_id,
    )
    version_id = formula.versions[0].id
    await db_session.commit()

    # Publish version
    await set_super_admin_context(db_session)
    await FormulaLifecycleService.publish_version(
        db=db_session,
        formula_id=formula.id,
        version_id=version_id,
        user_id=approver_id,
        tenant_id=None,
    )
    await db_session.commit()

    # 1. Attempt to update locked version -> MUST be rejected
    await set_super_admin_context(db_session)
    with pytest.raises(ConflictError) as exc_info:
        await FormulaLifecycleService.update_draft_version(
            db=db_session,
            formula_id=formula.id,
            version_id=version_id,
            payload=UpdateFormulaDraftRequest(expression="((w2 - w3) / (w3 - w1)) * 105"),
            tenant_id=None,
        )
    assert "Published formula versions are locked and immutable" in str(exc_info.value)

    # 2. Record immutable calculation snapshot
    await set_tenant_context(db_session, tenant_id)
    calc_record = await FormulaLifecycleService.record_calculation(
        db=db_session,
        tenant_id=tenant_id,
        formula_version_id=version_id,
        inputs={"w1": 15.20, "w2": 45.80, "w3": 41.50},
        outputs={"moisture_content_percent": Decimal("16.35")},
        calculated_by_user_id=author_id,
    )
    await db_session.commit()

    assert calc_record.id is not None
    assert calc_record.formula_version_id == version_id

    # Query back calculation record under tenant context
    await set_tenant_context(db_session, tenant_id)
    rec_stmt = select(CalculationRecord).where(CalculationRecord.id == calc_record.id)
    fetched_rec = (await db_session.execute(rec_stmt)).scalar_one_or_none()
    assert fetched_rec is not None
    assert fetched_rec.inputs["w1"] == 15.20
    assert fetched_rec.outputs["moisture_content_percent"] == "16.35"


@pytest.mark.asyncio
async def test_dimensional_parameter_validation_and_conversion(
    db_session: AsyncSession,
) -> None:
    """Verifies that unit conversions enforce strict physical dimension compatibility."""
    await set_super_admin_context(db_session)

    # Query kN and N (FORCE)
    unit_kn = await MeasurementUnitService.get_unit_by_symbol(db_session, "kN")
    unit_n = await MeasurementUnitService.get_unit_by_symbol(db_session, "N")
    # Query mm and m (LENGTH)
    unit_mm = await MeasurementUnitService.get_unit_by_symbol(db_session, "mm")

    assert unit_kn is not None
    assert unit_n is not None
    assert unit_mm is not None

    # Compatible conversion: 50 kN to N = 50000 N
    conv = MeasurementUnitService.calculate_conversion(
        from_unit=unit_kn,
        to_unit=unit_n,
        value=Decimal("50.00"),
    )
    assert conv.converted_value == Decimal("50000.00")
    assert conv.is_dimensionally_compatible is True

    # Incompatible conversion: kN (FORCE) to mm (LENGTH) -> MUST be rejected
    with pytest.raises(ValidationError) as exc_info:
        MeasurementUnitService.calculate_conversion(
            from_unit=unit_kn,
            to_unit=unit_mm,
            value=Decimal("50.00"),
        )
    assert "Incompatible dimensions" in str(exc_info.value)
