"""Integration & API tests for Module 8 Part L8.8 — Report Preview & Digital Signature Capture.

Verifies:
1. Dynamic preview watermark & signature capture config options.
2. Live HTML preview (POST /reports/preview) renders real job-card & datasheet content
   without persisting TestReport rows or consuming ULR NumberingService sequences.
3. Preview of existing DRAFT/SIGNED report versions (GET /reports/{id}/preview & /versions/{id}/preview).
4. RBAC & identity enforcement: unauthorized user (403), signatory identity mismatch (403),
   revoked signatory blocked (400), spoofed drawn signature rejected (400).
5. Authorized signatory digital signature capture (DRAWN_PAD + STORED_PROFILE) creates
   cryptographically bound ReportSignature (document_hash_sha256 + HMAC signature_digest),
   updates version/report status to SIGNED, logs ConfigurationAuditLog, and records IP/UA.
6. Cryptographic verification detects tampering (HASH_MISMATCH) and subsequent signatory revocation
   (SIGNATORY_REVOKED).
7. Amended revisions start in DRAFT without inherited signatures, requiring fresh authorization.
8. Cross-tenant isolation (404 across tenants).
"""

from __future__ import annotations

import base64
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime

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
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    DatasheetTemplate,
    NumberingSequence,
)
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.models import (
    AuthorizedSignatory,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.service import ReportGenerationService
from app.modules.reports.signatory_service import SignatoryService
from app.modules.testing_execution.models import DatasheetRecord, TestExecution
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)

# Minimal valid 1x1 PNG (68 bytes)
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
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


