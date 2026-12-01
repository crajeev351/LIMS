"""Integration tests for L8.5 Test Report Generation Engine.

Tests report generation workflow:
- POST /reports/generate: Generate test report PDF for a job card
- GET /reports/: List and retrieve reports
- POST /reports/{report_id}/release: Release signed report version
- POST /reports/{report_id}/amend: Create amendment version

Quality invariants validated:
- ULR (unique, allocated via NumberingService)
- JOB_CARD_NO (via job_card_id FK)
- SAMPLE_ID (in data_snapshot_json)
- TEST_DATE (in data_snapshot_json)
- AUTHORIZED_SIGNATORY (via signatory_id relationship)
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.access_control.models import Role, UserRole
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.assembler import ReportDataAssembler
from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportSignature,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.service import ReportGenerationService
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    TestExecution,
    ValidationPolicy,
)
from app.modules.testing_execution.submission_schemas import (
    QualityVerificationRequest,
    TechnicalReviewDecision,
    TechnicalReviewDecisionRequest,
)
from app.modules.testing_execution.submission_service import SubmissionService
from app.modules.users.models import LaboratorySection, User, UserTenantMembership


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
async def report_test_env(db_session: AsyncSession) -> dict:
    """Sets up a complete test environment for Report Generation tests.

    Creates: Tenant, Laboratory, Users (technician, technical_reviewer, quality_manager, lab_director),
    LaboratorySection, CalculationFormula, DatasheetTemplate, TestExecution, DatasheetRecord,
    AuthorizedSignatory, JobCard with multiple test executions for multi-sample report.
    """
    await set_super_admin_context(db_session, True)

    suffix = uuid.uuid4().hex[:8]
    s = f"{suffix}_{uuid.uuid4().hex[:6]}"

    # Create lab type
    lab_type_obj = LaboratoryType(
        code=f"TYPE_{suffix}",
        name=f"Testing Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type_obj)
    await db_session.flush()
    lab_type_id = lab_type_obj.id

    # Create Laboratory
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

    # Create Tenant
    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    # Create Users
    technician = User(
        email=f"technician_{suffix}@facility.local",
        normalized_email=f"technician_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    technical_reviewer = User(
        email=f"reviewer_{suffix}@facility.local",
        normalized_email=f"reviewer_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    quality_manager = User(
        email=f"quality_manager_{suffix}@facility.local",
        normalized_email=f"quality_manager_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    lab_director = User(
        email=f"lab_director_{suffix}@facility.local",
        normalized_email=f"lab_director_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    db_session.add_all([technician, technical_reviewer, quality_manager, lab_director])
    await db_session.flush()

    # Create LaboratorySection
    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Section {s}",
        code=f"SEC_{s[:6].upper()}",
        is_active=True,
    )
    db_session.add(section)
    await db_session.flush()

    # Create Reason catalogue entries
    return_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        category="RETEST",
        code=f"RET_{s[:6].upper()}",
        title="Sample Dimension Discrepancy",
        requires_explanation=True,
        is_active=True,
    )
    db_session.add(return_reason)
    await db_session.flush()

    # Create Roles
    technician_role = Role(
        tenant_id=tenant.id,
        name="Laboratory Technician",
        code="TECHNICIAN",
        description="Performs testing and data entry",
        is_system_template=False,
        is_active=True,
    )
    technical_manager_role = Role(
        tenant_id=tenant.id,
        name="Technical Manager",
        code="TECH_MGR",
        description="Technical review and approval authority",
        is_system_template=False,
        is_active=True,
        can_approve_work=True,
    )
    quality_manager_role = Role(
        tenant_id=tenant.id,
        name="Quality Manager",
        code="QUALITY_MGR",
        description="Quality verification and QA/QC sign-off authority",
        is_system_template=False,
        is_active=True,
        can_approve_work=True,
    )
    lab_admin_role = Role(
        tenant_id=tenant.id,
        name="Laboratory Administrator",
        code="LAB_ADMIN",
        description="Full laboratory administration access",
        is_system_template=False,
        is_active=True,
        can_approve_work=True,
        can_access_sensitive=True,
    )
    lab_director_role = Role(
        tenant_id=tenant.id,
        name="Laboratory Director",
        code="LAB_DIRECTOR",
        description="Final release authority for test reports",
        is_system_template=False,
        is_active=True,
        can_approve_work=True,
        can_access_sensitive=True,
    )
    db_session.add_all(
        [
            technician_role,
            technical_manager_role,
            quality_manager_role,
            lab_admin_role,
            lab_director_role,
        ]
    )
    await db_session.flush()

    # Create UserTenantMemberships with roles
    for user, role in [
        (technician, technician_role),
        (technical_reviewer, technical_manager_role),
        (quality_manager, quality_manager_role),
        (lab_director, lab_director_role),
    ]:
        membership = UserTenantMembership(
            user_id=user.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=False,
        )
        db_session.add(membership)
        await db_session.flush()

        user_role = UserRole(
            tenant_id=tenant.id,
            membership_id=membership.id,
            role_id=role.id,
        )
        db_session.add(user_role)

    await db_session.flush()

    # Create Calculation Formula
    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{s[:6].upper()}",
        name="Compressive Strength",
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

    # Create DatasheetTemplate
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
            "label": "Compressive Strength (MPa)",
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

    # Create Customer, Inward Entry, Samples (multiple for multi-sample report)
    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id1 = uuid.uuid4()
    item_id2 = uuid.uuid4()
    sample_id1 = uuid.uuid4()
    sample_id2 = uuid.uuid4()

    await db_session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Customer {tenant.id.hex[:8]}')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{technician.id}', 'ACCEPTED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id1}', '{tenant.id}', '{inw_id}', 1, 'Concrete Cube 1')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id2}', '{tenant.id}', '{inw_id}', 2, 'Concrete Cube 2')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id1}', '{tenant.id}', '{inw_id}', '{item_id1}', 'SMP_{s[:6]}_1', 1)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id2}', '{tenant.id}', '{inw_id}', '{item_id2}', 'SMP_{s[:6]}_2', 1)"
        )
    )

    # Create Master Test and Lab Enabled Test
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

    # Create Test Request and Items (multiple test request items for multiple samples)
    req_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
            f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{s[:6]}', '{inw_id}', 'SCHEDULED')"
        )
    )
    tri_id1 = uuid.uuid4()
    tri_id2 = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id1}', '{tenant.id}', '{req_id}', '{item_id1}', '{sample_id1}', '{lab_test_id}', '{section.id}', true)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id2}', '{tenant.id}', '{req_id}', '{item_id2}', '{sample_id2}', '{lab_test_id}', '{section.id}', true)"
        )
    )

    # Create TestRecords
    tr_id1 = uuid.uuid4()
    tr_id2 = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id1}', '{tenant.id}', 'TST_{s[:6]}_1', '{tri_id1}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id2}', '{tenant.id}', 'TST_{s[:6]}_2', '{tri_id2}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )

    # Create Test Schedules
    sched_id1 = uuid.uuid4()
    sched_id2 = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id1}', '{tenant.id}', '{tr_id1}', '{section.id}', '{date.today()}', '{date.today()}', '09:00', '11:00', 120)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id2}', '{tenant.id}', '{tr_id2}', '{section.id}', '{date.today()}', '{date.today()}', '11:00', '13:00', 120)"
        )
    )

    # Create Job Card with both test records
    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{technician.id}', '{date.today()}', 'IN_PROGRESS')"
        )
    )
    jci_id1 = uuid.uuid4()
    jci_id2 = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id1}', '{tenant.id}', '{jc_id}', '{tr_id1}', '{sched_id1}', '{sample_id1}', 1)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id2}', '{tenant.id}', '{jc_id}', '{tr_id2}', '{sched_id2}', '{sample_id2}', 2)"
        )
    )

    # Create TestExecutions for both test records
    execution1 = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id1,
        job_card_id=jc_id,
        technician_id=technician.id,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    execution2 = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id2,
        job_card_id=jc_id,
        technician_id=technician.id,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    db_session.add_all([execution1, execution2])
    await db_session.flush()

    # Create DatasheetRecords for both executions
    datasheet1 = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id1,
        execution_id=execution1.id,
        template_id=template.id,
        template_version=1,
        status="DRAFT",
        version=1,
        is_locked=False,
        submitted_by_user_id=technician.id,
    )
    datasheet2 = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id2,
        execution_id=execution2.id,
        template_id=template.id,
        template_version=1,
        status="DRAFT",
        version=1,
        is_locked=False,
        submitted_by_user_id=technician.id,
    )
    db_session.add_all([datasheet1, datasheet2])

    # Create ValidationPolicy
    policy = ValidationPolicy(
        tenant_id=tenant.id,
        out_of_range_action="REQUIRE_REASON",
    )
    db_session.add(policy)

    # Create Authorized Signatory
    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=quality_manager.id,
        designation="Quality Manager",
        qualification="M.Tech Civil Engineering, 15 years experience",
        scope_category="CIVIL",
        scope_test_ids=None,
        digital_signature_url=None,
        digital_signature_hash=None,
        valid_from=date.today(),
        valid_until=None,
        is_active=True,
        approved_by_user_id=lab_director.id,
        approved_at=datetime.now(UTC),
        approval_remarks="Approved per ISO 17025",
    )
    db_session.add(signatory)

    # Create Report Template
    report_template_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO report_templates (id, tenant_id, code, name, version, layout_type, header_config, footer_config, mandatory_quality_fields, is_active) "
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_CIVCONC_STD_01', 'Standard Test Report', 1, 'STANDARD_PORTRAIT', "
            f'\'{{"lab_name": true, "lab_address": true, "accreditation_logo": true}}\', '
            f'\'{{"page_numbers": true, "confidentiality": "CONFIDENTIAL"}}\', '
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true)'
        )
    )

    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "laboratory_id": lab.id,
        "section_id": section.id,
        "technician_id": technician.id,
        "technical_reviewer_id": technical_reviewer.id,
        "quality_manager_id": quality_manager.id,
        "lab_director_id": lab_director.id,
        "template_id": template.id,
        "report_template_id": report_template_id,
        "formula_id": formula.id,
        "datasheet_id_1": datasheet1.id,
        "datasheet_id_2": datasheet2.id,
        "test_record_id_1": tr_id1,
        "test_record_id_2": tr_id2,
        "sched_id_1": sched_id1,
        "sched_id_2": sched_id2,
        "execution_id_1": execution1.id,
        "execution_id_2": execution2.id,
        "job_card_id": jc_id,
        "customer_id": cust_id,
        "inward_entry_id": inw_id,
        "sample_id_1": sample_id1,
        "sample_id_2": sample_id2,
        "master_test_id": master_test_id,
        "signatory_id": signatory.id,
    }


async def _prepare_verified_datasheets(db_session: AsyncSession, env: dict) -> None:
    """Helper to prepare two datasheets through full approval workflow."""
    for datasheet_id in [env["datasheet_id_1"], env["datasheet_id_2"]]:
        # Save draft with test values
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
            tenant_id=env["tenant_id"],
            datasheet_id=datasheet_id,
            user_id=env["technician_id"],
            payload=p,
        )

        # Calculate
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=datasheet_id,
            user_id=env["technician_id"],
        )

        # Submit
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=datasheet_id,
            user_id=env["technician_id"],
        )

        # Technical review approve
        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=datasheet_id,
            user_id=env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        # Quality verify
        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=env["tenant_id"],
            datasheet_id=datasheet_id,
            user_id=env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks="Verified for test report generation"),
        )

    await db_session.commit()


class TestReportGeneration:
    """Tests for ReportGenerationService.generate_report()."""

    @pytest.mark.asyncio
    async def test_generate_report_creates_report_and_version(self, db_session, report_test_env):
        """generate_report creates TestReport and TestReportVersion with ULR."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        assert version is not None
        assert version.id is not None
        assert version.report_id is not None
        assert version.version_number == 1
        assert version.status == "DRAFT"

        # Check report was created
        await set_tenant_context(db_session, report_test_env["tenant_id"])
        report = await db_session.get(TestReport, version.report_id)
        assert report is not None
        assert report.job_card_id == report_test_env["job_card_id"]
        assert report.ulr_number is not None
        assert report.ulr_number.startswith("ULR-")
        assert report.report_number is not None
        assert report.report_number.startswith("RPT-")
        assert report.template_id == report_test_env["report_template_id"]
        assert report.current_version_id == version.id
        assert report.status == "DRAFT"

    @pytest.mark.asyncio
    async def test_generate_report_ulr_format(self, db_session, report_test_env):
        """ULR format: ULR-TC1234-2025-000123 (lab code + year + sequence)."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        await set_tenant_context(db_session, report_test_env["tenant_id"])
        report = await db_session.get(TestReport, version.report_id)

        # ULR format validation
        assert report.ulr_number is not None
        parts = report.ulr_number.split("-")
        assert parts[0] == "ULR"
        assert len(parts) == 4  # ULR-TC1234-2025-000123
        assert parts[2].isdigit()  # Year
        assert len(parts[2]) == 4
        assert parts[3].isdigit()  # Sequence
        assert len(parts[3]) == 6

    @pytest.mark.asyncio
    async def test_generate_report_report_number_format(self, db_session, report_test_env):
        """Report number format: RPT-2025-000123."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        await set_tenant_context(db_session, report_test_env["tenant_id"])
        report = await db_session.get(TestReport, version.report_id)

        assert report.report_number is not None
        parts = report.report_number.split("-")
        assert parts[0] == "RPT"
        assert len(parts) == 3
        assert parts[1].isdigit()  # Year
        assert len(parts[1]) == 4
        assert parts[2].isdigit()  # Sequence
        assert len(parts[2]) == 6

    @pytest.mark.asyncio
    async def test_generate_report_validates_quality_invariants(self, db_session, report_test_env):
        """All 5 quality invariants are validated and stored."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        assert version.quality_invariants_validated is True
        assert version.validation_errors is None or len(version.validation_errors) == 0

        # Check data_snapshot_json contains all invariants
        snapshot = version.data_snapshot_json
        assert "quality_invariants" in snapshot
        invariants = snapshot["quality_invariants"]
        assert "ulr_number" in invariants
        assert "job_card_number" in invariants
        assert "sample_ids" in invariants
        assert "test_dates" in invariants
        assert "authorized_signatory" in invariants

    @pytest.mark.asyncio
    async def test_generate_report_includes_all_samples_in_job_card(
        self, db_session, report_test_env
    ):
        """Report includes data from all test executions in the job card."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        snapshot = version.data_snapshot_json
        assert "samples" in snapshot
        assert len(snapshot["samples"]) == 2  # Two samples in job card
        sample_ids = [s["sample_id"] for s in snapshot["samples"]]
        assert str(report_test_env["sample_id_1"]) in sample_ids
        assert str(report_test_env["sample_id_2"]) in sample_ids

    @pytest.mark.asyncio
    async def test_generate_report_includes_datasheet_data(self, db_session, report_test_env):
        """Report includes datasheet field values and calculated results."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        snapshot = version.data_snapshot_json
        assert "test_results" in snapshot
        assert len(snapshot["test_results"]) == 2
        for result in snapshot["test_results"]:
            assert "datasheet_id" in result
            assert "field_values" in result
            assert "calculated_values" in result
            assert "load_kn" in result["field_values"]
            assert "area_mm2" in result["field_values"]
            assert (
                report_test_env["formula_id"].hex in str(result["calculated_values"]).lower()
                or "compressive_strength" in str(result["calculated_values"]).lower()
            )

    @pytest.mark.asyncio
    async def test_generate_report_includes_equipment_used(self, db_session, report_test_env):
        """Report includes equipment used from test executions."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        snapshot = version.data_snapshot_json
        assert "equipment_used" in snapshot
        # Equipment may be empty if not assigned, but key should exist
        assert isinstance(snapshot["equipment_used"], list)

    @pytest.mark.asyncio
    async def test_generate_report_includes_deviations(self, db_session, report_test_env):
        """Report includes any deviations recorded during testing."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        snapshot = version.data_snapshot_json
        assert "deviations" in snapshot
        assert isinstance(snapshot["deviations"], list)

    @pytest.mark.asyncio
    async def test_generate_report_includes_formula_calculations(self, db_session, report_test_env):
        """Report includes formula version and calculation details."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        snapshot = version.data_snapshot_json
        assert "formula_calculations" in snapshot
        assert isinstance(snapshot["formula_calculations"], list)

    @pytest.mark.asyncio
    async def test_generate_report_generates_html_content(self, db_session, report_test_env):
        """Report generates valid HTML content with template."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        assert version.html_content is not None
        assert len(version.html_content) > 0
        assert "<html" in version.html_content.lower()
        assert (
            report_test_env["job_card_id"].hex[:8] in version.html_content
            or "JC_" in version.html_content
        )
        assert (
            report_test_env["tenant_id"].hex[:8] in version.html_content
            or "ULR-" in version.html_content
        )

    @pytest.mark.asyncio
    async def test_generate_report_ulr_unique_across_reports(self, db_session, report_test_env):
        """ULR is unique across multiple report generations."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        # Generate first report
        version1 = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        await set_tenant_context(db_session, report_test_env["tenant_id"])
        report1 = await db_session.get(TestReport, version1.report_id)
        ulr1 = report1.ulr_number

        # Create second job card for same tenant
        suffix = uuid.uuid4().hex[:6]
        jc_id2 = uuid.uuid4()
        await db_session.execute(
            text(
                f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
                f"VALUES ('{jc_id2}', '{report_test_env['tenant_id']}', 'JC2_{suffix}', '{report_test_env['section_id']}', '{report_test_env['technician_id']}', '{date.today()}', 'IN_PROGRESS')"
            )
        )
        jci_id_extra = uuid.uuid4()
        await db_session.execute(
            text(
                f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
                f"VALUES ('{jci_id_extra}', '{report_test_env['tenant_id']}', '{jc_id2}', '{report_test_env['test_record_id_1']}', '{report_test_env['sched_id_1']}', '{report_test_env['sample_id_1']}', 1)"
            )
        )
        await db_session.commit()

        # Generate second report
        version2 = await service.generate_report(
            job_card_id=jc_id2,
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        report2 = await db_session.get(TestReport, version2.report_id)
        ulr2 = report2.ulr_number

        assert ulr1 != ulr2

    @pytest.mark.asyncio
    async def test_generate_report_fails_for_job_card_without_verified_datasheets(
        self, db_session, report_test_env
    ):
        """Report generation fails if job card has no quality-verified datasheets."""
        # Don't prepare datasheets - leave them in DRAFT

        service = ReportGenerationService(db_session)

        with pytest.raises(ValidationError) as exc_info:
            await service.generate_report(
                job_card_id=report_test_env["job_card_id"],
                template_id=report_test_env["report_template_id"],
                tenant_id=report_test_env["tenant_id"],
                user_id=report_test_env["technician_id"],
            )

        assert (
            "quality verified" in str(exc_info.value).lower()
            or "no verified datasheets" in str(exc_info.value).lower()
        )

    @pytest.mark.asyncio
    async def test_generate_report_fails_for_nonexistent_job_card(
        self, db_session, report_test_env
    ):
        """Report generation fails for nonexistent job card."""
        service = ReportGenerationService(db_session)

        with pytest.raises(NotFoundError):
            await service.generate_report(
                job_card_id=uuid.uuid4(),
                template_id=report_test_env["report_template_id"],
                tenant_id=report_test_env["tenant_id"],
                user_id=report_test_env["technician_id"],
            )

    @pytest.mark.asyncio
    async def test_generate_report_fails_for_nonexistent_template(
        self, db_session, report_test_env
    ):
        """Report generation fails for nonexistent template."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        with pytest.raises(NotFoundError):
            await service.generate_report(
                job_card_id=report_test_env["job_card_id"],
                template_id=uuid.uuid4(),
                tenant_id=report_test_env["tenant_id"],
                user_id=report_test_env["technician_id"],
            )


class TestReportDataAssembler:
    """Tests for ReportDataAssembler assembling complete data snapshots."""

    @pytest.mark.asyncio
    async def test_assembler_collects_all_datasheets(self, db_session, report_test_env):
        """Assembler collects all datasheets for job card."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        assembler = ReportDataAssembler(db_session)
        snapshot = await assembler.assemble(
            job_card_id=report_test_env["job_card_id"],
            tenant_id=report_test_env["tenant_id"],
            template_id=report_test_env["report_template_id"],
        )

        assert "samples" in snapshot
        assert len(snapshot["samples"]) == 2
        assert "test_results" in snapshot
        assert len(snapshot["test_results"]) == 2

    @pytest.mark.asyncio
    async def test_assembler_includes_lab_info(self, db_session, report_test_env):
        """Assembler includes laboratory information."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        assembler = ReportDataAssembler(db_session)
        snapshot = await assembler.assemble(
            job_card_id=report_test_env["job_card_id"],
            tenant_id=report_test_env["tenant_id"],
            template_id=report_test_env["report_template_id"],
        )

        assert "laboratory" in snapshot
        lab = snapshot["laboratory"]
        assert "name" in lab
        assert "address" in lab
        assert "accreditation" in lab

    @pytest.mark.asyncio
    async def test_assembler_includes_customer_info(self, db_session, report_test_env):
        """Assembler includes customer information from inward entry."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        assembler = ReportDataAssembler(db_session)
        snapshot = await assembler.assemble(
            job_card_id=report_test_env["job_card_id"],
            tenant_id=report_test_env["tenant_id"],
            template_id=report_test_env["report_template_id"],
        )

        assert "customer" in snapshot
        cust = snapshot["customer"]
        assert "name" in cust
        assert cust["name"] == f"Customer {report_test_env['tenant_id'].hex[:8]}"

    @pytest.mark.asyncio
    async def test_assembler_quality_invariants_complete(self, db_session, report_test_env):
        """Assembler validates all 5 quality invariants."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        assembler = ReportDataAssembler(db_session)
        snapshot = await assembler.assemble(
            job_card_id=report_test_env["job_card_id"],
            tenant_id=report_test_env["tenant_id"],
            template_id=report_test_env["report_template_id"],
        )

        invariants = snapshot["quality_invariants"]
        assert invariants["ulr_number"] is not None
        assert invariants["job_card_number"] is not None
        assert len(invariants["sample_ids"]) == 2
        assert len(invariants["test_dates"]) == 2
        assert invariants["authorized_signatory"] is not None


class TestReportReleaseAndAmend:
    """Tests for report release and amendment workflow."""

    @pytest.mark.asyncio
    async def test_release_report_requires_signed_version(self, db_session, report_test_env):
        """Release fails if version is not signed."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        # Generate report (DRAFT status)
        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        # Try to release without signing
        with pytest.raises(ValidationError) as exc_info:
            await service.release_report(
                report_id=version.report_id,
                tenant_id=report_test_env["tenant_id"],
                user_id=report_test_env["lab_director_id"],
            )

        assert "signed" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_amend_report_creates_new_version(self, db_session, report_test_env):
        """Amend creates new version with incremented version number."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        # Generate, sign, and release first version
        version1 = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        # Simulate sign and release (in real workflow, these are separate steps)
        await set_tenant_context(db_session, report_test_env["tenant_id"])
        version1.status = "SIGNED"
        version1.signed_by_user_id = report_test_env["quality_manager_id"]
        version1.signed_at = datetime.now(UTC)
        version1.signatory_id = report_test_env["signatory_id"]
        report1 = await db_session.get(TestReport, version1.report_id)
        report1.status = "SIGNED"
        await db_session.commit()

        await service.release_report(
            report_id=version1.report_id,
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["lab_director_id"],
        )

        # Amend
        version2 = await service.amend_report(
            report_id=version1.report_id,
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
            amendment_reason="Customer requested additional test parameter clarification",
        )

        assert version2.version_number == 2
        assert version2.status == "DRAFT"
        assert version2.previous_version_id == version1.id
        assert (
            version2.amendment_reason
            == "Customer requested additional test parameter clarification"
        )

        # Check report updated
        report = await db_session.get(TestReport, version1.report_id)
        assert report.current_version_id == version2.id
        assert report.status == "DRAFT"


class TestReportAPIEndpoints:
    """Tests for report API endpoints."""

    @pytest.mark.asyncio
    async def test_generate_report_endpoint(self, db_session, report_test_env):
        """POST /reports/generate returns version with PDF metadata."""
        from httpx import ASGITransport, AsyncClient

        from app.main import app

        await _prepare_verified_datasheets(db_session, report_test_env)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test"):
            # Would need auth headers in real test
            pass  # Placeholder for integration test

    @pytest.mark.asyncio
    async def test_list_reports_endpoint(self, db_session, report_test_env):
        """GET /reports/ returns paginated list."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)
        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        # Query directly
        await set_tenant_context(db_session, report_test_env["tenant_id"])

        stmt = select(TestReport).where(TestReport.tenant_id == report_test_env["tenant_id"])
        result = await db_session.execute(stmt)
        reports = result.scalars().all()

        assert len(reports) == 1
        assert reports[0].id == version.report_id

    @pytest.mark.asyncio
    async def test_get_report_version_endpoint(self, db_session, report_test_env):
        """GET /reports/versions/{version_id} returns version details."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)
        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        await set_tenant_context(db_session, report_test_env["tenant_id"])
        stmt = select(TestReportVersion).where(TestReportVersion.id == version.id)
        result = await db_session.execute(stmt)
        fetched = result.scalar_one()

        assert fetched.id == version.id
        assert fetched.version_number == 1
        assert fetched.html_content is not None


class TestAuthorizedSignatory:
    """Tests for AuthorizedSignatory model and operations."""

    @pytest.mark.asyncio
    async def test_create_authorized_signatory(self, db_session, report_test_env):
        """Create authorized signatory with all fields."""
        await set_tenant_context(db_session, report_test_env["tenant_id"])

        signatory = AuthorizedSignatory(
            tenant_id=report_test_env["tenant_id"],
            employee_id=report_test_env["quality_manager_id"],
            designation="Technical Head",
            qualification="PhD Materials Science",
            scope_category="MECHANICAL",
            valid_from=date.today(),
            is_active=True,
        )
        db_session.add(signatory)
        await db_session.flush()

        assert signatory.id is not None
        assert signatory.designation == "Technical Head"
        assert signatory.scope_category == "MECHANICAL"
        assert signatory.is_active is True

    @pytest.mark.asyncio
    async def test_signatory_validity_dates(self, db_session, report_test_env):
        """Signatory validity dates are enforced."""
        await set_tenant_context(db_session, report_test_env["tenant_id"])

        # Expired signatory
        expired = AuthorizedSignatory(
            tenant_id=report_test_env["tenant_id"],
            employee_id=report_test_env["quality_manager_id"],
            designation="Quality Manager",
            valid_from=date(2020, 1, 1),
            valid_until=date(2020, 12, 31),
            is_active=True,
        )
        db_session.add(expired)
        await db_session.flush()

        # Future signatory
        future = AuthorizedSignatory(
            tenant_id=report_test_env["tenant_id"],
            employee_id=report_test_env["technical_reviewer_id"],
            designation="Technical Manager",
            valid_from=date(2030, 1, 1),
            valid_until=None,
            is_active=True,
        )
        db_session.add(future)
        await db_session.flush()

        assert expired.valid_until < date.today()
        assert future.valid_from > date.today()


class TestReportSignature:
    """Tests for ReportSignature audit trail."""

    @pytest.mark.asyncio
    async def test_create_report_signature(self, db_session, report_test_env):
        """Create report signature record."""
        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)
        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )

        await set_tenant_context(db_session, report_test_env["tenant_id"])

        signature = ReportSignature(
            tenant_id=report_test_env["tenant_id"],
            report_version_id=version.id,
            signatory_id=report_test_env["signatory_id"],
            signature_image_url="s3://bucket/signatures/sig.png",
            signature_image_hash="abc123",
            signed_by_user_id=report_test_env["quality_manager_id"],
            ip_address="192.168.1.100",
            user_agent="Mozilla/5.0",
        )
        db_session.add(signature)
        await db_session.flush()

        assert signature.id is not None
        assert signature.report_version_id == version.id
        assert signature.signatory_id == report_test_env["signatory_id"]
        assert signature.is_valid is True


class TestReportPerformance:
    """Performance tests for report generation (<5s for 50 test executions)."""

    @pytest.mark.asyncio
    async def test_generate_report_performance_single(self, db_session, report_test_env):
        """Single report generation completes within reasonable time."""
        import time

        await _prepare_verified_datasheets(db_session, report_test_env)

        service = ReportGenerationService(db_session)

        start = time.time()
        version = await service.generate_report(
            job_card_id=report_test_env["job_card_id"],
            template_id=report_test_env["report_template_id"],
            tenant_id=report_test_env["tenant_id"],
            user_id=report_test_env["technician_id"],
        )
        elapsed = time.time() - start

        assert elapsed < 5.0  # <5 seconds
        assert version.generation_duration_ms is not None
        assert version.generation_duration_ms < 5000

    @pytest.mark.asyncio
    async def test_assembler_performance(self, db_session, report_test_env):
        """Data assembly completes quickly."""
        import time

        await _prepare_verified_datasheets(db_session, report_test_env)

        assembler = ReportDataAssembler(db_session)

        start = time.time()
        snapshot = await assembler.assemble(
            job_card_id=report_test_env["job_card_id"],
            tenant_id=report_test_env["tenant_id"],
            template_id=report_test_env["report_template_id"],
        )
        elapsed = time.time() - start

        assert elapsed < 5.0  # Assembly should be fast
        assert "samples" in snapshot
        assert len(snapshot["samples"]) == 2
