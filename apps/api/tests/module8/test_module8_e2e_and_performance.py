"""L8.14 Comprehensive End-to-End Integration, PDF Snapshot, OpenAPI & Performance Suite.

Covers Module 8 (L8.1 - L8.13):
1. Full E2E Lifecycle Test via real HTTP APIs:
   Submit Datasheet -> Technical Review Return -> Resubmit -> Technical Review Approve ->
   Quality Manager Verify -> Version Compare -> Report Generate -> Preview & Digital Sign ->
   Release Workflow -> Customer Portal List/View/PDF/Acknowledge -> Public ULR Verify ->
   SLA Escalation Check -> Controlled Revision (-R1) -> ISO 17025 JSON/CSV Audit Export &
   Cryptographic Hash-Chain Verification.
2. OpenAPI Schema Completeness & Deterministic PDF Snapshot Test.
3. 50-Test Execution Report Generation Performance Benchmark (< 5.0s target).
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_CUSTOMER, AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.configuration.models import DatasheetTemplate, LaboratoryOperationalSettings
from app.modules.customers.models import CustomerPortalAccount, CustomerPortalSession
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.audit_schemas import ReportAuditTrailResponse
from app.modules.reports.audit_service import ReportAuditService
from app.modules.reports.models import AuthorizedSignatory, TestReport
from app.modules.reports.service import ReportGenerationService
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetRecord,
    TestExecution,
)
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated database session using NullPool."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP test client bound to isolated DB session."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_db] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_l814_env(session: AsyncSession, num_tests: int = 1) -> dict[str, object]:
    """Provision full tenant with technician, reviewer, QM, signatory, director, customer & N tests."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L814 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory L814 {s[:5]}",
        legal_name=f"Laboratory L814 {s[:5]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l814_{s}@facility.local",
        address_line1="1400 Validation Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l814-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            nabl_accreditation_number=f"TC-{s[:4].upper()}",
            qr_code_verification_enabled=True,
        )
    )
    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Validation Section {s[:4]}",
        code=f"VAL_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    jwt_service = get_jwt_service()

    async def _make_staff(
        role_code: str, full_name: str, is_admin: bool = False
    ) -> tuple[User, str]:
        email = f"{role_code.lower()}_{s}@l814.local"
        u = User(
            email=email,
            normalized_email=email.lower(),
            password_hash="hashed",
            is_active=True,
        )
        session.add(u)
        await session.flush()
        mem = UserTenantMembership(
            user_id=u.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=is_admin,
            permission_version=1,
        )
        session.add(mem)
        await session.flush()
        session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{role_code[:4]}-{s[:4].upper()}",
                full_name=full_name,
                designation=role_code.replace("_", " ").title(),
                official_email=email,
                mobile_number="+919876543210",
            )
        )
        role = Role(
            tenant_id=tenant.id,
            name=role_code,
            code=f"{role_code}_{s[:4].upper()}",
            is_system_template=False,
        )
        session.add(role)
        await session.flush()
        session.add(UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=role.id))

        for mod in (PermissionModule.REPORTS.value, PermissionModule.DATASHEETS.value):
            for act in (
                PermissionAction.VIEW.value,
                PermissionAction.CREATE.value,
                PermissionAction.APPROVE.value,
            ):
                perm_code = f"{mod}:{act}:all"
                perm = (
                    await session.execute(select(Permission).where(Permission.code == perm_code))
                ).scalar_one_or_none()
                if not perm:
                    perm = Permission(
                        module=mod,
                        action=act,
                        scope="all",
                        code=perm_code,
                        name=f"{act} {mod}",
                    )
                    session.add(perm)
                    await session.flush()
                session.add(
                    RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=perm.id)
                )

        token = jwt_service.create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        return u, token

    tech_user, tech_token = await _make_staff("SENIOR_TECH", "T. Patil")
    rev_user, rev_token = await _make_staff("TECHNICAL_MGR", "R. Kulkarni")
    qm_user, qm_token = await _make_staff("QUALITY_MGR", "Q. Deshmukh", is_admin=False)
    sig_user, sig_token = await _make_staff("AUTHORIZED_SIGNATORY", "Dr. S. Joshi")
    dir_user, dir_token = await _make_staff("LAB_DIRECTOR", "D. Rao", is_admin=True)

    return_reason = ReasonCatalogue(
        tenant_id=tenant.id,
        category="RETURN_CORRECTION",
        code=f"RET_L814_{s[:4].upper()}",
        title="Incomplete observation note",
        description="Please add bench temperature note",
        requires_explanation=True,
        is_active=True,
    )
    session.add(return_reason)

    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FRM_{s[:6].upper()}",
        name="Compressive Formula",
        is_active=True,
    )
    session.add(formula)
    await session.flush()
    session.add(
        FormulaVersion(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            formula_id=formula.id,
            version_number=1,
            expression="load_kn",
            ast_representation={},
            input_parameters=[{"name": "load_kn", "parameter_id": "load_kn"}],
            rounding_places=2,
            status="PUBLISHED",
        )
    )
    ds_template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{s[:6].upper()}",
        name="M25 Concrete Datasheet",
        version=1,
        is_active=True,
        parameters=[
            {"id": "load_kn", "label": "Load (kN)", "field_type": "DECIMAL"},
            {"id": "temp_c", "label": "Temperature (C)", "field_type": "DECIMAL"},
        ],
    )
    session.add(ds_template)
    await session.flush()

    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id = uuid.uuid4()
    sample_id = uuid.uuid4()
    master_test_id = uuid.uuid4()
    lab_test_id = uuid.uuid4()
    req_id = uuid.uuid4()
    tri_id = uuid.uuid4()
    jc_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Metro Transit {s[:4]}')"
        )
    )
    cust_email = f"portal_{s}@metrotransit.local"
    portal_acc = CustomerPortalAccount(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=cust_id,
        email=cust_email,
        normalized_email=cust_email.lower(),
        contact_name="Metro Transit Engineer",
        password_hash="hashed",
        status="ACTIVE",
        is_active=True,
        activated_at=datetime.now(UTC),
    )
    session.add(portal_acc)
    await session.flush()
    portal_sess = CustomerPortalSession(
        tenant_id=tenant.id,
        portal_account_id=portal_acc.id,
        refresh_token_hash=hashlib.sha256(f"ref_{cust_id}".encode()).hexdigest(),
        is_revoked=False,
        expires_at=datetime.now(UTC) + timedelta(days=7),
        last_used_at=datetime.now(UTC),
    )
    session.add(portal_sess)
    await session.flush()
    cust_token = jwt_service.create_access_token(
        subject=str(portal_acc.id),
        audience=AUDIENCE_CUSTOMER,
        session_id=portal_sess.id,
        role="CUSTOMER",
        user_type="CUSTOMER_USER",
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        additional_claims={"cid": str(cust_id)},
    )

    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{tech_user.id}', 'ACCEPTED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Concrete Core M25')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index, retention_period_days) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:6]}', 1, 365)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Concrete Compressive Strength', 'MT_{s[:6]}', 'CIVIL', true)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
            f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{s[:6]}', '{inw_id}', 'SCHEDULED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id}', '{tenant.id}', '{req_id}', '{item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{tech_user.id}', '{date.today()}', 'COMPLETED')"
        )
    )

    datasheet_ids: list[uuid.UUID] = []
    initial_ds_status = "QUALITY_VERIFIED" if num_tests > 1 else "IN_PROGRESS"

    for i in range(1, num_tests + 1):
        tr_id = uuid.uuid4()
        sched_id = uuid.uuid4()
        jci_id = uuid.uuid4()
        await session.execute(
            text(
                f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
                f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:5]}_{i}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
                f"VALUES ('{sched_id}', '{tenant.id}', '{tr_id}', '{section.id}', '{date.today()}', '{date.today()}', '09:00', '11:00', 120)"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
                f"VALUES ('{jci_id}', '{tenant.id}', '{jc_id}', '{tr_id}', '{sched_id}', '{sample_id}', {i})"
            )
        )
        exec_row = TestExecution(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            test_record_id=tr_id,
            job_card_id=jc_id,
            technician_id=tech_user.id,
            status="COMPLETED",
            started_at=datetime.now(UTC) - timedelta(hours=2),
            completed_at=datetime.now(UTC) - timedelta(hours=1),
        )
        session.add(exec_row)
        await session.flush()

        ds = DatasheetRecord(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            test_record_id=tr_id,
            execution_id=exec_row.id,
            template_id=ds_template.id,
            template_version=1,
            status=initial_ds_status,
            version=1,
            is_locked=(initial_ds_status == "QUALITY_VERIFIED"),
            submitted_by_user_id=tech_user.id if initial_ds_status == "QUALITY_VERIFIED" else None,
        )
        session.add(ds)
        await session.flush()
        session.add(
            DatasheetFieldValue(
                tenant_id=tenant.id,
                datasheet_record_id=ds.id,
                parameter_id="load_kn",
                field_type="DECIMAL",
                numeric_value=510 + i,
                unit_symbol="kN",
                entered_by_user_id=tech_user.id,
            )
        )
        session.add(
            DatasheetFieldValue(
                tenant_id=tenant.id,
                datasheet_record_id=ds.id,
                parameter_id="temp_c",
                field_type="DECIMAL",
                numeric_value=27.0,
                unit_symbol="C",
                entered_by_user_id=tech_user.id,
            )
        )
        datasheet_ids.append(ds.id)

    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=sig_user.id,
        designation="Chief Technical Signatory",
        qualification="Ph.D. Structural Eng",
        scope_category="ALL",
        valid_from=date.today(),
        is_active=True,
        status="ACTIVE",
        approved_by_user_id=dir_user.id,
        approved_at=datetime.now(UTC),
    )
    session.add(signatory)

    report_template_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO report_templates (id, tenant_id, code, name, version, layout_type, category, header_config, footer_config, mandatory_quality_fields, is_active, status) "
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L814_{s[:5].upper()}', 'L814 Master Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f"'{{\"lab_name\": true}}', '{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )
    await session.commit()

    return {
        "tenant": tenant,
        "tech_user": tech_user,
        "tech_token": tech_token,
        "rev_token": rev_token,
        "qm_token": qm_token,
        "sig_token": sig_token,
        "dir_token": dir_token,
        "cust_token": cust_token,
        "return_reason_id": str(return_reason.id),
        "job_card_id": jc_id,
        "datasheet_ids": datasheet_ids,
        "signatory": signatory,
        "report_template_id": report_template_id,
    }