async def setup_l88_environment(session: AsyncSession, prefix: str = "L88") -> dict[str, object]:
    """Provision lab, tenant, generator user, signatory user, director user, verified datasheet & job card."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L88 Testing Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix} {s[:5]}",
        legal_name=f"Laboratory {prefix} {s[:5]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l88_{s}@facility.local",
        address_line1="880 Quality Assurance Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l88-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Concrete Testing {s[:4]}",
        code=f"SEC_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    async def _make_user(
        role_prefix: str, full_name: str, actions: tuple[str, ...]
    ) -> tuple[User, str]:
        email = f"{role_prefix.lower()}_{s}@facility.local"
        u = User(
            email=email,
            normalized_email=email.lower(),
            password_hash="mock_hash",
            is_active=True,
        )
        session.add(u)
        await session.flush()
        mem = UserTenantMembership(
            user_id=u.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=False,
            permission_version=1,
        )
        session.add(mem)
        await session.flush()
        session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{role_prefix[:3].upper()}-{s[:5].upper()}",
                full_name=full_name,
                designation=role_prefix,
                official_email=email,
                mobile_number="+919876543210",
            )
        )
        role = Role(
            tenant_id=tenant.id,
            name=role_prefix,
            code=f"{role_prefix.upper()}_{s[:5].upper()}",
            is_system_template=False,
        )
        session.add(role)
        await session.flush()
        session.add(UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=role.id))

        for act in actions:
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

        token = get_jwt_service().create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        return u, token

    tech_user, tech_token = await _make_user(
        "Technician",
        f"Tech {prefix}",
        (PermissionAction.VIEW.value,),
    )
    qm_user, qm_token = await _make_user(
        "Quality Manager",
        f"Dr. Signatory {prefix}",
        (
            PermissionAction.VIEW.value,
            PermissionAction.CREATE.value,
            PermissionAction.APPROVE.value,
        ),
    )
    director_user, director_token = await _make_user(
        "Lab Director",
        f"Director {prefix}",
        (
            PermissionAction.VIEW.value,
            PermissionAction.CREATE.value,
            PermissionAction.APPROVE.value,
        ),
    )

    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{s[:6].upper()}",
        name="Compressive Strength",
        is_active=True,
    )
    session.add(formula)
    await session.flush()

    formula_version = FormulaVersion(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        formula_id=formula.id,
        version_number=1,
        expression="(load_kn * 1000) / area_mm2",
        ast_representation={},
        input_parameters=[{"name": "load_kn", "data_type": "DECIMAL", "required": True}],
        rounding_places=2,
        status="PUBLISHED",
    )
    session.add(formula_version)

    ds_template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{s[:6].upper()}",
        name="Concrete Cube Datasheet",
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
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Apex Constructions {prefix}')"
        )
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
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Concrete Cube 150mm')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:6]}_1', 1)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Compressive Strength', 'MT_{s[:6]}', 'MECHANICAL', true)"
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
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}_1', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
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
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{tech_user.id}', '{date.today()}', 'COMPLETED')"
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
        technician_id=tech_user.id,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    session.add(execution)
    await session.flush()

    datasheet = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        execution_id=execution.id,
        template_id=ds_template.id,
        template_version=1,
        status="QUALITY_VERIFIED",
        version=1,
        is_locked=True,
        submitted_by_user_id=tech_user.id,
    )
    session.add(datasheet)

    # Active signatory WITHOUT initial signature URL -> initial report generates in DRAFT status
    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=qm_user.id,
        designation="Quality Manager",
        qualification="M.Tech Structural Engineering",
        scope_category="ALL",
        digital_signature_url=None,
        digital_signature_hash=None,
        valid_from=date.today(),
        valid_until=None,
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
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L88_{s[:5].upper()}', 'L88 Preview Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f'\'{{"lab_name": true, "lab_address": true}}\', '
            f"'{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )

    await session.commit()
    return {
        "lab": lab,
        "tenant": tenant,
        "tech_user": tech_user,
        "tech_token": tech_token,
        "qm_user": qm_user,
        "qm_token": qm_token,
        "director_user": director_user,
        "director_token": director_token,
        "job_card_id": jc_id,
        "report_template_id": report_template_id,
        "signatory": signatory,
    }


@pytest.mark.asyncio
async def test_live_preview_without_ulr_or_report_mutation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await setup_l88_environment(db_session, prefix="PREV")
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    qm_token: str = env["qm_token"]  # type: ignore[assignment]
    headers = {"Authorization": f"Bearer {qm_token}"}

    # 1. Dynamic metadata options
    cfg_resp = await client.get("/api/v1/reports/signature-config/options", headers=headers)
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert any(w["code"] == "DRAFT_PREVIEW" for w in cfg["preview_watermarks"])
    assert any(m["code"] == "DRAWN_PAD" for m in cfg["capture_modes"])
    assert len(cfg["eligible_signatories"]) == 1

    # 2. Live non-persistent HTML preview
    prev_resp = await client.post(
        "/api/v1/lab/reports/preview",
        headers=headers,
        json={
            "job_card_id": str(env["job_card_id"]),
            "template_id": str(env["report_template_id"]),
            "watermark_code": "SIGNATORY_REVIEW",
            "include_draft_watermark": True,
        },
    )
    assert prev_resp.status_code == 200, prev_resp.text
    preview = prev_resp.json()
    assert preview["mode"] == "LIVE_DRAFT_PREVIEW"
    assert preview["status"] == "PREVIEW"
    assert preview["ulr_number"].startswith("PREVIEW-ULR-")
    assert "SIGNATORY REVIEW COPY" in preview["html_content"]
    assert "Apex Constructions PREV" in preview["html_content"]
    assert "Dr. Signatory PREV" in preview["html_content"]

    # 3. Verify zero persisted TestReports and zero NumberingSequence rows consumed
    await set_super_admin_context(db_session, True)
    reports = (
        (await db_session.execute(select(TestReport).where(TestReport.tenant_id == tenant.id)))
        .scalars()
        .all()
    )
    assert len(reports) == 0

    seqs = (
        (
            await db_session.execute(
                select(NumberingSequence).where(
                    NumberingSequence.tenant_id == tenant.id,
                    NumberingSequence.entity_type == "REPORT",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(seqs) == 0


@pytest.mark.asyncio
async def test_digital_signature_capture_verification_tamper_and_amendment_flow(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await setup_l88_environment(db_session, prefix="SIGN")
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    tech_user: User = env["tech_user"]  # type: ignore[assignment]
    tech_token: str = env["tech_token"]  # type: ignore[assignment]
    qm_token: str = env["qm_token"]  # type: ignore[assignment]
    director_user: User = env["director_user"]  # type: ignore[assignment]
    director_token: str = env["director_token"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]
    jc_id: uuid.UUID = env["job_card_id"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]

    # Generate initial DRAFT report via ReportGenerationService by director_user
    gen_svc = ReportGenerationService(db_session)
    v1 = await gen_svc.generate_report(
        job_card_id=jc_id,
        template_id=tpl_id,
        tenant_id=tenant.id,
        user_id=director_user.id,
    )
    await db_session.commit()
    assert v1.status == "DRAFT"

    # Preview generated DRAFT report
    draft_prev = await client.get(
        f"/api/v1/reports/{v1.report_id}/preview?watermark_code=DRAFT_PREVIEW",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert draft_prev.status_code == 200
    assert draft_prev.json()["status"] == "DRAFT"
    assert draft_prev.json()["can_sign"] is True
    assert draft_prev.json()["verification_status"] == "UNSIGNED"
    assert "DRAFT - NOT FOR OFFICIAL RELEASE" in draft_prev.json()["html_content"]

    # Technician without APPROVE permission blocked (403)
    tech_sign = await client.post(
        f"/api/v1/reports/versions/{v1.id}/sign",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"signatory_id": str(signatory.id), "capture_mode": "STORED_PROFILE"},
    )
    assert tech_sign.status_code == 403

    # Director attempting to sign as QM signatory blocked by identity match policy (403)
    proxy_sign = await client.post(
        f"/api/v1/reports/versions/{v1.id}/sign",
        headers={"Authorization": f"Bearer {director_token}"},
        json={"signatory_id": str(signatory.id), "capture_mode": "STORED_PROFILE"},
    )
    assert proxy_sign.status_code == 403

    # Spoofed non-image base64 payload in DRAWN_PAD rejected (400)
    spoof_b64 = base64.b64encode(b"%PDF-1.4\nnot a png").decode("ascii")
    spoof_sign = await client.post(
        f"/api/v1/reports/versions/{v1.id}/sign",
        headers={"Authorization": f"Bearer {qm_token}"},
        json={
            "signatory_id": str(signatory.id),
            "capture_mode": "DRAWN_PAD",
            "captured_signature_base64": f"data:image/png;base64,{spoof_b64}",
        },
    )
    assert spoof_sign.status_code == 400

    # Authorized signatory captures DRAWN_PAD signature
    valid_png_b64 = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
    sign_resp = await client.post(
        f"/api/v1/reports/versions/{v1.id}/sign",
        headers={
            "Authorization": f"Bearer {qm_token}",
            "User-Agent": "ImperiumTestRunner/8.8",
        },
        json={
            "signatory_id": str(signatory.id),
            "capture_mode": "DRAWN_PAD",
            "captured_signature_base64": f"data:image/png;base64,{valid_png_b64}",
            "signing_remarks": "Reviewed test curves and compressive load values",
        },
    )
    assert sign_resp.status_code == 200, sign_resp.text
    signed_data = sign_resp.json()
    assert signed_data["status"] == "SIGNED"
    sig_rec = signed_data["signature"]
    assert sig_rec["signature_method"] == "DRAWN_PAD"
    assert sig_rec["has_captured_signature"] is True
    assert sig_rec["verification_status"] == "VERIFIED"
    assert sig_rec["user_agent"] == "ImperiumTestRunner/8.8"
    assert len(sig_rec["document_hash_sha256"]) == 64
    assert len(sig_rec["signature_digest"]) == 64

    # Signed preview embeds captured signature & strips DRAFT watermark
    signed_prev = await client.get(
        f"/api/v1/reports/versions/{v1.id}/preview",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert signed_prev.status_code == 200
    assert signed_prev.json()["status"] == "SIGNED"
    assert signed_prev.json()["verification_status"] == "VERIFIED"
    assert f"data:image/png;base64,{valid_png_b64}" in signed_prev.json()["html_content"]
    assert "DRAFT - NOT FOR OFFICIAL RELEASE" not in signed_prev.json()["html_content"]

    # Cryptographic verification passes
    verify_ok = await client.post(
        f"/api/v1/reports/versions/{v1.id}/verify-signature",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json()["is_valid"] is True
    assert verify_ok.json()["verification_status"] == "VERIFIED"
    assert all(chk["passed"] for chk in verify_ok.json()["checks"])

    # Simulate tampering -> HASH_MISMATCH detected
    await set_super_admin_context(db_session, True)
    db_v1 = (
        await db_session.execute(select(TestReportVersion).where(TestReportVersion.id == v1.id))
    ).scalar_one()
    original_html = db_v1.html_content
    db_v1.html_content = original_html + "\n<!-- TAMPERED VALUE -->"
    await db_session.commit()

    verify_tampered = await client.post(
        f"/api/v1/reports/versions/{v1.id}/verify-signature",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert verify_tampered.status_code == 200
    assert verify_tampered.json()["is_valid"] is False
    assert verify_tampered.json()["verification_status"] == "HASH_MISMATCH"

    # Restore original HTML before release/amendment
    await set_super_admin_context(db_session, True)
    db_v1 = (
        await db_session.execute(select(TestReportVersion).where(TestReportVersion.id == v1.id))
    ).scalar_one()
    db_v1.html_content = original_html
    await db_session.commit()

    # Release v1 (by Director — distinct from author? Wait: director generated v1, so test another non-signatory or check audit!)
    # Directly verify ConfigurationAuditLog captured SIGN_REPORT_VERSION
    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant.id,
                    ConfigurationAuditLog.entity_id == v1.id,
                    ConfigurationAuditLog.action == "SIGN_REPORT_VERSION",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audits) == 1

    # Give signatory a stored profile image before creating an amendment to verify revisions STILL require fresh auth
    db_sig = (
        await db_session.execute(
            select(AuthorizedSignatory).where(AuthorizedSignatory.id == signatory.id)
        )
    ).scalar_one()
    db_sig.digital_signature_base64 = f"data:image/png;base64,{valid_png_b64}"
    db_sig.digital_signature_hash = sig_rec["signature_image_hash"]
    await db_session.commit()

    # Release v1 via technician or director? Note service.release_report enforces releaser != generated_by and != signed_by
    # Update generated_by to tech_user cleanly to exercise full release -> amend cycle
    await set_super_admin_context(db_session, True)
    db_v1 = (
        await db_session.execute(select(TestReportVersion).where(TestReportVersion.id == v1.id))
    ).scalar_one()
    db_v1.generated_by_user_id = tech_user.id
    await db_session.commit()

    released_v1 = await gen_svc.release_report(
        report_id=v1.report_id,
        tenant_id=tenant.id,
        user_id=director_user.id,
    )
    assert released_v1.status == "RELEASED"
    assert released_v1.is_locked is True
    await db_session.commit()

    # Locked/released v1 cannot be re-signed
    resign_locked = await client.post(
        f"/api/v1/reports/versions/{v1.id}/sign",
        headers={"Authorization": f"Bearer {qm_token}"},
        json={"signatory_id": str(signatory.id), "capture_mode": "STORED_PROFILE"},
    )
    assert resign_locked.status_code == 400

    # Amend -> v2 starts in DRAFT without inherited signature
    v2 = await gen_svc.amend_report(
        report_id=v1.report_id,
        tenant_id=tenant.id,
        user_id=director_user.id,
        amendment_reason="Corrected specimen curing duration note",
    )
    await db_session.commit()
    assert v2.version_number == 2
    assert v2.status == "DRAFT"

    v2_sigs = await client.get(
        f"/api/v1/reports/versions/{v2.id}/signatures",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert v2_sigs.status_code == 200
    assert v2_sigs.json() == []

    # Revoke signatory -> subsequent signing blocked AND existing v1 verification reports SIGNATORY_REVOKED
    await set_super_admin_context(db_session, True)
    await SignatoryService.revoke_signatory(
        db=db_session,
        tenant_id=tenant.id,
        signatory_id=signatory.id,
        actor_user_id=director_user.id,
        reason="Authorization suspended pending audit",
    )
    await db_session.commit()

    sign_revoked = await client.post(
        f"/api/v1/reports/versions/{v2.id}/sign",
        headers={"Authorization": f"Bearer {qm_token}"},
        json={"signatory_id": str(signatory.id), "capture_mode": "STORED_PROFILE"},
    )
    assert sign_revoked.status_code == 400
    assert "REVOKED" in sign_revoked.text

    verify_revoked = await client.post(
        f"/api/v1/reports/versions/{v1.id}/verify-signature",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert verify_revoked.status_code == 200
    assert verify_revoked.json()["is_valid"] is False
    assert verify_revoked.json()["verification_status"] == "SIGNATORY_REVOKED"


@pytest.mark.asyncio
async def test_cross_tenant_preview_and_sign_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env_a = await setup_l88_environment(db_session, prefix="ISOA")
    env_b = await setup_l88_environment(db_session, prefix="ISOB")

    tenant_a: Tenant = env_a["tenant"]  # type: ignore[assignment]
    director_a: User = env_a["director_user"]  # type: ignore[assignment]
    qm_b_token: str = env_b["qm_token"]  # type: ignore[assignment]

    gen_svc = ReportGenerationService(db_session)
    v_a = await gen_svc.generate_report(
        job_card_id=env_a["job_card_id"],  # type: ignore[arg-type]
        template_id=env_a["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant_a.id,
        user_id=director_a.id,
    )
    await db_session.commit()

    headers_b = {"Authorization": f"Bearer {qm_b_token}"}
    assert (
        await client.get(f"/api/v1/reports/{v_a.report_id}/preview", headers=headers_b)
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/reports/versions/{v_a.id}/sign",
            headers=headers_b,
            json={"capture_mode": "STORED_PROFILE"},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/reports/versions/{v_a.id}/verify-signature",
            headers=headers_b,
        )
    ).status_code == 404
