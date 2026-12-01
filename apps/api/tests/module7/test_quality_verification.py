"""Integration tests for L8.3 Quality Manager Verification API.

Tests quality verification workflow:
- POST /{datasheet_id}/verify: Quality Manager verifies approved datasheet
- GET /{datasheet_id}/test-report-approval: Check test report readiness status

Segregation of duties enforced:
- verifier ≠ submitter
- verifier ≠ technical reviewer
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
from app.core.exceptions import ConflictError, ForbiddenError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.access_control.models import Role, UserRole
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import ReasonCatalogue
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
async def qv_test_env(db_session: AsyncSession) -> dict:
    """Sets up a complete test environment for Quality Verification tests.

    Creates: Tenant, Laboratory, Users (technician, technical_reviewer, quality_manager),
    LaboratorySection, CalculationFormula, DatasheetTemplate, TestExecution, DatasheetRecord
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

    # Create Users: Technician, Other Technician, Technical Reviewer, Quality Manager
    technician = User(
        email=f"technician_{suffix}@facility.local",
        normalized_email=f"technician_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    other_technician = User(
        email=f"other_technician_{suffix}@facility.local",
        normalized_email=f"other_technician_{suffix}@facility.local".lower(),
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
    db_session.add_all([technician, other_technician, technical_reviewer, quality_manager])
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

    # Create UserTenantMemberships with roles for each user
    # First, create system role templates or tenant roles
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
    db_session.add_all(
        [technician_role, technical_manager_role, quality_manager_role, lab_admin_role]
    )
    await db_session.flush()

    # Create UserTenantMembership for technician
    tech_membership = UserTenantMembership(
        user_id=technician.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
    )
    db_session.add(tech_membership)
    await db_session.flush()

    tech_user_role = UserRole(
        tenant_id=tenant.id,
        membership_id=tech_membership.id,
        role_id=technician_role.id,
    )
    db_session.add(tech_user_role)

    # Create UserTenantMembership for other_technician
    other_tech_membership = UserTenantMembership(
        user_id=other_technician.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
    )
    db_session.add(other_tech_membership)
    await db_session.flush()

    other_tech_user_role = UserRole(
        tenant_id=tenant.id,
        membership_id=other_tech_membership.id,
        role_id=technician_role.id,
    )
    db_session.add(other_tech_user_role)

    # Create UserTenantMembership for technical_reviewer
    reviewer_membership = UserTenantMembership(
        user_id=technical_reviewer.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
    )
    db_session.add(reviewer_membership)
    await db_session.flush()

    reviewer_user_role = UserRole(
        tenant_id=tenant.id,
        membership_id=reviewer_membership.id,
        role_id=technical_manager_role.id,
    )
    db_session.add(reviewer_user_role)

    # Create UserTenantMembership for quality_manager
    qm_membership = UserTenantMembership(
        user_id=quality_manager.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
    )
    db_session.add(qm_membership)
    await db_session.flush()

    qm_user_role = UserRole(
        tenant_id=tenant.id,
        membership_id=qm_membership.id,
        role_id=quality_manager_role.id,
    )
    db_session.add(qm_user_role)

    await db_session.flush()

    # Create Calculation Formula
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

    # Create Customer, Inward Entry, Sample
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
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{technician.id}', 'ACCEPTED')"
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

    # Create Test Request and Item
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

    # Create TestRecord
    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )

    # Create Job Card
    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{technician.id}', '{date.today()}', 'ASSIGNED')"
        )
    )

    # Create TestExecution
    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=technician.id,
        status="IN_PROGRESS",
        started_at=datetime.now(UTC),
    )
    db_session.add(execution)
    await db_session.flush()

    # Create DatasheetRecord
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
        submitted_by_user_id=technician.id,
    )
    db_session.add(datasheet)

    # Create ValidationPolicy
    policy = ValidationPolicy(
        tenant_id=tenant.id,
        out_of_range_action="REQUIRE_REASON",
    )
    db_session.add(policy)
    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "technician_id": technician.id,
        "other_technician_id": other_technician.id,
        "technical_reviewer_id": technical_reviewer.id,
        "quality_manager_id": quality_manager.id,
        "template_id": template.id,
        "datasheet_id": datasheet.id,
        "test_record_id": tr_id,
        "execution_id": execution.id,
        "return_reason_id": return_reason.id,
        "formula_id": formula.id,
    }


