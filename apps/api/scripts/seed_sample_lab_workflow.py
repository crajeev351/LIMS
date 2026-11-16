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
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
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
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.users.models import LaboratorySection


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

        await session.commit()
        print("\nAll sample test input and workflow data seeded successfully for Apex Lab!")


if __name__ == "__main__":
    asyncio.run(seed_sample_lab_workflow())