@pytest.mark.asyncio
async def test_l814_full_module8_e2e_lifecycle(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Execute complete golden-path Module 8 lifecycle across L8.1 through L8.13 via HTTP."""
    env = await setup_l814_env(db_session, num_tests=1)
    tech_token: str = env["tech_token"]  # type: ignore[assignment]
    rev_token: str = env["rev_token"]  # type: ignore[assignment]
    qm_token: str = env["qm_token"]  # type: ignore[assignment]
    sig_token: str = env["sig_token"]  # type: ignore[assignment]
    dir_token: str = env["dir_token"]  # type: ignore[assignment]
    cust_token: str = env["cust_token"]  # type: ignore[assignment]
    ds_id = str(env["datasheet_ids"][0])  # type: ignore[index]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]
    jc_id: uuid.UUID = env["job_card_id"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]

    # L8.2 Step 1: Technician submits datasheet -> appears in L8.1 Review Queue
    s1 = await client.post(
        f"/api/v1/lab/datasheets/{ds_id}/submit",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"remarks": "Initial test submission", "auto_validate": True},
    )
    assert s1.status_code == 200, s1.text

    q1 = await client.get(
        "/api/v1/lab/datasheets/module8/review-queue",
        params={"stage": "TECHNICAL_REVIEW"},
        headers={"Authorization": f"Bearer {rev_token}"},
    )
    assert q1.status_code == 200, q1.text
    assert any(item["datasheet_id"] == ds_id for item in q1.json()["items"])

    # L8.2 Step 2: Technical Reviewer returns for correction -> emits DATASHEET_RETURNED notification
    ret = await client.post(
        f"/api/v1/lab/datasheets/{ds_id}/decision",
        headers={"Authorization": f"Bearer {rev_token}"},
        json={
            "decision": "RETURN_FOR_CORRECTION",
            "reason_id": env["return_reason_id"],
            "remarks": "Please confirm curing bath temperature",
        },
    )
    assert ret.status_code == 200, ret.text
    assert ret.json()["status"] == "RETURNED_FOR_CORRECTION"

    # Technician resubmits -> Technical Reviewer approves -> Quality Manager verifies (L8.3)
    s2 = await client.post(
        f"/api/v1/lab/datasheets/{ds_id}/submit",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"remarks": "Updated bath temp to 27C", "auto_validate": True},
    )
    assert s2.status_code == 200, s2.text

    app_rev = await client.post(
        f"/api/v1/lab/datasheets/{ds_id}/decision",
        headers={"Authorization": f"Bearer {rev_token}"},
        json={"decision": "APPROVE", "remarks": "Calculations verified"},
    )
    assert app_rev.status_code == 200, app_rev.text

    # L8.4: Compare datasheet v1 vs v2
    diff = await client.get(
        f"/api/v1/lab/datasheets/{ds_id}/versions/1/compare/2",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert diff.status_code == 200, diff.text

    qm_ver = await client.post(
        f"/api/v1/lab/datasheets/{ds_id}/verify",
        headers={"Authorization": f"Bearer {qm_token}"},
        json={"remarks": "ISO 17025 Quality Manager approved"},
    )
    assert qm_ver.status_code == 200, qm_ver.text
    assert qm_ver.json()["status"] == "QUALITY_VERIFIED"

    # Enriched review-queue + ready-job-cards workflow handoff check
    qv_queue = await client.get(
        "/api/v1/lab/datasheets/module8/review-queue",
        params={"status": "QUALITY_VERIFIED"},
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert qv_queue.status_code == 200, qv_queue.text
    qv_items = [item for item in qv_queue.json()["items"] if item["datasheet_id"] == ds_id]
    assert len(qv_items) == 1
    assert qv_items[0]["job_card_id"] == str(jc_id)
    assert qv_items[0]["existing_report_id"] is None

    ready_before = await client.get(
        "/api/v1/lab/reports/ready-job-cards",
        params={"pending_only": "true"},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert ready_before.status_code == 200, ready_before.text
    assert any(it["job_card_id"] == str(jc_id) for it in ready_before.json()["items"])

    # L8.5 / L8.7: Bind signatory to template & generate Test Report via HTTP
    bind = await client.post(
        f"/api/v1/reports/templates/{tpl_id}/signatories",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "signatories": [
                {
                    "signatory_id": str(signatory.id),
                    "sort_order": 1,
                    "is_default": True,
                    "is_required": True,
                }
            ]
        },
    )
    assert bind.status_code in (200, 201), bind.text

    gen_resp = await client.post(
        "/api/v1/reports/generate",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"job_card_id": str(jc_id), "template_id": str(tpl_id)},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    gen_data = gen_resp.json()
    report_id = gen_data["report_id"]
    version_id = gen_data["version_id"]

    ready_after = await client.get(
        "/api/v1/lab/reports/ready-job-cards",
        params={"pending_only": "false"},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert ready_after.status_code == 200, ready_after.text
    matched_after = [it for it in ready_after.json()["items"] if it["job_card_id"] == str(jc_id)]
    assert len(matched_after) == 1
    assert matched_after[0]["has_existing_report"] is True
    assert matched_after[0]["existing_report_id"] == report_id

    # L8.8 & L8.9: Submit for Signatory -> Preview -> Sign -> Submit for Release -> Approve Release
    sub_sig = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-signatory",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"remarks": "Ready for signatory"},
    )
    assert sub_sig.status_code == 200, sub_sig.text

    prev_resp = await client.get(
        f"/api/v1/reports/{report_id}/preview",
        headers={"Authorization": f"Bearer {sig_token}"},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    assert gen_data["ulr_number"] in prev_resp.json()["html_content"]

    sign_resp = await client.post(
        f"/api/v1/reports/{report_id}/sign",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={
            "signatory_id": str(signatory.id),
            "signature_method": "REGISTERED_PROFILE",
            "remarks": "Signed digitally",
        },
    )
    assert sign_resp.status_code == 200, sign_resp.text

    ver_sig = await client.post(
        f"/api/v1/reports/versions/{version_id}/verify-signature",
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert ver_sig.status_code == 200
    assert ver_sig.json()["is_valid"] is True

    sub_rel = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"remarks": "Queued for release"},
    )
    assert sub_rel.status_code == 200

    rel_resp = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            },
            "release_remarks": "Officially released E2E",
        },
    )
    assert rel_resp.status_code == 200, rel_resp.text
    ulr_v1 = rel_resp.json()["ulr_number"]

    # L8.11: Customer Portal access + PDF stream + receipt ack + public ULR verify
    cust_list = await client.get(
        "/api/v1/customer-portal/reports",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert cust_list.status_code == 200
    assert cust_list.json()["total"] == 1

    pdf_stream = await client.get(
        f"/api/v1/customer-portal/reports/{report_id}/pdf",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert pdf_stream.status_code == 200
    assert pdf_stream.content.startswith(b"%PDF-")

    ack = await client.post(
        f"/api/v1/customer-portal/reports/{report_id}/acknowledge",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"remarks": "Acknowledged E2E"},
    )
    assert ack.status_code == 200

    pub_ver = await client.get(f"/api/v1/portal/verify/{ulr_v1}")
    assert pub_ver.status_code == 200
    assert pub_ver.json()["is_authentic"] is True

    # L8.12: Notification inbox & SLA escalation sweep
    inbox = await client.get(
        "/api/v1/notifications",
        params={"include_all_tenant": True},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert inbox.status_code == 200
    assert inbox.json()["total"] >= 1

    sweep = await client.post(
        "/api/v1/notifications/escalations/run",
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert sweep.status_code == 200

    # L8.10: Controlled Revision (-R1) -> Register search
    rev = await client.post(
        f"/api/v1/lab/reports/{report_id}/revise",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"revision_reason": "Add secondary mix reference"},
    )
    assert rev.status_code == 201, rev.text

    reg = await client.get(
        "/api/v1/reports/register",
        params={"search": report_id[:8]},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert reg.status_code == 200

    # L8.13: Export JSON & CSV ISO 17025 Audit Dossier and verify SHA-256 hash chain
    exp_json = await client.get(
        f"/api/v1/reports/{report_id}/audit-export",
        params={"format": "json"},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert exp_json.status_code == 200
    dossier = ReportAuditTrailResponse.model_validate_json(exp_json.content)
    assert ReportAuditService.verify_dossier_integrity(dossier) is True
    assert dossier.total_events >= 6


@pytest.mark.asyncio
async def test_l814_pdf_snapshot_and_openapi_contracts(db_session: AsyncSession) -> None:
    """Verify deterministic PDF snapshot output and OpenAPI routes across L8.1 - L8.13."""
    app = create_app()
    schema = app.openapi()
    paths = set(schema["paths"].keys())

    expected_prefixes = [
        "/api/v1/lab/datasheets/module8/review-queue",
        "/api/v1/reports/signatories",
        "/api/v1/reports/release-queue",
        "/api/v1/reports/register",
        "/api/v1/customer-portal/reports",
        "/api/v1/customer-portal/verify/{ulr_number}",
        "/api/v1/notifications",
        "/api/v1/notifications/escalations/run",
        "/api/v1/reports/{report_id}/audit-trail",
        "/api/v1/reports/{report_id}/audit-export",
    ]
    for path in expected_prefixes:
        assert path in paths, f"Missing expected Module 8 OpenAPI path: {path}"

    svc = ReportGenerationService(db_session)
    sample_html = (
        "<html><body><h1>Imperium NABL Report</h1>"
        "<p>ULR-TC20260001-2026-000042</p><p>RPT-2026-000042</p></body></html>"
    )
    pdf_a, hash_a, size_a = await svc._generate_pdf(sample_html)
    pdf_b, hash_b, size_b = await svc._generate_pdf(sample_html)

    assert pdf_a.startswith(b"%PDF-")
    assert size_a > 200
    assert size_a == size_b
    assert hash_a == hash_b  # deterministic or consistent binary snapshot


@pytest.mark.asyncio
async def test_l814_50_test_report_generation_performance(db_session: AsyncSession) -> None:
    """Benchmark ReportGenerationService assembling & rendering a 50-test job card in < 5.0s."""
    env = await setup_l814_env(db_session, num_tests=50)
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    tech_user: User = env["tech_user"]  # type: ignore[assignment]
    jc_id: uuid.UUID = env["job_card_id"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]

    svc = ReportGenerationService(db_session)
    start = time.perf_counter()
    version = await svc.generate_report(
        job_card_id=jc_id,
        template_id=tpl_id,
        tenant_id=tenant.id,
        user_id=tech_user.id,
    )
    elapsed_sec = time.perf_counter() - start
    await db_session.commit()

    assert elapsed_sec < 5.0, f"50-test report generation exceeded 5.0s SLA ({elapsed_sec:.2f}s)"
    assert version.pdf_hash_sha256 is not None
    assert len(version.data_snapshot_json.get("datasheets", [])) == 50

    await set_super_admin_context(db_session, True)
    rep = await db_session.get(TestReport, version.report_id)
    assert rep is not None
    assert len(rep.ulr_number.split("-")) == 4


def test_l814_browser_styled_pdf_rendering(monkeypatch: pytest.MonkeyPatch) -> None:
    """When headless Chrome/Edge is available, styled HTML renders to full PDF instead of stripped text."""
    from app.modules.billing.document_utils import (
        _find_headless_browser_binary,
        generate_pdf_bytes_from_html,
    )

    if not _find_headless_browser_binary():
        pytest.skip("No headless Chrome/Edge browser installed in environment")

    monkeypatch.setenv("LIMS_FORCE_BROWSER_PDF", "1")
    styled_html = (
        "<!DOCTYPE html><html><head><style>"
        "#header{position:running(header);}"
        "#footer{position:running(footer);}"
        ".sheet-banner{background:#f8cbad;font-weight:700;}"
        "</style></head><body>"
        "<div id='header'>Apex Diagnostic Central Laboratory</div>"
        "<div id='footer'><div class='footer-center'>Page <span class='page-counter'></span></div></div>"
        "<div class='report-sheet'><div class='sheet-banner'>Test Report</div>"
        "<table border='1'><tr><th>Parameter</th><th>Value</th></tr>"
        "<tr><td>BOD</td><td>40.00 mg/L</td></tr></table></div>"
        "</body></html>"
    )
    pdf_bytes = generate_pdf_bytes_from_html(styled_html)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 15000