class TestQualityVerificationEndpoint:
    """Tests for POST /{datasheet_id}/verify endpoint."""

    @pytest.mark.asyncio
    async def test_quality_manager_can_verify_approved_datasheet(self, db_session, qv_test_env):
        """Quality Manager successfully verifies an APPROVED datasheet."""
        # 1. Save draft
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )

        # 2. Run calculation
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        # 3. Submit datasheet
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        # 4. Technical reviewer approves
        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )
        await db_session.commit()

        # 5. Quality Manager verifies
        result = await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks="Verified for test report generation"),
        )

        assert result.status == "QUALITY_VERIFIED"
        assert result.entity_type == "TEST_REPORT"
        assert result.datasheet_id == qv_test_env["datasheet_id"]

        # 6. Verify datasheet status updated
        await set_tenant_context(db_session, qv_test_env["tenant_id"])
        ds = await db_session.get(DatasheetRecord, qv_test_env["datasheet_id"])
        assert ds is not None
        assert ds.status == "QUALITY_VERIFIED"

    @pytest.mark.asyncio
    async def test_verification_rejects_submitted_not_approved(self, db_session, qv_test_env):
        """Verification fails if datasheet is in SUBMITTED status (not yet APPROVED)."""
        # 1. Submit datasheet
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await db_session.commit()

        # 2. Try to verify in SUBMITTED status
        with pytest.raises(ConflictError) as exc_info:
            await SubmissionService.verify_datasheet(
                db=db_session,
                tenant_id=qv_test_env["tenant_id"],
                datasheet_id=qv_test_env["datasheet_id"],
                user_id=qv_test_env["quality_manager_id"],
                payload=QualityVerificationRequest(remarks=None),
            )

        assert "Cannot be quality-verified" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_verification_rejects_verifier_being_submitter(self, db_session, qv_test_env):
        """Verification fails due to segregation of duties: verifier ≠ submitter."""
        # 1. Submit and approve datasheet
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )
        await db_session.commit()

        # 2. Technician (submitter) tries to verify
        with pytest.raises(ForbiddenError) as exc_info:
            await SubmissionService.verify_datasheet(
                db=db_session,
                tenant_id=qv_test_env["tenant_id"],
                datasheet_id=qv_test_env["datasheet_id"],
                user_id=qv_test_env["technician_id"],  # Same as submitter
                payload=QualityVerificationRequest(remarks="Self verification"),
            )

        assert "Segregation of duties violation" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_verification_rejects_verifier_being_technical_reviewer(
        self, db_session, qv_test_env
    ):
        """Verification fails due to segregation of duties: verifier ≠ technical reviewer."""
        # 1. Submit and approve datasheet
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )
        await db_session.commit()

        # 2. Technical reviewer (approver) tries to verify
        with pytest.raises(ForbiddenError) as exc_info:
            await SubmissionService.verify_datasheet(
                db=db_session,
                tenant_id=qv_test_env["tenant_id"],
                datasheet_id=qv_test_env["datasheet_id"],
                user_id=qv_test_env["technical_reviewer_id"],  # Same as reviewer
                payload=QualityVerificationRequest(remarks=None),
            )

        assert "Segregation of duties violation" in str(exc_info.value)
        assert "approved technically" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_non_manager_cannot_verify(self, db_session, qv_test_env):
        """Verification fails: only Quality Managers, Technical Managers, or Lab Admin can verify."""
        # 1. Submit and approve datasheet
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )
        await db_session.commit()

        # 2. Technician (regular user, not manager, not submitter) tries to verify
        with pytest.raises(ForbiddenError) as exc_info:
            await SubmissionService.verify_datasheet(
                db=db_session,
                tenant_id=qv_test_env["tenant_id"],
                datasheet_id=qv_test_env["datasheet_id"],
                user_id=qv_test_env["other_technician_id"],
                payload=QualityVerificationRequest(remarks=None),
            )

        assert "Only Quality Managers" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_verification_appends_to_submission_history(self, db_session, qv_test_env):
        """Quality verification appends proper record to submission history."""
        # 1. Submit, approve, and verify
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks="Verified for QAQC"),
        )
        await db_session.commit()

        # 2. Check history was appended
        await set_tenant_context(db_session, qv_test_env["tenant_id"])
        history_stmt = (
            select(DatasheetSubmissionHistory)
            .where(
                DatasheetSubmissionHistory.datasheet_record_id == qv_test_env["datasheet_id"],
            )
            .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
            .limit(2)
        )
        histories = (await db_session.execute(history_stmt)).scalars().all()

        assert len(histories) >= 2  # At least approve and quality_verified
        assert histories[0].action == "QUALITY_VERIFIED"
        assert histories[0].remarks == "Verified for QAQC"


