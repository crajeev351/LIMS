"""Integration & API tests for Module 8 Part L8.13 — Audit Trail & Compliance Export.

Verifies:
1. Metadata endpoint returns dynamic JSON/CSV formats, audit categories & SHA-256 algorithm.
2. Full ISO 17025 traceability dossier (GET /reports/{id}/audit-trail) aggregates:
   - InwardStatusHistory & InwardAcceptanceRecord
   - DatasheetSubmissionHistory, FormulaApproval, TestEquipmentUsage & TestDeviationRecord
   - TestReportVersion, ReportSignature & ConfigurationAuditLog
   - ReportDeliveryLog & TestingAuditLog
3. Cryptographic hash-chain tamper-evidence:
   - ReportAuditService.verify_dossier_integrity(dossier) returns True on untampered output.
   - Modifying any event field or timestamp causes hash-chain verification to fail.
4. Compliance export downloads (GET /reports/{id}/audit-export?format=json|csv):
   - Emits attachment headers + X-Audit-Bundle-SHA256 & X-Audit-Tail-Hash.
   - Records TestingAuditLog AUDIT_TRAIL_EXPORTED_* event inside the dossier.
5. Cross-tenant isolation strictly blocks unauthorized tenant access (404).
"""

from __future__ import annotations

import csv
import io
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
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.configuration.models import DatasheetTemplate, LaboratoryOperationalSettings
from app.modules.equipment.models import Instrument
from app.modules.formulas.models import CalculationFormula, FormulaApproval, FormulaVersion
from app.modules.inward.models import InwardAcceptanceRecord, InwardStatusHistory
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.audit_schemas import ReportAuditTrailResponse
from app.modules.reports.audit_service import ReportAuditService
from app.modules.reports.models import AuthorizedSignatory
from app.modules.reports.service import ReportGenerationService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    DatasheetRecordVersion,
    DatasheetSubmissionHistory,
    TestDeviationRecord,
    TestEquipmentUsage,
    TestExecution,
    TestingAuditLog,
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


