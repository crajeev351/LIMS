"""Seed script to populate a realistic sample test input and workflow data for Apex Diagnostic Central Laboratory.

Covers:
1. Lookup existing Measurement Units (MPa, pH, kN, mm)
2. Seed Test Standards & Methods (IS 516, IS 3025)
3. Seed Platform Master Tests (Super Admin catalogue)
4. Seed Laboratory Sections (Civil & Chemical)
5. Seed Laboratory Enabled Tests (Lab catalogue & customer pricing)
6. Seed Laboratory Equipment & Calibration Certificates (ISO 17025 Cl 6.4)
7. Seed Laboratory Operational Settings & Numbering Engine Sequences
"""

import asyncio
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import or_, select

from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.catalogues.master_test_service import MasterTestService
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    MeasurementUnit,
    TestMethod,
    TestStandard,
)
from app.modules.configuration.models import (
    LaboratoryOperationalSettings,
    NumberingSequence,
)
from app.modules.equipment.models import (
    Instrument,
    InstrumentCalibration,
)
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.formulas.parser import serialize_ast, validate_and_parse_ast
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.users.models import LaboratorySection

CURATED_UNIT_SPECS: list[tuple[str, str, str]] = [
    ("mg/L", "Milligrams per Liter", "CONCENTRATION"),
    ("NTU", "Nephelometric Turbidity Unit", "TURBIDITY"),
    ("mL", "Milliliter", "VOLUME"),
    ("mg", "Milligram", "MASS"),
    ("kgf", "Kilogram-force", "FORCE"),
    ("mm²", "Square Millimeter", "AREA"),
]


