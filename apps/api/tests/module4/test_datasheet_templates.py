"""Tests for Module 4 Part 4.7 - Test Parameters & Datasheet Builder.

Verifies:
1. 9 Supported field types and repeating observation tables.
2. Validation bounds, select options enforcement, and duplicate detection.
3. Linked calculation formula bindings and parameter mapping.
4. Immutability of published templates and revision versioning (v1 -> v2).
5. Platform template protection from tenant mutation.
6. Append-only configuration audit log recording.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.modules.catalogues.datasheet_schemas import (
    CalculationBindingSchema,
    CreateDatasheetTemplateRequest,
    DatasheetFieldType,
    DatasheetParameterSchema,
    UpdateDatasheetTemplateRequest,
)
from app.modules.catalogues.datasheet_service import DatasheetService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.formulas.lifecycle_service import FormulaLifecycleService
from app.modules.formulas.schemas import (
    CreateFormulaRequest,
    InputParameterSchema,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User, UserTenantMembership


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    from sqlalchemy import text

    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, false)"),
        {"tenant_id": str(tenant_id)},
    )


async def set_super_admin_context(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', false)"))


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


@pytest_asyncio.fixture
async def setup_lab_environment(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    unique_suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"DIAG_{unique_suffix}",
        name=f"Diagnostic Lab {unique_suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Datasheet Facility {unique_suffix}",
        legal_name=f"Datasheet Facility {unique_suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"datasheet_{unique_suffix}@lab.test",
        address_line1="123 Science Park",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-ds-{unique_suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"technician_{unique_suffix}@example.com",
        normalized_email=f"technician_{unique_suffix}@example.com",
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    membership = UserTenantMembership(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        user_id=user.id,
        status="ACTIVE",
    )
    db_session.add(membership)
    await db_session.flush()

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    return {"lab": lab, "tenant_id": tenant_id, "user": user, "membership": membership}


@pytest.mark.asyncio
async def test_all_nine_field_types_and_repeating_table(
    db_session: AsyncSession, setup_lab_environment
):
    """Verifies that templates support all standard field types and repeating observation tables."""
    env = setup_lab_environment
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    parameters = [
        DatasheetParameterSchema(
            id="specimen_id",
            label="Specimen Number",
            field_type=DatasheetFieldType.TEXT,
            is_required=True,
        ),
        DatasheetParameterSchema(
            id="curing_days",
            label="Curing Period",
            field_type=DatasheetFieldType.SELECT,
            options=["7 Days", "14 Days", "28 Days"],
            is_required=True,
        ),
        DatasheetParameterSchema(
            id="test_date",
            label="Date of Testing",
            field_type=DatasheetFieldType.DATE,
            is_required=True,
        ),
        DatasheetParameterSchema(
            id="test_time",
            label="Time of Testing",
            field_type=DatasheetFieldType.TIME,
            is_required=False,
        ),
        DatasheetParameterSchema(
            id="visual_defect",
            label="Visual Honeycombing Present",
            field_type=DatasheetFieldType.BOOLEAN,
            is_required=False,
        ),
        DatasheetParameterSchema(
            id="failure_photo",
            label="Specimen Fracture Photo",
            field_type=DatasheetFieldType.IMAGE,
            is_required=False,
        ),
        DatasheetParameterSchema(
            id="instrument_log",
            label="Machine Load Raw Data Export",
            field_type=DatasheetFieldType.FILE,
            is_required=False,
        ),
        DatasheetParameterSchema(
            id="observations_grid",
            label="Cube Specimen Measurements",
            field_type=DatasheetFieldType.TABLE,
            repeat_count=3,
            table_columns=[
                {"id": "length_mm", "label": "Length (mm)", "type": "NUMERIC"},
                {"id": "width_mm", "label": "Width (mm)", "type": "NUMERIC"},
                {"id": "max_load_kn", "label": "Maximum Load (kN)", "type": "NUMERIC"},
            ],
            is_required=True,
        ),
        DatasheetParameterSchema(
            id="compressive_strength",
            label="Average Compressive Strength",
            field_type=DatasheetFieldType.CALCULATED,
            unit_symbol="MPa",
            is_required=False,
        ),
    ]

    req = CreateDatasheetTemplateRequest(
        code=f"DS_CONC_{uuid.uuid4().hex[:6]}",
        name="Concrete Cube Compressive Strength Datasheet",
        parameters=parameters,
    )

    created = await DatasheetService.create_template(db_session, req, tenant_id=tenant_id)
    assert created.id is not None
    assert created.code == req.code
    assert created.version == 1
    assert created.is_published is False
    assert len(created.parameters) == 9

    # Verify audit log was recorded
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "DATASHEET_TEMPLATE",
        ConfigurationAuditLog.entity_id == created.id,
        ConfigurationAuditLog.action == "CREATE",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None
    assert audit.tenant_id == tenant_id


@pytest.mark.asyncio
async def test_datasheet_parameter_validation_invariants(
    db_session: AsyncSession, setup_lab_environment
):
    """Enforces parameter validation: bounds check, select options, duplicate keys."""
    env = setup_lab_environment
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # 1. min_value > max_value raises ValidationError
    with pytest.raises(ValidationError, match="minimum boundary .* cannot exceed maximum"):
        DatasheetService._validate_parameters(
            [
                DatasheetParameterSchema(
                    id="load_kn",
                    label="Maximum Load",
                    field_type=DatasheetFieldType.NUMERIC,
                    min_value=500.0,
                    max_value=100.0,
                )
            ]
        )

    # 2. SELECT type with no options raises ValidationError
    with pytest.raises(ValidationError, match="must provide dropdown options"):
        DatasheetService._validate_parameters(
            [
                DatasheetParameterSchema(
                    id="category",
                    label="Sample Category",
                    field_type=DatasheetFieldType.SELECT,
                    options=[],
                )
            ]
        )

    # 3. Duplicate parameter IDs raise ValidationError
    with pytest.raises(ValidationError, match="Duplicate parameter ID"):
        DatasheetService._validate_parameters(
            [
                DatasheetParameterSchema(
                    id="sample_weight", label="Weight 1", field_type=DatasheetFieldType.NUMERIC
                ),
                DatasheetParameterSchema(
                    id="sample_weight", label="Weight 2", field_type=DatasheetFieldType.NUMERIC
                ),
            ]
        )


@pytest.mark.asyncio
async def test_linked_calculation_formula_binding(db_session: AsyncSession, setup_lab_environment):
    """Verifies binding calculation formula to datasheet template."""
    env = setup_lab_environment
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # Create a formula
    formula = await FormulaLifecycleService.create_formula(
        db_session,
        CreateFormulaRequest(
            name="Compressive Stress Calculation",
            code=f"F_STRESS_{uuid.uuid4().hex[:6]}",
            expression="(load_kn * 1000) / (width_mm * length_mm)",
            rounding_places=2,
            input_parameters=[
                InputParameterSchema(name="load_kn"),
                InputParameterSchema(name="width_mm"),
                InputParameterSchema(name="length_mm"),
            ],
        ),
        tenant_id=tenant_id,
    )

    parameters = [
        DatasheetParameterSchema(
            id="param_load", label="Load (kN)", field_type=DatasheetFieldType.NUMERIC
        ),
        DatasheetParameterSchema(
            id="param_width", label="Width (mm)", field_type=DatasheetFieldType.NUMERIC
        ),
        DatasheetParameterSchema(
            id="param_length", label="Length (mm)", field_type=DatasheetFieldType.NUMERIC
        ),
        DatasheetParameterSchema(
            id="param_strength", label="Strength (MPa)", field_type=DatasheetFieldType.CALCULATED
        ),
    ]

    # Valid binding
    valid_bindings = CalculationBindingSchema(
        formula_id=formula.id,
        parameter_mappings={
            "load_kn": "param_load",
            "width_mm": "param_width",
            "length_mm": "param_length",
        },
        output_parameter_id="param_strength",
    )

    template = await DatasheetService.create_template(
        db_session,
        CreateDatasheetTemplateRequest(
            code=f"DS_BIND_{uuid.uuid4().hex[:6]}",
            name="Cube Stress Template",
            parameters=parameters,
            calculation_bindings=valid_bindings,
        ),
        tenant_id=tenant_id,
    )
    assert template.calculation_bindings is not None
    assert template.calculation_bindings["output_parameter_id"] == "param_strength"

    # Invalid binding: mapping to non-existent parameter
    invalid_bindings = CalculationBindingSchema(
        formula_id=formula.id,
        parameter_mappings={"load_kn": "non_existent_param"},
    )
    with pytest.raises(ValidationError, match="non-existent datasheet parameter ID"):
        await DatasheetService._validate_bindings(
            db_session, invalid_bindings, parameters, tenant_id=tenant_id
        )


@pytest.mark.asyncio
async def test_published_template_immutability_and_version_bump(
    db_session: AsyncSession, setup_lab_environment
):
    """Verifies that published templates are immutable and versioning creates v2."""
    env = setup_lab_environment
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    params = [
        DatasheetParameterSchema(
            id="depth", label="Depth (mm)", field_type=DatasheetFieldType.NUMERIC
        ),
    ]

    template = await DatasheetService.create_template(
        db_session,
        CreateDatasheetTemplateRequest(
            code=f"DS_VER_{uuid.uuid4().hex[:6]}",
            name="Version Test Template",
            parameters=params,
        ),
        tenant_id=tenant_id,
    )
    assert template.version == 1

    # Publish template
    published = await DatasheetService.publish_template(
        db_session, template.id, tenant_id=tenant_id
    )
    assert published.is_published is True

    # Mutating published template must raise ConflictError
    with pytest.raises(ConflictError, match="Published datasheet templates are immutable"):
        await DatasheetService.update_template(
            db_session,
            published.id,
            UpdateDatasheetTemplateRequest(name="Mutated Template Name"),
            tenant_id=tenant_id,
        )

    # Deleting published template must raise ConflictError
    with pytest.raises(ConflictError, match="Published datasheet templates are immutable"):
        await DatasheetService.delete_template(db_session, published.id, tenant_id=tenant_id)

    # Creating a new version revision creates version 2
    updated_params = [
        DatasheetParameterSchema(
            id="depth", label="Depth (mm)", field_type=DatasheetFieldType.NUMERIC
        ),
        DatasheetParameterSchema(
            id="width", label="Width (mm)", field_type=DatasheetFieldType.NUMERIC
        ),
    ]
    v2 = await DatasheetService.create_new_version(
        db_session,
        published.id,
        CreateDatasheetTemplateRequest(
            code=published.code,
            name="Version Test Template v2",
            parameters=updated_params,
        ),
        tenant_id=tenant_id,
    )
    assert v2.version == 2
    assert v2.is_published is False
    assert len(v2.parameters) == 2


@pytest.mark.asyncio
async def test_platform_master_template_protection(db_session: AsyncSession, setup_lab_environment):
    """Verifies that platform master templates cannot be modified or deleted by tenant laboratories."""
    env = setup_lab_environment
    tenant_id = env["tenant_id"]

    # Switch to super admin context to create platform master template
    await set_super_admin_context(db_session)
    platform_template = await DatasheetService.create_template(
        db_session,
        CreateDatasheetTemplateRequest(
            code=f"PLAT_DS_{uuid.uuid4().hex[:6]}",
            name="Standard Platform Datasheet",
            parameters=[
                DatasheetParameterSchema(
                    id="weight", label="Weight", field_type=DatasheetFieldType.NUMERIC
                )
            ],
        ),
        tenant_id=None,
    )
    # Switch to tenant context for tenant test
    await set_tenant_context(db_session, tenant_id)

    # Tenant lab attempting to update platform template gets ForbiddenError
    with pytest.raises(
        ForbiddenError,
        match="Platform master templates can only be modified by Super Administrators",
    ):
        await DatasheetService.update_template(
            db_session,
            platform_template.id,
            UpdateDatasheetTemplateRequest(name="Lab Modified Name"),
            tenant_id=tenant_id,
        )

    # Tenant lab attempting to delete platform template gets ForbiddenError
    with pytest.raises(
        ForbiddenError,
        match="Platform master templates can only be modified by Super Administrators",
    ):
        await DatasheetService.delete_template(
            db_session,
            platform_template.id,
            tenant_id=tenant_id,
        )
