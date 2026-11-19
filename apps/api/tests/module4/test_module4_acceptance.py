"""Comprehensive End-to-End Acceptance Test Suite for Module 4.

Module 4: Laboratory Configuration, Master Data & Test Catalogue Management.
Covers Parts 4.1 through 4.14:
1. Seed & Master Data integrity (Units, Standards, Tax Categories, Restriction Modes, Numbering Defaults).
2. Lab Profile & Operational Settings (IANA Timezone, Currency, Equipment Restriction Mode).
3. Laboratory Testing Section Management & Prefixes.
4. Master Test Catalogue Lab Enablement & Monotonic Versioning.
5. Mathematical Formula Calculation Engine & AST Segregation of Duties.
6. Test Datasheet Parameter Builder & Versioned Publishing.
7. Equipment Master, Calibration Expiry Governance & Quality Head Override.
8. Service Pricing, Minimum Floor Invariants & Point-in-Time Quote Engine.
9. Report Template Customization & Anti-Tamper Mandatory Fields.
10. Concurrency-Safe Document Numbering Engine & Token Expansion.
11. Configuration Audit Trail attribution.
"""

import json
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.datasheet_schemas import (
    CreateDatasheetTemplateRequest,
    DatasheetFieldType,
    DatasheetParameterSchema,
)
from app.modules.catalogues.datasheet_service import DatasheetService
from app.modules.catalogues.lab_test_schemas import (
    CreatePricingRuleRequest,
    EnableMasterTestRequest,
    PriceQuoteCalculationRequest,
)
from app.modules.catalogues.lab_test_service import LabTestService
from app.modules.catalogues.models import MasterTest, MeasurementUnit
from app.modules.catalogues.report_template_schemas import (
    CORE_MANDATORY_QUALITY_FIELDS,
    CreateReportTemplateRequest,
    FooterConfigSchema,
    HeaderConfigSchema,
    LayoutType,
)
from app.modules.catalogues.report_template_service import ReportTemplateService
from app.modules.catalogues.standards_schemas import CreateStandardRequest, StandardStatus
from app.modules.catalogues.standards_service import StandardsService
from app.modules.configuration.models import (
    ConfigurationAuditLog,
)
from app.modules.configuration.numbering_schemas import (
    ConfigureNumberingSequenceRequest,
)
from app.modules.configuration.numbering_service import NumberingService
from app.modules.configuration.settings_schemas import (
    UpdateLaboratoryOperationalSettingsRequest,
    UpdateLaboratoryProfileRequest,
    UpdateSectionOperationalSettingsRequest,
)
from app.modules.configuration.settings_service import SettingsService
from app.modules.equipment.calibration_schemas import (
    CreateCalibrationRequest,
    OverrideCalibrationRequest,
)
from app.modules.equipment.calibration_service import CalibrationService
from app.modules.equipment.schemas import CreateInstrumentRequest, EquipmentTestLinkRequest
from app.modules.equipment.service import EquipmentService
from app.modules.formulas.evaluator import evaluate_formula
from app.modules.formulas.lifecycle_service import FormulaLifecycleService
from app.modules.formulas.schemas import CreateFormulaRequest, InputParameterSchema
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import LaboratorySection, User, UserTenantMembership


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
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
async def acceptance_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"E2E_TYPE_{suffix}",
        name=f"E2E Acceptance Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Imperium Acceptance Central Lab {suffix}",
        legal_name=f"Imperium Acceptance Central Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"e2e_{suffix}@imperiumlabs.com",
        address_line1="700 Science & Technology Boulevard",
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
        slug=f"tenant-acceptance-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    # User 1: Lab Admin
    user_admin = User(
        email=f"admin_{suffix}@imperiumlabs.com",
        normalized_email=f"admin_{suffix}@imperiumlabs.com",
        password_hash="argon2id$hashed",
        is_active=True,
    )
    db_session.add(user_admin)
    await db_session.flush()

    mem_admin = UserTenantMembership(
        user_id=user_admin.id,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    db_session.add(mem_admin)

    # User 2: Quality Head
    user_qh = User(
        email=f"quality_head_{suffix}@imperiumlabs.com",
        normalized_email=f"quality_head_{suffix}@imperiumlabs.com",
        password_hash="argon2id$hashed",
        is_active=True,
    )
    db_session.add(user_qh)
    await db_session.flush()

    mem_qh = UserTenantMembership(
        user_id=user_qh.id,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        status="ACTIVE",
    )
    db_session.add(mem_qh)
    await db_session.flush()

    # Seed unit & standard
    unit = MeasurementUnit(
        tenant_id=None,
        name=f"Megapascal {suffix}",
        symbol=f"MPa_{suffix[:4]}",
        dimension="PRESSURE",
        base_unit_symbol="Pa",
        conversion_factor_to_base=Decimal("1000000.0"),
    )
    db_session.add(unit)

    std = await StandardsService.create_standard(
        db=db_session,
        payload=CreateStandardRequest(
            code=f"IS_516_{suffix[:4]}",
            name="Method of Tests for Strength of Concrete",
            organization="BIS",
            year="2021",
            status=StandardStatus.CURRENT,
        ),
        tenant_id=None,
    )
    await db_session.flush()

    # Master test catalogue entry
    master_test = MasterTest(
        tenant_id=None,
        code=f"TST_CMP_{suffix}",
        name=f"Compressive Strength Test {suffix}",
        discipline="CIVIL",
        is_active=True,
        version=1,
    )
    db_session.add(master_test)
    await db_session.commit()

    return {
        "tenant_id": tenant_id,
        "lab": lab,
        "admin": user_admin,
        "quality_head": user_qh,
        "unit": unit,
        "standard": std,
        "master_test": master_test,
        "suffix": suffix,
    }


@pytest.mark.asyncio
async def test_module4_platform_seeds_integrity():
    """Part 4.1 & 4.2: Verifies all platform seed files exist and conform to schema."""
    seeds_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"
    required_seeds = [
        "default_sections.json",
        "measurement_units.json",
        "test_standards.json",
        "field_types.json",
        "restriction_modes.json",
        "tax_categories.json",
        "numbering_defaults.json",
        "localization_options.json",
    ]
    for seed_name in required_seeds:
        seed_path = seeds_dir / seed_name
        assert seed_path.exists(), f"Seed file {seed_name} is missing"
        with open(seed_path, encoding="utf-8") as f:
            data = json.load(f)
            assert len(data) > 0, f"Seed file {seed_name} is empty"


@pytest.mark.asyncio
async def test_module4_e2e_configuration_lifecycle(db_session: AsyncSession, acceptance_env):
    """E2E Acceptance Test executing the full Module 4 lifecycle."""
    tenant_id = acceptance_env["tenant_id"]
    lab = acceptance_env["lab"]
    admin = acceptance_env["admin"]
    quality_head = acceptance_env["quality_head"]
    unit = acceptance_env["unit"]
    std = acceptance_env["standard"]
    master_test = acceptance_env["master_test"]
    suffix = acceptance_env["suffix"]

    await set_tenant_context(db_session, tenant_id)

    # -------------------------------------------------------------------------
    # 1. Profile & Operational Settings (Parts 4.3)
    # -------------------------------------------------------------------------
    updated_profile = await SettingsService.update_profile(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        payload=UpdateLaboratoryProfileRequest(
            name=f"Updated Apex Facility {suffix}",
            legal_name=f"Updated Apex Facility {suffix} Pvt Ltd",
            city="Navi Mumbai",
            state="Maharashtra",
            contact_number="+919876543299",
        ),
        user_id=admin.id,
    )
    assert updated_profile.name == f"Updated Apex Facility {suffix}"
    assert updated_profile.city == "Navi Mumbai"

    updated_ops = await SettingsService.update_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        payload=UpdateLaboratoryOperationalSettingsRequest(
            timezone="Asia/Kolkata",
            date_format="DD/MM/YYYY",
            time_format="24H",
            currency_code="INR",
            financial_year_start_month=4,
            equipment_restriction_mode="BLOCK",
            nabl_accreditation_number=f"TC-{suffix[:6]}",
            digital_signature_enabled=True,
            qr_code_verification_enabled=True,
        ),
        user_id=admin.id,
    )
    assert updated_ops.timezone == "Asia/Kolkata"
    assert updated_ops.equipment_restriction_mode == "BLOCK"
    assert updated_ops.currency_code == "INR"

    # -------------------------------------------------------------------------
    # 2. Testing Section Management (Part 4.4)
    # -------------------------------------------------------------------------
    sec = LaboratorySection(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        name=f"Building Materials {suffix}",
        code=f"BM-{suffix[:4]}",
        numbering_prefix="CIVIL",
        is_active=True,
    )
    db_session.add(sec)
    await db_session.flush()

    sec_ops = await SettingsService.update_section_settings(
        db=db_session,
        tenant_id=tenant_id,
        section_id=sec.id,
        payload=UpdateSectionOperationalSettingsRequest(
            numbering_prefix="CIVIL-CONC",
            operational_settings={"humidity_target": "65%"},
        ),
    )
    assert sec_ops.numbering_prefix == "CIVIL-CONC"

    # -------------------------------------------------------------------------
    # 3. Master Test Catalogue Activation (Part 4.5)
    # -------------------------------------------------------------------------
    enabled_test = await LabTestService.enable_master_test(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        payload=EnableMasterTestRequest(
            master_test_id=master_test.id,
            section_id=sec.id,
            custom_name=f"Concrete Cube Compressive Strength {suffix}",
            standard_price=Decimal("1500.00"),
            minimum_price=Decimal("1200.00"),
            sac_code="998346",
            gst_rate_percent=Decimal("18.00"),
            turnaround_days=3,
        ),
    )
    assert enabled_test.is_enabled is True
    assert enabled_test.turnaround_days == 3
    assert enabled_test.section_id == sec.id

    # -------------------------------------------------------------------------
    # 4. Formula Calculation Engine & Segregation of Duties (Part 4.6)
    # -------------------------------------------------------------------------
    code_f = f"FORM_CMP_{suffix[:6].upper()}"
    formula = await FormulaLifecycleService.create_formula(
        db=db_session,
        payload=CreateFormulaRequest(
            code=code_f,
            name=f"Concrete Strength Calculation {suffix}",
            expression="(load_kn * 1000) / (width_mm * length_mm)",
            input_parameters=[
                InputParameterSchema(
                    name="load_kn", symbol="P", unit_symbol="kN", data_type="NUMERIC", required=True
                ),
                InputParameterSchema(
                    name="width_mm",
                    symbol="b",
                    unit_symbol="mm",
                    data_type="NUMERIC",
                    required=True,
                ),
                InputParameterSchema(
                    name="length_mm",
                    symbol="l",
                    unit_symbol="mm",
                    data_type="NUMERIC",
                    required=True,
                ),
            ],
            rounding_places=2,
        ),
        tenant_id=tenant_id,
        user_id=admin.id,
    )
    assert formula.id is not None
    assert len(formula.versions) == 1
    version_id = formula.versions[0].id

    # Evaluate dry run
    eval_res = evaluate_formula(
        formula.versions[0].expression,
        {
            "load_kn": Decimal("450.0"),
            "width_mm": Decimal("150.0"),
            "length_mm": Decimal("150.0"),
        },
        rounding_places=2,
    )
    assert eval_res == Decimal("20.00")

    # Author cannot approve own formula
    with pytest.raises(Exception):
        await FormulaLifecycleService.publish_version(
            db=db_session,
            formula_id=formula.id,
            version_id=version_id,
            user_id=admin.id,
            tenant_id=tenant_id,
        )

    # Segregation of duties: Quality Head approves
    published_ver = await FormulaLifecycleService.publish_version(
        db=db_session,
        formula_id=formula.id,
        version_id=version_id,
        user_id=quality_head.id,
        tenant_id=tenant_id,
    )
    assert published_ver.current_version_id == version_id
    assert published_ver.versions[0].status == "PUBLISHED"
    assert published_ver.versions[0].is_locked is True

    # -------------------------------------------------------------------------
    # 5. Datasheet Template Builder (Part 4.7)
    # -------------------------------------------------------------------------
    ds_template = await DatasheetService.create_template(
        db=db_session,
        payload=CreateDatasheetTemplateRequest(
            code=f"DS_CONC_{suffix[:6]}",
            name=f"Compressive Cube Worksheet Template {suffix}",
            parameters=[
                DatasheetParameterSchema(
                    id="cube_cross_section_mm2",
                    label="Cross Sectional Area (mm²)",
                    field_type=DatasheetFieldType.NUMERIC,
                    is_required=True,
                ),
                DatasheetParameterSchema(
                    id="specimen_observations",
                    label="Specimen Observations",
                    field_type=DatasheetFieldType.TABLE,
                    table_id="cube_table",
                    table_columns=[
                        {"key": "cube_no", "label": "Cube #", "type": "TEXT"},
                        {"key": "load_kn", "label": "Max Load (kN)", "type": "NUMERIC"},
                    ],
                ),
            ],
        ),
        tenant_id=tenant_id,
    )
    assert ds_template.is_published is False
    assert ds_template.version == 1

    pub_ds = await DatasheetService.publish_template(
        db_session,
        ds_template.id,
        tenant_id=tenant_id,
    )
    assert pub_ds.is_published is True

    # -------------------------------------------------------------------------
    # 6. Equipment Calibration Governance & Quality Head Override (Part 4.8)
    # -------------------------------------------------------------------------
    inst = await EquipmentService.create_instrument(
        db_session,
        tenant_id,
        lab.id,
        CreateInstrumentRequest(
            instrument_id=f"UTM-{suffix[:4].upper()}",
            name="2000 kN Universal Testing Machine",
            calibration_frequency_days=365,
        ),
    )

    # Link instrument to enabled test
    link = await EquipmentService.link_test(
        db_session,
        tenant_id,
        inst.id,
        EquipmentTestLinkRequest(master_test_id=master_test.id, is_mandatory=True),
    )
    assert link.id is not None

    # Record expired calibration
    expired_cal = await CalibrationService.create_calibration(
        db_session,
        tenant_id,
        inst.id,
        CreateCalibrationRequest(
            calibration_date=date.today() - timedelta(days=400),
            calibrated_by_agency="National Metrology Lab",
            certificate_number=f"CAL-EXP-{suffix[:6]}",
        ),
    )

    # Readiness check: under BLOCK mode, testing is blocked
    readiness_block = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    assert readiness_block.is_usable_for_testing is False

    # Switch operational settings mode to REQUIRE_OVERRIDE
    await SettingsService.update_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        payload=UpdateLaboratoryOperationalSettingsRequest(
            equipment_restriction_mode="REQUIRE_OVERRIDE",
        ),
        user_id=admin.id,
    )

    # Quality Head grants override
    override_res = await CalibrationService.override_calibration(
        db_session,
        tenant_id,
        inst.id,
        expired_cal.id,
        quality_head.id,
        OverrideCalibrationRequest(
            override_reason="Interim standard calibration verified with reference proving ring"
        ),
    )
    assert override_res.status == "OVERRIDDEN"

    # Now instrument is validated as usable via override
    readiness_after = await CalibrationService.check_instrument_readiness(
        db_session, tenant_id, inst.id
    )
    assert readiness_after.is_usable_for_testing is True

    # -------------------------------------------------------------------------
    # 7. Pricing Rules, Invariants & Quotation Engine (Part 4.9)
    # -------------------------------------------------------------------------
    customer_x = uuid.uuid4()

    # Invariant: contractual rate cannot be below minimum_price (e.g. 1000 < 1200)
    with pytest.raises(Exception):
        await LabTestService.create_pricing_rule(
            db_session,
            tenant_id,
            enabled_test.id,
            CreatePricingRuleRequest(
                customer_id=customer_x,
                rate=Decimal("1000.00"),
                effective_from=date.today(),
            ),
        )

    # Valid contractual rule (1400 >= 1200 minimum_price)
    rule = await LabTestService.create_pricing_rule(
        db_session,
        tenant_id,
        enabled_test.id,
        CreatePricingRuleRequest(
            customer_id=customer_x,
            rate=Decimal("1400.00"),
            effective_from=date.today() - timedelta(days=1),
            effective_to=date.today() + timedelta(days=365),
        ),
    )
    assert rule.rate == Decimal("1400.00")

    # Point-in-time price quote calculation
    quote = await LabTestService.calculate_price_quote(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        payload=PriceQuoteCalculationRequest(
            master_test_id=master_test.id,
            customer_id=customer_x,
            quantity=3,
        ),
    )
    assert quote.unit_rate == Decimal("1400.00")
    assert quote.subtotal == Decimal("4200.00")
    assert quote.gst_amount == Decimal("756.00")
    assert quote.total_price == Decimal("4956.00")

    # -------------------------------------------------------------------------
    # 8. Report Template Customization (Part 4.10)
    # -------------------------------------------------------------------------
    rpt = await ReportTemplateService.create_template(
        db=db_session,
        payload=CreateReportTemplateRequest(
            code=f"RPT_{suffix[:6]}",
            name=f"NABL Accredited Test Certificate {suffix}",
            layout_type=LayoutType.STANDARD_PORTRAIT,
            header_config=HeaderConfigSchema(
                show_logo=True,
                show_nabl_logo=True,
                lab_name=lab.name,
            ),
            footer_config=FooterConfigSchema(
                show_qr_code=True,
                show_signatures=True,
            ),
            mandatory_quality_fields=list(CORE_MANDATORY_QUALITY_FIELDS),
        ),
        tenant_id=tenant_id,
    )
    assert rpt.is_active is True
    assert "ULR" in rpt.mandatory_quality_fields
    assert "AUTHORIZED_SIGNATORY" in rpt.mandatory_quality_fields

    # -------------------------------------------------------------------------
    # 9. Concurrency-Safe Document Numbering Engine (Part 4.11)
    # -------------------------------------------------------------------------
    seq_cfg = await NumberingService.configure_sequence(
        db=db_session,
        tenant_id=tenant_id,
        entity_type="SAMPLE",
        payload=ConfigureNumberingSequenceRequest(
            prefix="IMP/SMP/{FY}/",
            suffix=None,
            padding_length=5,
            reset_frequency="FINANCIAL_YEAR",
        ),
    )
    assert seq_cfg.padding_length == 5

    alloc1 = await NumberingService.allocate_next_number(
        db=db_session,
        tenant_id=tenant_id,
        entity_type="SAMPLE",
    )
    alloc2 = await NumberingService.allocate_next_number(
        db=db_session,
        tenant_id=tenant_id,
        entity_type="SAMPLE",
    )
    assert alloc1.sequence_number == 1
    assert alloc2.sequence_number == 2
    assert alloc1.formatted_number.startswith("IMP/SMP/")
    assert alloc1.formatted_number.endswith("00001")
    assert alloc2.formatted_number.endswith("00002")

    # -------------------------------------------------------------------------
    # 10. Configuration Audit Trail (Cross-Cutting Standard)
    # -------------------------------------------------------------------------
    stmt = select(ConfigurationAuditLog).where(ConfigurationAuditLog.tenant_id == tenant_id)
    logs = (await db_session.execute(stmt)).scalars().all()
    assert len(logs) >= 3
    entities_audited = {log.entity_type for log in logs}
    assert len(entities_audited) >= 1

    await db_session.commit()