CURATED_FORMULA_SPECS: dict[str, dict] = {
    "TEST-CONC-CUBE": {
        "formula_code": "FORM_CONC_CUBE",
        "formula_name": "Compressive Strength of Concrete Cube (150mm)",
        "description": "IS 516 compressive strength f_c = (P_kN * 1000) / (L * B) in MPa.",
        "expression": "(failure_load_kn * 1000) / (length_mm * width_mm)",
        "output_unit_symbol": "MPa",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "failure_load_kn",
                "label": "Maximum Load at Failure",
                "symbol": "P",
                "unit_symbol": "kN",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "length_mm",
                "label": "Specimen Length",
                "symbol": "L",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "width_mm",
                "label": "Specimen Width",
                "symbol": "B",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "TEST-WATER-PH": {
        "formula_code": "FORM_WATER_PH",
        "formula_name": "Mean pH Value (Duplicate Meter Readings)",
        "description": "IS 3025 Part 11 mean pH = (reading_1 + reading_2) / 2.",
        "expression": "(reading_1 + reading_2) / 2",
        "output_unit_symbol": "pH",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "reading_1",
                "label": "pH Reading 1 (at 25°C)",
                "symbol": "pH1",
                "unit_symbol": "pH",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "reading_2",
                "label": "pH Reading 2 (Duplicate)",
                "symbol": "pH2",
                "unit_symbol": "pH",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-BM-BRICK": {
        "formula_code": "FORM_BRICK_COMP",
        "formula_name": "Brick Compressive Strength",
        "description": "IS 3495 Part 1 compressive strength = (P_kN * 1000) / (L * B).",
        "expression": "(max_load_kn * 1000) / (length_mm * width_mm)",
        "output_unit_symbol": "MPa",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "max_load_kn",
                "label": "Maximum Load at Failure",
                "symbol": "P",
                "unit_symbol": "kN",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "length_mm",
                "label": "Brick Length",
                "symbol": "L",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "width_mm",
                "label": "Brick Width",
                "symbol": "B",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-BM-CEM": {
        "formula_code": "FORM_CEM_CONSIST",
        "formula_name": "Normal Consistency of Cement (%)",
        "description": "IS 4031 Part 4 water percentage P = (Vw / Mc) * 100.",
        "expression": "(water_ml / cement_mass_g) * 100",
        "output_unit_symbol": "%",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "water_ml",
                "label": "Volume of Water Added",
                "symbol": "Vw",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "cement_mass_g",
                "label": "Mass of Cement Sample",
                "symbol": "Mc",
                "unit_symbol": "g",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-CBM-FLEX": {
        "formula_code": "FORM_CONC_FLEX",
        "formula_name": "Modulus of Rupture (Flexural Strength)",
        "description": "IS 516 flexural strength f_b = (P * L) / (b * d^2).",
        "expression": "(load_n * span_mm) / (width_mm * (depth_mm ** 2))",
        "output_unit_symbol": "MPa",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "load_n",
                "label": "Maximum Applied Load",
                "symbol": "P",
                "unit_symbol": "N",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "span_mm",
                "label": "Supported Span Length",
                "symbol": "L",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "width_mm",
                "label": "Beam Width",
                "symbol": "b",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "depth_mm",
                "label": "Beam Depth at Fracture",
                "symbol": "d",
                "unit_symbol": "mm",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-CBM-TMT": {
        "formula_code": "FORM_STEEL_UTS",
        "formula_name": "Ultimate Tensile Strength of Steel Rebar",
        "description": "IS 1608 / IS 1786 UTS = (Pu_kN * 1000) / Area_mm2.",
        "expression": "(ultimate_load_kn * 1000) / area_mm2",
        "output_unit_symbol": "MPa",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "ultimate_load_kn",
                "label": "Ultimate Breaking Load",
                "symbol": "Pu",
                "unit_symbol": "kN",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "area_mm2",
                "label": "Nominal Cross-Sectional Area",
                "symbol": "A",
                "unit_symbol": "mm²",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-CH-BOD": {
        "formula_code": "FORM_WATER_BOD",
        "formula_name": "Biochemical Oxygen Demand (BOD 3-day)",
        "description": "IS 3025 Part 44 BOD = ((D0 - D3) - (B0 - B3)) * DF.",
        "expression": "((do_initial - do_final) - (blank_initial - blank_final)) * dilution_factor",
        "output_unit_symbol": "mg/L",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "do_initial",
                "label": "Initial Dissolved Oxygen",
                "symbol": "D0",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "do_final",
                "label": "Final Dissolved Oxygen (3d 27°C)",
                "symbol": "D3",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "blank_initial",
                "label": "Blank Initial DO",
                "symbol": "B0",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "blank_final",
                "label": "Blank Final DO",
                "symbol": "B3",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "dilution_factor",
                "label": "Dilution Factor",
                "symbol": "DF",
                "unit_symbol": "",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-CH-COD": {
        "formula_code": "FORM_WATER_COD",
        "formula_name": "Chemical Oxygen Demand (COD)",
        "description": "IS 3025 Part 58 COD = ((Vb - Vs) * N * 8000) / V.",
        "expression": "((blank_titration_ml - sample_titration_ml) * fas_normality * 8000) / sample_volume_ml",
        "output_unit_symbol": "mg/L",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "blank_titration_ml",
                "label": "Blank FAS Titre Volume",
                "symbol": "Vb",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "sample_titration_ml",
                "label": "Sample FAS Titre Volume",
                "symbol": "Vs",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "fas_normality",
                "label": "Normality of FAS Solution",
                "symbol": "N",
                "unit_symbol": "N",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "sample_volume_ml",
                "label": "Sample Volume Taken",
                "symbol": "V",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-CH-TDS": {
        "formula_code": "FORM_WATER_TDS",
        "formula_name": "Total Dissolved Solids (TDS)",
        "description": "IS 3025 Part 16 TDS = ((W2 - W1) * 1000) / V_ml in mg/L (dish weights in mg).",
        "expression": "((residue_dish_mg - empty_dish_mg) * 1000) / sample_volume_ml",
        "output_unit_symbol": "mg/L",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "residue_dish_mg",
                "label": "Dish + Dried Residue Weight",
                "symbol": "W2",
                "unit_symbol": "mg",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "empty_dish_mg",
                "label": "Empty Evaporating Dish Weight",
                "symbol": "W1",
                "unit_symbol": "mg",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "sample_volume_ml",
                "label": "Filtered Sample Volume",
                "symbol": "V",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-SOIL-CBR": {
        "formula_code": "FORM_SOIL_CBR",
        "formula_name": "California Bearing Ratio (CBR %)",
        "description": "IS 2720 Part 16 CBR (%) = (Pt / Ps) * 100.",
        "expression": "(test_load_kgf / standard_load_kgf) * 100",
        "output_unit_symbol": "%",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "test_load_kgf",
                "label": "Corrected Test Plunger Load",
                "symbol": "Pt",
                "unit_symbol": "kgf",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "standard_load_kgf",
                "label": "Standard Plunger Load",
                "symbol": "Ps",
                "unit_symbol": "kgf",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-SOIL-PROCTOR": {
        "formula_code": "FORM_SOIL_PROCTOR",
        "formula_name": "Dry Density (Standard Proctor)",
        "description": "IS 2720 Part 7 dry density = bulk_density / (1 + w/100).",
        "expression": "bulk_density_gcc / (1 + (moisture_pct / 100))",
        "output_unit_symbol": "g/cm³",
        "rounding_places": 3,
        "input_parameters": [
            {
                "name": "bulk_density_gcc",
                "label": "Bulk Wet Density",
                "symbol": "gamma_b",
                "unit_symbol": "g/cm³",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "moisture_pct",
                "label": "Moisture Content",
                "symbol": "w",
                "unit_symbol": "%",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-WC-CHLOR": {
        "formula_code": "FORM_WATER_CHLOR",
        "formula_name": "Residual Free Chlorine",
        "description": "IS 3025 Part 26 free residual chlorine concentration (mg/L).",
        "expression": "((sample_titre_ml - blank_titre_ml) * titrant_factor * 1000) / sample_vol_ml",
        "output_unit_symbol": "mg/L",
        "rounding_places": 3,
        "input_parameters": [
            {
                "name": "sample_titre_ml",
                "label": "Sample Titre Volume",
                "symbol": "Vs",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "blank_titre_ml",
                "label": "Blank Titre Volume",
                "symbol": "Vb",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "titrant_factor",
                "label": "Equivalent Chlorine Factor",
                "symbol": "F",
                "unit_symbol": "mg/mL",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "sample_vol_ml",
                "label": "Sample Volume",
                "symbol": "V",
                "unit_symbol": "mL",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-WC-TURB": {
        "formula_code": "FORM_WATER_TURB",
        "formula_name": "Sample Turbidity (with Dilution)",
        "description": "IS 3025 Part 10 turbidity = reading_ntu * dilution_factor.",
        "expression": "meter_reading_ntu * dilution_factor",
        "output_unit_symbol": "NTU",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "meter_reading_ntu",
                "label": "Nephelometer Reading",
                "symbol": "T",
                "unit_symbol": "NTU",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "dilution_factor",
                "label": "Dilution Factor",
                "symbol": "DF",
                "unit_symbol": "",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
    "MT-TEST-001": {
        "formula_code": "FORM_BENCH_RECOVERY",
        "formula_name": "Benchmark Percentage Recovery",
        "description": "QC recovery percentage = (measured / reference) * 100.",
        "expression": "(measured_value / reference_value) * 100",
        "output_unit_symbol": "%",
        "rounding_places": 2,
        "input_parameters": [
            {
                "name": "measured_value",
                "label": "Measured QC Reading",
                "symbol": "Xm",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
            {
                "name": "reference_value",
                "label": "Certified Reference Value",
                "symbol": "Xr",
                "unit_symbol": "mg/L",
                "data_type": "NUMERIC",
                "required": True,
            },
        ],
    },
}


async def provision_curated_formulas_and_templates(session) -> dict[str, int]:
    """Ensures platform units, published calculation formulas, and AUTO_DS templates exist for curated MasterTests."""
    unit_by_symbol: dict[str, uuid.UUID] = {}
    all_units = (
        (await session.execute(select(MeasurementUnit).where(MeasurementUnit.tenant_id.is_(None))))
        .scalars()
        .all()
    )
    for u in all_units:
        if u.symbol not in unit_by_symbol:
            unit_by_symbol[u.symbol] = u.id

    for sym, name, dim in CURATED_UNIT_SPECS:
        if sym not in unit_by_symbol:
            unit = MeasurementUnit(
                tenant_id=None,
                name=name,
                symbol=sym,
                dimension=dim,
                base_unit_symbol=sym,
                is_system=True,
                is_active=True,
            )
            session.add(unit)
            await session.flush()
            unit_by_symbol[sym] = unit.id

    updated_master_tests = 0
    for mt_code, spec in CURATED_FORMULA_SPECS.items():
        mt = (
            await session.execute(
                select(MasterTest).where(
                    MasterTest.code == mt_code,
                    MasterTest.tenant_id.is_(None),
                )
            )
        ).scalar_one_or_none()
        if mt is None:
            continue

        f_code = spec["formula_code"]
        formula = (
            await session.execute(
                select(CalculationFormula).where(
                    CalculationFormula.code == f_code,
                    CalculationFormula.tenant_id.is_(None),
                )
            )
        ).scalar_one_or_none()
        if formula is None:
            formula = CalculationFormula(
                tenant_id=None,
                code=f_code,
                name=spec["formula_name"],
                description=spec["description"],
                is_active=True,
            )
            session.add(formula)
            await session.flush()
        else:
            formula.name = spec["formula_name"]
            formula.description = spec["description"]
            formula.is_active = True

        existing_fv = None
        if formula.current_version_id is not None:
            existing_fv = (
                await session.execute(
                    select(FormulaVersion).where(FormulaVersion.id == formula.current_version_id)
                )
            ).scalar_one_or_none()

        output_unit_id = unit_by_symbol.get(spec["output_unit_symbol"])
        if existing_fv is None or existing_fv.status != "PUBLISHED":
            ast_tree = validate_and_parse_ast(spec["expression"])
            ast_json = serialize_ast(ast_tree)
            fv = FormulaVersion(
                tenant_id=None,
                formula_id=formula.id,
                version_number=1 if existing_fv is None else (existing_fv.version_number + 1),
                expression=spec["expression"],
                ast_representation=ast_json,
                input_parameters=spec["input_parameters"],
                output_unit_id=output_unit_id,
                rounding_places=spec["rounding_places"],
                status="PUBLISHED",
                is_locked=True,
                approved_at=datetime.now(UTC),
                change_summary="Curated platform standard formula",
            )
            session.add(fv)
            await session.flush()
            formula.current_version_id = fv.id
            await session.flush()

        # Repair missing or mis-linked formulas (e.g. FORM_MOIST_* on MT-CH-BOD or draft FORM_CALC_*)
        should_relink = mt.formula_id is None
        if mt.formula_id is not None and mt.formula_id != formula.id:
            prev_formula = (
                await session.execute(
                    select(CalculationFormula).where(CalculationFormula.id == mt.formula_id)
                )
            ).scalar_one_or_none()
            if (
                prev_formula is None
                or prev_formula.current_version_id is None
                or (prev_formula.code or "").startswith(("FORM_MOIST_", "FORM_CALC_"))
            ):
                should_relink = True

        if should_relink:
            mt.formula_id = formula.id
            updated_master_tests += 1

        if mt.formula_id is not None:
            await DatasheetService.ensure_template_for_master_test(
                session, mt, formula_id=mt.formula_id
            )
            await MasterTestService._sync_unlocked_test_records_for_master_test(session, mt)

    # Also ensure any tenant-scoped MasterTests (like TEST-MOIST-01) with a formula get AUTO_DS_* templates
    extra_mts = (
        (
            await session.execute(
                select(MasterTest).where(
                    MasterTest.is_active.is_(True),
                    MasterTest.formula_id.is_not(None),
                    or_(
                        MasterTest.datasheet_template_id.is_(None),
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    for mt in extra_mts:
        if MasterTestService._is_curated_platform_master_test(mt) or mt.tenant_id is not None:
            if (
                mt.code
                and mt.code.startswith(("TEST-", "MT-"))
                and not mt.code.startswith(("MT-REG-", "MT-SEC-", "MT_", "TEST_"))
            ):
                await DatasheetService.ensure_template_for_master_test(
                    session, mt, formula_id=mt.formula_id
                )

    sync_summary = await MasterTestService.sync_master_tests_to_labs(session)
    return {
        "updated_master_tests": updated_master_tests,
        **sync_summary,
    }


async def seed_sample_lab_workflow():
    session_factory = get_session_factory()
    async with session_factory() as session:
        # Enable Super Admin context to bypass tenant-isolation for cross-seeding
        await set_super_admin_context(session, True)

        # 1. Locate Apex Laboratory and Tenant
        res = await session.execute(
            select(Laboratory).where(Laboratory.official_email == "labadmin@apexlabs.com")
        )
        lab = res.scalar_one_or_none()
        if not lab:
            print("Apex Laboratory not found! Run seed_demo_accounts.py first.")
            return

        t_res = await session.execute(select(Tenant).where(Tenant.laboratory_id == lab.id))
        tenant = t_res.scalar_one_or_none()
        if not tenant:
            print("Apex Tenant not found!")
            return

        tenant_id = tenant.id
        lab_id = lab.id
        print(f"Targeting Lab: {lab.name} (Tenant ID: {tenant_id})")

        # 2. Lookup Measurement Units by symbol
        unit_symbols = ["MPa", "kN", "mm", "pH"]
        unit_map = {}
        for sym in unit_symbols:
            u_res = await session.execute(
                select(MeasurementUnit).where(MeasurementUnit.symbol == sym)
            )
            u = u_res.scalar_one_or_none()
            if not u:
                u = MeasurementUnit(
                    name=sym,
                    symbol=sym,
                    dimension="DIMENSIONLESS"
                    if sym == "pH"
                    else ("FORCE" if sym == "kN" else ("PRESSURE" if sym == "MPa" else "LENGTH")),
                    base_unit_symbol=sym,
                    is_system=True,
                )
                session.add(u)
                await session.flush()
            unit_map[sym] = u

        # 3. Seed Test Standards
        standards_data = [
            (
                "IS 516 (Part 1/Sec 1) : 2021",
                "Hardened Concrete - Methods of Determination of Strength: Compressive Strength of Concrete Cubes",
                "BIS",
                "2021",
            ),
            (
                "IS 3025 (Part 11) : 2022",
                "Methods of Sampling and Test (Physical and Chemical) for Water and Wastewater: pH Value",
                "BIS",
                "2022",
            ),
        ]
        standard_map = {}
        for code, name, org, yr in standards_data:
            s_res = await session.execute(select(TestStandard).where(TestStandard.code == code))
            std = s_res.scalar_one_or_none()
            if not std:
                std = TestStandard(
                    code=code,
                    name=name,
                    organization=org,
                    year=yr,
                    status="CURRENT",
                    is_active=True,
                )
                session.add(std)
                await session.flush()
            standard_map[code] = std

        # 4. Seed Test Methods
        methods_data = [
            (
                "METHOD_COMPRESSION",
                "Mechanical Compressive Load Testing by Hydraulic Ram",
                standard_map["IS 516 (Part 1/Sec 1) : 2021"].id,
            ),
            (
                "METHOD_ELECTROMETRIC",
                "Electrometric pH Determination with Glass Electrode",
                standard_map["IS 3025 (Part 11) : 2022"].id,
            ),
        ]
        method_map = {}
        for code, name, std_id in methods_data:
            m_res = await session.execute(select(TestMethod).where(TestMethod.code == code))
            meth = m_res.scalar_one_or_none()
            if not meth:
                meth = TestMethod(
                    code=code,
                    name=name,
                    standard_id=std_id,
                    is_active=True,
                )
                session.add(meth)
                await session.flush()
            method_map[code] = meth

        # 5. Seed Platform Master Tests (Super Admin side)
        master_tests_data = [
            (
                "TEST-CONC-CUBE",
                "Compressive Strength of Concrete Cubes (150mm)",
                "CIVIL",
                standard_map["IS 516 (Part 1/Sec 1) : 2021"].id,
                method_map["METHOD_COMPRESSION"].id,
                unit_map["MPa"].id,
                "Destructive compression test to measure 7-day and 28-day concrete cube strength.",
            ),
            (
                "TEST-WATER-PH",
                "Determination of pH Value in Potable & Process Water",
                "CHEMICAL",
                standard_map["IS 3025 (Part 11) : 2022"].id,
                method_map["METHOD_ELECTROMETRIC"].id,
                unit_map["pH"].id,
                "Electrometric hydrogen ion measurement at 25 degrees Celsius.",
            ),
        ]
        master_test_map = {}
        for code, name, disc, std_id, meth_id, u_id, desc in master_tests_data:
            mt_res = await session.execute(select(MasterTest).where(MasterTest.code == code))
            mt = mt_res.scalar_one_or_none()
            if not mt:
                mt = MasterTest(
                    code=code,
                    name=name,
                    discipline=disc,
                    standard_id=std_id,
                    method_id=meth_id,
                    default_unit_id=u_id,
                    description=desc,
                    is_active=True,
                )
                session.add(mt)
                await session.flush()
            master_test_map[code] = mt

        # 6. Seed Laboratory Sections (Departments in Apex Lab)
        sections_data = [
            ("SEC-CIVIL", "Civil & Building Materials Testing Division"),
            ("SEC-CHEM", "Chemical & Environmental Analysis Division"),
        ]
        section_map = {}
        for code, name in sections_data:
            sec_res = await session.execute(
                select(LaboratorySection).where(
                    LaboratorySection.tenant_id == tenant_id,
                    LaboratorySection.code == code,
                )
            )
            sec = sec_res.scalar_one_or_none()
            if not sec:
                sec = LaboratorySection(
                    tenant_id=tenant_id,
                    laboratory_id=lab_id,
                    code=code,
                    name=name,
                    is_active=True,
                )
                session.add(sec)
                await session.flush()
            section_map[code] = sec

        # 7. Seed Laboratory Enabled Tests (Lab catalogue test input)
        enabled_tests_data = [
            (
                master_test_map["TEST-CONC-CUBE"].id,
                section_map["SEC-CIVIL"].id,
                Decimal("1500.00"),
                Decimal("1200.00"),
                "998346",
                Decimal("18.00"),
                True,
                3,
            ),
            (
                master_test_map["TEST-WATER-PH"].id,
                section_map["SEC-CHEM"].id,
                Decimal("450.00"),
                Decimal("350.00"),
                "998346",
                Decimal("18.00"),
                True,
                1,
            ),
        ]
        for mt_id, sec_id, std_price, min_price, sac, gst, is_acc, tat in enabled_tests_data:
            et_res = await session.execute(
                select(LaboratoryEnabledTest).where(
                    LaboratoryEnabledTest.tenant_id == tenant_id,
                    LaboratoryEnabledTest.master_test_id == mt_id,
                )
            )
            et = et_res.scalar_one_or_none()
            if not et:
                et = LaboratoryEnabledTest(
                    tenant_id=tenant_id,
                    laboratory_id=lab_id,
                    master_test_id=mt_id,
                    section_id=sec_id,
                    standard_price=std_price,
                    minimum_price=min_price,
                    sac_code=sac,
                    gst_rate_percent=gst,
                    is_accredited=is_acc,
                    turnaround_days=tat,
                    is_enabled=True,
                )
                session.add(et)
                await session.flush()
                print(f"[Seed] Enabled test in Apex Lab: MasterTest ID {mt_id}")

        # 8. Seed Instruments & Calibration Certificates (ISO 17025 Cl 6.4)
        instruments_data = [
            {
                "instrument_id": "EQ-CIV-001",
                "name": "Digital Compression Testing Machine 2000 kN",
                "manufacturer": "AIMIL Ltd",
                "model_number": "AIM-314-1",
                "serial_number": "AIM-2024-88319",
                "range_minimum": Decimal("10.0000"),
                "range_maximum": Decimal("2000.0000"),
                "least_count": Decimal("0.1000"),
                "unit_id": unit_map["kN"].id,
                "section_id": section_map["SEC-CIVIL"].id,
                "calibration_frequency_days": 365,
                "current_calibration_due": date(2027, 5, 10),
                "purchase_date": date(2023, 1, 15),
                "installation_date": date(2023, 1, 25),
                "cal_cert": "CERT-NABL-CAL-2026-881",
                "cal_date": date(2026, 5, 10),
                "cal_due": date(2027, 5, 10),
                "agency": "National Metrology Calibration Centre (NABL Accredited)",
            },
            {
                "instrument_id": "EQ-CHEM-002",
                "name": "Benchtop Digital pH Meter with Microprocessor",
                "manufacturer": "Eutech Instruments",
                "model_number": "pH 700",
                "serial_number": "EUT-4921-X",
                "range_minimum": Decimal("0.0000"),
                "range_maximum": Decimal("14.0000"),
                "least_count": Decimal("0.0100"),
                "unit_id": unit_map["pH"].id,
                "section_id": section_map["SEC-CHEM"].id,
                "calibration_frequency_days": 180,
                "current_calibration_due": date(2026, 12, 15),
                "purchase_date": date(2023, 6, 10),
                "installation_date": date(2023, 6, 12),
                "cal_cert": "CERT-CHEM-CAL-2026-092",
                "cal_date": date(2026, 6, 15),
                "cal_due": date(2026, 12, 15),
                "agency": "Standard Analytical Metrology Calibration Lab",
            },
        ]

        for inst_data in instruments_data:
            inst_res = await session.execute(
                select(Instrument).where(
                    Instrument.tenant_id == tenant_id,
                    Instrument.instrument_id == inst_data["instrument_id"],
                )
            )
            inst = inst_res.scalar_one_or_none()
            if not inst:
                inst = Instrument(
                    tenant_id=tenant_id,
                    laboratory_id=lab_id,
                    section_id=inst_data["section_id"],
                    instrument_id=inst_data["instrument_id"],
                    name=inst_data["name"],
                    manufacturer=inst_data["manufacturer"],
                    model_number=inst_data["model_number"],
                    serial_number=inst_data["serial_number"],
                    range_minimum=inst_data["range_minimum"],
                    range_maximum=inst_data["range_maximum"],
                    unit_id=inst_data["unit_id"],
                    least_count=inst_data["least_count"],
                    purchase_date=inst_data["purchase_date"],
                    installation_date=inst_data["installation_date"],
                    calibration_frequency_days=inst_data["calibration_frequency_days"],
                    current_calibration_due=inst_data["current_calibration_due"],
                    status="ACTIVE",
                    is_active=True,
                )
                session.add(inst)
                await session.flush()

                # Add Calibration Record
                cal = InstrumentCalibration(
                    tenant_id=tenant_id,
                    instrument_id=inst.id,
                    calibration_date=inst_data["cal_date"],
                    due_date=inst_data["cal_due"],
                    certificate_number=inst_data["cal_cert"],
                    calibrated_by_agency=inst_data["agency"],
                    status="VALID",
                    traceability_details="Traceable to National Metrology Institute / NABL standard reference.",
                    uncertainty_measurement="+/- 0.5% (k=2)",
                )
                session.add(cal)
                await session.flush()
                print(
                    f"[Seed] Created Instrument {inst.instrument_id} with Calibration {inst_data['cal_cert']}"
                )

        # 9. Seed Operational Settings
        ops_res = await session.execute(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        ops = ops_res.scalar_one_or_none()
        if not ops:
            ops = LaboratoryOperationalSettings(
                tenant_id=tenant_id,
                laboratory_id=lab_id,
                timezone="Asia/Kolkata",
                date_format="DD/MM/YYYY",
                time_format="24H",
                currency_code="INR",
                financial_year_start_month=4,
                nabl_accreditation_number="TC-8910",
                nabl_valid_until=date(2028, 3, 31),
                qr_code_verification_enabled=True,
                digital_signature_enabled=True,
            )
            session.add(ops)
            await session.flush()
            print("[Seed] Created Laboratory Operational Settings for Apex Lab")

        # 10. Seed Atomic Numbering Sequences
        sequences_data = [
            ("SAMPLE", "APEX/SMP/2026/", 5, "FINANCIAL_YEAR"),
            ("JOB_CARD", "APEX/JC/2026/", 5, "FINANCIAL_YEAR"),
            ("REPORT", "ULR-TC891026", 8, "FINANCIAL_YEAR"),
            ("INVOICE", "APEX/INV/26-27/", 4, "FINANCIAL_YEAR"),
        ]
        for entity_type, pfx, pad_len, reset_freq in sequences_data:
            seq_res = await session.execute(
                select(NumberingSequence).where(
                    NumberingSequence.tenant_id == tenant_id,
                    NumberingSequence.entity_type == entity_type,
                )
            )
            seq = seq_res.scalar_one_or_none()
            if not seq:
                seq = NumberingSequence(
                    tenant_id=tenant_id,
                    entity_type=entity_type,
                    prefix=pfx,
                    padding_length=pad_len,
                    reset_frequency=reset_freq,
                    current_number=0,
                    is_active=True,
                )
                session.add(seq)
                await session.flush()
                print(
                    f"[Seed] Created Numbering Sequence: {entity_type} (Prefix: {pfx}, Padding: {pad_len})"
                )

        provision_summary = await provision_curated_formulas_and_templates(session)
        print(f"[Seed] Curated formulas & lab sync summary: {provision_summary}")

        await session.commit()
        print("\nAll sample test input and workflow data seeded successfully for Apex Lab!")


if __name__ == "__main__":
    asyncio.run(seed_sample_lab_workflow())