class TestTestReportApprovalEndpoint:
    """Tests for GET /{datasheet_id}/test-report-approval endpoint."""

    @pytest.mark.asyncio
    async def test_returns_approval_status_when_verified(self, db_session, qv_test_env):
        """Returns correct test report approval status for verified datasheet."""
        # 1. Submit, approve, and verify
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks="Verified for report generation"),
        )
        await db_session.commit()

        # 2. Check approval status
        result = await SubmissionService.get_test_report_approval(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
        )

        assert result.test_record_id == qv_test_env["test_record_id"]
        assert result.status == "QUALITY_VERIFIED"
        assert result.test_report_ready is True
        assert result.approved_at is not None
        assert result.approved_by_user_id == qv_test_env["quality_manager_id"]

    @pytest.mark.asyncio
    async def test_returns_not_ready_when_not_verified(self, db_session, qv_test_env):
        """Returns test_report_ready=False for APPROVED but not QUALITY_VERIFIED datasheet."""
        # 1. Submit and approve only (no quality verification)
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )
        await db_session.commit()

        # 2. Check approval status - should be APPROVED but not QUALITY_VERIFIED
        result = await SubmissionService.get_test_report_approval(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
        )

        assert result.status == "APPROVED"
        assert result.test_report_ready is False
        assert result.approved_at is None
        assert result.approved_by_user_id is None


class TestFormulaApprovalTestReportEntityType:
    """Tests for FormulaApproval entity_type TEST_REPORT functionality."""

    @pytest.mark.asyncio
    async def test_formula_approval_has_correct_entity_type(self, db_session, qv_test_env):
        """FormulaApproval record has entity_type=TEST_REPORT."""
        from app.modules.formulas.models import FormulaApproval

        # 1. Submit, approve, and verify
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks=None),
        )
        await db_session.commit()

        # 2. Verify FormulaApproval was created
        await set_tenant_context(db_session, qv_test_env["tenant_id"])
        fa_stmt = select(FormulaApproval).where(
            FormulaApproval.datasheet_record_id == qv_test_env["datasheet_id"],
            FormulaApproval.entity_type == "TEST_REPORT",
        )
        fa_rec = (await db_session.execute(fa_stmt)).scalars().first()

        assert fa_rec is not None
        assert fa_rec.entity_type == "TEST_REPORT"
        assert fa_rec.datasheet_record_id == qv_test_env["datasheet_id"]

    @pytest.mark.asyncio
    async def test_formula_approval_datasheet_record_id_set(self, db_session, qv_test_env):
        """FormulaApproval.datasheet_record_id is populated for TEST_REPORT entity."""
        from app.modules.formulas.models import FormulaApproval

        # 1. Submit, approve, and verify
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks=None),
        )
        await db_session.commit()

        # 2. Verify datasheet_record_id is set
        await set_tenant_context(db_session, qv_test_env["tenant_id"])
        fa_stmt = select(FormulaApproval).where(
            FormulaApproval.datasheet_record_id == qv_test_env["datasheet_id"],
            FormulaApproval.entity_type == "TEST_REPORT",
        )
        fa_rec = (await db_session.execute(fa_stmt)).scalars().first()

        assert fa_rec is not None
        assert fa_rec.datasheet_record_id == qv_test_env["datasheet_id"]
        assert fa_rec.tenant_id == qv_test_env["tenant_id"]
        assert fa_rec.stage == "VERIFIED"

    @pytest.mark.asyncio
    async def test_formula_approval_action_by_user_set(self, db_session, qv_test_env):
        """FormulaApproval.action_by_user_id is set to the quality manager who verified."""
        from app.modules.formulas.models import FormulaApproval

        # 1. Submit, approve, and verify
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
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
            payload=p,
        )
        await CalculationService.calculate_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )
        await SubmissionService.submit_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technician_id"],
        )

        await SubmissionService.technical_review_decision(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["technical_reviewer_id"],
            payload=TechnicalReviewDecisionRequest(
                decision=TechnicalReviewDecision.APPROVE,
                remarks="Results within specification limits",
            ),
            is_supervisor=True,
        )

        await SubmissionService.verify_datasheet(
            db=db_session,
            tenant_id=qv_test_env["tenant_id"],
            datasheet_id=qv_test_env["datasheet_id"],
            user_id=qv_test_env["quality_manager_id"],
            payload=QualityVerificationRequest(remarks="QMV signed off"),
        )
        await db_session.commit()

        # 2. Verify action_by_user_id
        await set_tenant_context(db_session, qv_test_env["tenant_id"])
        fa_stmt = select(FormulaApproval).where(
            FormulaApproval.datasheet_record_id == qv_test_env["datasheet_id"],
            FormulaApproval.entity_type == "TEST_REPORT",
        )
        fa_rec = (await db_session.execute(fa_stmt)).scalars().first()

        assert fa_rec is not None
        assert fa_rec.action_by_user_id == qv_test_env["quality_manager_id"]
        assert fa_rec.remarks == "QMV signed off"