async def setup_l813_env(session: AsyncSession, tag: str = "A") -> dict[str, object]:
    """Provision full inward -> equipment -> deviation -> datasheet -> report lifecycle chain."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L813 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory L813 {tag} {s[:4]}",
        legal_name=f"Laboratory L813 {tag} {s[:4]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l813_{tag.lower()}_{s}@facility.local",
        address_line1="1300 Compliance Alley",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l813-{tag.lower()}-{s}",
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
        name=f"Audit Lab {s[:4]}",
        code=f"AUD_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    jwt_service = get_jwt_service()

    async def _make_staff(prefix: str, full_name: str) -> tuple[User, str]:
        email = f"{prefix}_{s}@l813.local"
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
            is_initial_admin=(prefix == "director"),
            permission_version=1,
        )
        session.add(mem)
        await session.flush()
        session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{prefix[:3].upper()}-{s[:4].upper()}",
                full_name=full_name,
                designation=prefix.title(),
                official_email=email,
                mobile_number="+919876543210",
            )
        )
        role = Role(
            tenant_id=tenant.id,
            name=f"{prefix} Role",
            code=f"{prefix.upper()}_{s[:4].upper()}",
            is_system_template=False,
        )
        session.add(role)
        await session.flush()
        session.add(UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=role.id))
        for act in (
            PermissionAction.VIEW.value,
            PermissionAction.CREATE.value,
            PermissionAction.APPROVE.value,
        ):
            perm_code = f"{PermissionModule.REPORTS.value}:{act}:all"
            perm = (
                await session.execute(select(Permission).where(Permission.code == perm_code))
            ).scalar_one_or_none()
            if not perm:
                perm = Permission(
                    module=PermissionModule.REPORTS.value,
                    action=act,
                    scope="all",
                    code=perm_code,
                    name=f"{act} {PermissionModule.REPORTS.value}",
                )
                session.add(perm)
                await session.flush()
            session.add(RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=perm.id))

        token = jwt_service.create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        return u, token

    author_user, author_token = await _make_staff("author", "K. Menon")
    signatory_user, signatory_token = await _make_staff("signatory", "Dr. A. Gokhale")
    director_user, director_token = await _make_staff("director", "V. Deshpande")

    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FRM_{s[:6].upper()}",
        name="CBR Formula",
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
            input_parameters=[],
            rounding_places=2,
            status="PUBLISHED",
        )
    )
    ds_template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{s[:6].upper()}",
        name="CBR Datasheet",
        version=1,
        is_active=True,
        parameters=[{"id": "load_kn", "label": "Load (kN)", "field_type": "DECIMAL"}],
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
    tr_id = uuid.uuid4()
    sched_id = uuid.uuid4()
    jc_id = uuid.uuid4()
    jci_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'InfraBridge {tag}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{author_user.id}', 'ACCEPTED')"
        )
    )
    session.add(
        InwardStatusHistory(
            tenant_id=tenant.id,
            inward_entry_id=inw_id,
            previous_status="DRAFT",
            new_status="ACCEPTED",
            changed_by_id=author_user.id,
            reason="Sample seals intact at intake",
        )
    )
    session.add(
        InwardAcceptanceRecord(
            tenant_id=tenant.id,
            inward_entry_id=inw_id,
            reviewed_by_id=director_user.id,
            decision="ACCEPTED",
            remarks="Specimen complies with IS 2720",
        )
    )

    await session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Subgrade Soil')"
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
            f"VALUES ('{master_test_id}', 'California Bearing Ratio', 'MT_{s[:6]}', 'GEOTECH', true)"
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
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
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
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{author_user.id}', '{date.today()}', 'COMPLETED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id}', '{tenant.id}', '{jc_id}', '{tr_id}', '{sched_id}', '{sample_id}', 1)"
        )
    )

    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=author_user.id,
        status="COMPLETED",
        started_at=datetime.now(UTC) - timedelta(hours=3),
        completed_at=datetime.now(UTC) - timedelta(hours=2),
    )
    session.add(execution)
    await session.flush()

    instrument = Instrument(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        instrument_id=f"INST_{s[:5].upper()}",
        name="CBR Loading Frame 50kN",
        serial_number=f"SN-{s[:6]}",
        status="ACTIVE",
        is_active=True,
    )
    session.add(instrument)
    await session.flush()

    session.add(
        TestEquipmentUsage(
            tenant_id=tenant.id,
            execution_id=execution.id,
            instrument_id=instrument.id,
            instrument_name=instrument.name,
            serial_number=instrument.serial_number,
            calibration_status_at_test="VALID",
            calibration_valid_until=datetime.now(UTC) + timedelta(days=180),
            is_calibration_valid=True,
            override_applied=False,
            recorded_by_user_id=author_user.id,
        )
    )

    ds = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        execution_id=execution.id,
        template_id=ds_template.id,
        template_version=1,
        status="QUALITY_VERIFIED",
        version=1,
        is_locked=True,
        submitted_at=datetime.now(UTC) - timedelta(hours=2),
        approved_at=datetime.now(UTC) - timedelta(hours=1),
        submitted_by_user_id=author_user.id,
        approved_by_user_id=signatory_user.id,
    )
    session.add(ds)
    await session.flush()

    session.add(
        DatasheetRecordVersion(
            tenant_id=tenant.id,
            datasheet_record_id=ds.id,
            version_number=1,
            field_values_snapshot=[{"field_id": "load_kn", "value": 42.5}],
            observations_snapshot=[],
            submitted_by_user_id=author_user.id,
            submitted_at=datetime.now(UTC) - timedelta(hours=2),
            submission_remarks="Initial bench reading verified",
        )
    )
    session.add(
        DatasheetSubmissionHistory(
            tenant_id=tenant.id,
            datasheet_record_id=ds.id,
            action="SUBMIT",
            from_status="IN_PROGRESS",
            to_status="SUBMITTED",
            action_by_user_id=author_user.id,
            remarks="Ready for technical review",
        )
    )
    session.add(
        FormulaApproval(
            tenant_id=tenant.id,
            entity_type="TEST_REPORT",
            datasheet_record_id=ds.id,
            stage="VERIFIED",
            action_by_user_id=director_user.id,
            remarks="Quality Manager cleared for report generation",
        )
    )
    session.add(
        TestDeviationRecord(
            tenant_id=tenant.id,
            execution_id=execution.id,
            datasheet_record_id=ds.id,
            deviation_type="PROCEDURE_DEVIATION",
            severity="LOW",
            description="Extended soaking by 15 minutes",
            affected_parameter_id="load_kn",
            observed_value="42.5",
            expected_range="40-45",
            is_approved=True,
            reported_by_user_id=author_user.id,
        )
    )
    session.add(
        TestingAuditLog(
            tenant_id=tenant.id,
            entity_type="DATASHEET",
            entity_id=ds.id,
            action="DATASHEET_LOCKED",
            performed_by_user_id=author_user.id,
            details={"load_kn": 42.5},
        )
    )

    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=signatory_user.id,
        designation="Senior Geotechnical Signatory",
        qualification="M.Tech.",
        scope_category="ALL",
        valid_from=date.today(),
        is_active=True,
        status="ACTIVE",
        approved_by_user_id=director_user.id,
        approved_at=datetime.now(UTC),
    )
    session.add(signatory)

    report_template_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO report_templates (id, tenant_id, code, name, version, layout_type, category, header_config, footer_config, mandatory_quality_fields, is_active, status) "
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L813_{s[:5].upper()}', 'L813 Audit Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f"'{{\"lab_name\": true}}', '{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )
    await session.flush()

    gen = ReportGenerationService(session)
    ver = await gen.generate_report(
        tenant_id=tenant.id,
        job_card_id=jc_id,
        template_id=report_template_id,
        user_id=author_user.id,
    )
    await session.commit()

    return {
        "tenant": tenant,
        "author_token": author_token,
        "signatory": signatory,
        "signatory_token": signatory_token,
        "director_token": director_token,
        "report_id": str(ver.report_id),
        "sample_number": f"SMP_{s[:6]}",
        "inward_number": f"INW_{s[:6]}",
    }


@pytest.mark.asyncio
async def test_l813_metadata_and_complete_audit_trail_hash_chain(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify full cross-module ISO 17025 audit trail aggregation and tamper-evident hash chain."""
    env = await setup_l813_env(db_session, tag="A")
    report_id: str = env["report_id"]  # type: ignore[assignment]
    author_token: str = env["author_token"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]
    sig_token: str = env["signatory_token"]  # type: ignore[assignment]
    dir_token: str = env["director_token"]  # type: ignore[assignment]

    # Metadata check
    meta_resp = await client.get(
        "/api/v1/reports/audit-export/metadata/options",
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert meta_resp.status_code == 200, meta_resp.text
    meta = meta_resp.json()
    assert meta["hash_chain_algorithm"] == "SHA-256"
    assert {f["code"] for f in meta["export_formats"]} == {"JSON", "CSV"}
    assert len(meta["audit_source_categories"]) == 5

    # Advance report through signature and release to generate rich lifecycle events
    r1 = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-signatory",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"remarks": "Ready for signatory"},
    )
    assert r1.status_code == 200
    r2 = await client.post(
        f"/api/v1/reports/{report_id}/sign",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"signatory_id": str(signatory.id), "signature_method": "REGISTERED_PROFILE"},
    )
    assert r2.status_code == 200
    r3 = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"remarks": "Signed"},
    )
    assert r3.status_code == 200
    r4 = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            }
        },
    )
    assert r4.status_code == 200

    # Fetch aggregated audit trail
    trail_resp = await client.get(
        f"/api/v1/lab/reports/{report_id}/audit-trail",
        params={"include_snapshots": True},
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert trail_resp.status_code == 200, trail_resp.text
    dossier = ReportAuditTrailResponse.model_validate(trail_resp.json())

    assert dossier.customer_name == "InfraBridge A"
    assert env["sample_number"] in dossier.sample_numbers
    assert env["inward_number"] in dossier.inward_numbers
    assert len(dossier.versions) == 1
    assert len(dossier.signatures) == 1
    assert len(dossier.datasheets) == 1
    assert len(dossier.equipment_usages) == 1
    assert len(dossier.deviations) == 1
    assert len(dossier.deliveries) >= 1

    sources_seen = {ev.source_table for ev in dossier.timeline}
    assert {
        "inward_status_history",
        "inward_acceptance_records",
        "datasheet_submission_history",
        "formula_approvals",
        "testing_audit_logs",
        "test_report_versions",
        "report_signatures",
        "configuration_audit_logs",
        "report_delivery_logs",
    } <= sources_seen

    # Verify cryptographic SHA-256 hash chain passes cleanly
    assert ReportAuditService.verify_dossier_integrity(dossier) is True

    # Tamper detection: alter summary of 1 timeline event -> integrity check MUST fail
    tampered = dossier.model_copy(deep=True)
    tampered.timeline[0].summary = "TAMPERED AUDIT SUMMARY"
    assert ReportAuditService.verify_dossier_integrity(tampered) is False


@pytest.mark.asyncio
async def test_l813_compliance_exports_and_cross_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify downloadable JSON/CSV exports, manifest headers, and strict tenant isolation."""
    env_a = await setup_l813_env(db_session, tag="EA")
    env_b = await setup_l813_env(db_session, tag="EB")

    report_a_id: str = env_a["report_id"]  # type: ignore[assignment]
    dir_token_a: str = env_a["director_token"]  # type: ignore[assignment]
    dir_token_b: str = env_b["director_token"]  # type: ignore[assignment]

    # JSON export download + header verification
    json_dl = await client.get(
        f"/api/v1/reports/{report_a_id}/audit-export",
        params={"format": "json"},
        headers={"Authorization": f"Bearer {dir_token_a}"},
    )
    assert json_dl.status_code == 200, json_dl.text
    assert json_dl.headers["content-type"].startswith("application/json")
    assert "_iso17025_audit_trail.json" in json_dl.headers["content-disposition"]
    bundle_sha = json_dl.headers["x-audit-bundle-sha256"]
    assert len(bundle_sha) == 64

    exported_dossier = ReportAuditTrailResponse.model_validate_json(json_dl.content)
    assert exported_dossier.bundle_sha256 == bundle_sha
    assert ReportAuditService.verify_dossier_integrity(exported_dossier) is True
    assert any(ev.action == "AUDIT_TRAIL_EXPORTED_JSON" for ev in exported_dossier.timeline)

    # CSV export download + integrity manifest row verification
    csv_dl = await client.get(
        f"/api/v1/lab/reports/{report_a_id}/audit-export",
        params={"format": "csv"},
        headers={"Authorization": f"Bearer {dir_token_a}"},
    )
    assert csv_dl.status_code == 200, csv_dl.text
    assert csv_dl.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(csv_dl.text)))
    assert rows[0][0] == "sequence"
    assert rows[-1][0] == "INTEGRITY_SEAL"
    assert rows[-1][11] == csv_dl.headers["x-audit-bundle-sha256"]

    # Cross-tenant isolation: Tenant B cannot inspect or export Tenant A's report
    cross_trail = await client.get(
        f"/api/v1/reports/{report_a_id}/audit-trail",
        headers={"Authorization": f"Bearer {dir_token_b}"},
    )
    assert cross_trail.status_code == 404
    cross_export = await client.get(
        f"/api/v1/reports/{report_a_id}/audit-export",
        headers={"Authorization": f"Bearer {dir_token_b}"},
    )
    assert cross_export.status_code == 404
