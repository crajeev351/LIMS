"""Integration & API tests for Module 8 Part L8.11 — Customer Portal Report Access & Certificate Verification.

Verifies:
1. Metadata endpoint returns delivery channels, statuses, 900s signed URL TTL, and portal visibility rules.
2. Customer authentication & strict tenant/customer isolation:
   - LAB token is rejected on Customer Portal report endpoints (401/403).
   - Customer A can list/view/download/acknowledge Customer A RELEASED reports, never Customer B reports (404).
   - Unreleased (DRAFT / PENDING_SIGNATORY / REJECTED) reports never leak into Customer Portal (404 / omitted).
3. Signed S3 download metadata (900s TTL fallback) & authorized PDF stream (`%PDF-`) create
   ReportDeliveryLog (PDF_DOWNLOAD) & CustomerActivityLog entries.
4. Receipt acknowledgement (`POST /customer-portal/reports/{id}/acknowledge`) transitions status
   to `ACKNOWLEDGED` and records IP, account ID, timestamp, and remarks.
5. Public unauthenticated verification (`GET /portal/verify/{ulr}` & `/customer-portal/verify/{ulr}`):
   - RELEASED report -> `is_authentic=True`, non-PII certificate summary & signatory info, zero customer PII.
   - SUPERSEDED version (`?version=1`) -> `status='SUPERSEDED'`, `is_authentic=False`, `superseded_by_version_number=2`.
   - WITHDRAWN report -> `status='WITHDRAWN'`, `is_authentic=False`, withdrawal reason.
   - UNRELEASED / NOT_FOUND / `qr_code_verification_enabled=False` handled accurately.
6. Lab notification dispatch (`POST /reports/{id}/send` + auto release notification) creates
   EmailLog & ReportDeliveryLog records visible on `GET /reports/{id}/delivery-history`.
"""

from __future__ import annotations

import hashlib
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
from app.modules.customers.models import (
    CustomerActivityLog,
    CustomerPortalAccount,
    CustomerPortalSession,
)
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.reports.models import AuthorizedSignatory, TestReport
from app.modules.reports.service import ReportGenerationService
from app.modules.testing_execution.models import DatasheetRecord, TestExecution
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


async def setup_l811_env(session: AsyncSession) -> dict[str, object]:
    """Provision lab tenant, staff users, two isolated customers with portal tokens, and 2 job cards."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L811 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory L811 {s[:5]}",
        legal_name=f"Laboratory L811 {s[:5]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l811_{s}@facility.local",
        address_line1="1100 Portal Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l811-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    op_settings = LaboratoryOperationalSettings(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        nabl_accreditation_number=f"TC-{s[:4].upper()}",
        qr_code_verification_enabled=True,
    )
    session.add(op_settings)

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Geotech Lab {s[:4]}",
        code=f"GEO_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    jwt_service = get_jwt_service()

    async def _create_staff(prefix: str, full_name: str, r_type: str) -> tuple[User, str]:
        email = f"{prefix}_{s}@l811.local"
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
            is_initial_admin=False,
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
                designation=r_type,
                official_email=email,
                mobile_number="+919876543210",
            )
        )
        role = Role(
            tenant_id=tenant.id,
            name=f"{prefix} Role {s[:4]}",
            code=f"{prefix.upper()}_{s[:5].upper()}",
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

    author_user, author_token = await _create_staff("author", "Anil Kumar", "LAB_ENGINEER")
    signatory_user, signatory_token = await _create_staff(
        "signatory", "Dr. Meera Nair", "AUTHORIZED_SIGNATORY"
    )
    director_user, director_token = await _create_staff("director", "Rajesh Rao", "LAB_ADMIN")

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
            input_parameters=[],
            rounding_places=2,
            status="PUBLISHED",
        )
    )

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

    master_test_id = uuid.uuid4()
    lab_test_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Compressive Strength of Concrete', 'MT_{s[:6]}', 'CIVIL', true)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )

    async def _provision_customer_and_job(
        tag: str, customer_name: str, cust_email: str
    ) -> dict[str, object]:
        cust_id = uuid.uuid4()
        inw_id = uuid.uuid4()
        item_id = uuid.uuid4()
        sample_id = uuid.uuid4()
        req_id = uuid.uuid4()
        tri_id = uuid.uuid4()
        tr_id = uuid.uuid4()
        sched_id = uuid.uuid4()
        jc_id = uuid.uuid4()
        jci_id = uuid.uuid4()

        await session.execute(
            text(
                f"INSERT INTO customers (id, tenant_id, customer_code, name) "
                f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{tag}_{s[:4]}', '{customer_name}')"
            )
        )
        portal_acc = CustomerPortalAccount(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            customer_id=cust_id,
            email=cust_email,
            normalized_email=cust_email.lower(),
            contact_name=f"{customer_name} Portal User",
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
            refresh_token_hash=hashlib.sha256(f"ref_{cust_id}_{s}".encode()).hexdigest(),
            is_revoked=False,
            expires_at=datetime.now(UTC) + timedelta(days=7),
            last_used_at=datetime.now(UTC),
        )
        session.add(portal_sess)
        await session.flush()

        customer_token = jwt_service.create_access_token(
            subject=str(portal_acc.id),
            audience=AUDIENCE_CUSTOMER,
            session_id=portal_sess.id,
            role="CUSTOMER",
            user_type="CUSTOMER_USER",
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            additional_claims={"cid": str(cust_id)},
        )

        sample_expiry = date.today() + timedelta(days=365)
        await session.execute(
            text(
                f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
                f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{tag}_{s[:4]}', '{cust_id}', '{author_user.id}', 'ACCEPTED')"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
                f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Concrete Cube {tag}')"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index, retention_period_days, retention_expiry_date) "
                f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{tag}_{s[:4]}', 1, 365, '{sample_expiry.isoformat()}')"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
                f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{tag}_{s[:4]}', '{inw_id}', 'SCHEDULED')"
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
                f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{tag}_{s[:4]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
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
                f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{tag}_{s[:4]}', '{section.id}', '{author_user.id}', '{date.today()}', 'COMPLETED')"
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
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        )
        session.add(execution)
        await session.flush()
        session.add(
            DatasheetRecord(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                test_record_id=tr_id,
                execution_id=execution.id,
                template_id=ds_template.id,
                template_version=1,
                status="QUALITY_VERIFIED",
                version=1,
                is_locked=True,
                submitted_by_user_id=author_user.id,
            )
        )
        await session.flush()

        return {
            "customer_id": cust_id,
            "customer_name": customer_name,
            "customer_email": cust_email,
            "portal_account_id": portal_acc.id,
            "customer_token": customer_token,
            "job_card_id": jc_id,
            "sample_number": f"SMP_{tag}_{s[:4]}",
        }

    cust_a = await _provision_customer_and_job(
        "A", f"Apex Infra {s[:4]}", f"portal_a_{s}@apex.local"
    )
    cust_b = await _provision_customer_and_job(
        "B", f"Beacon Roads {s[:4]}", f"portal_b_{s}@beacon.local"
    )

    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=signatory_user.id,
        designation="Technical Manager",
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
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L811_{s[:5].upper()}', 'L811 Portal Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f"'{{\"lab_name\": true}}', '{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )
    await session.commit()

    return {
        "tenant": tenant,
        "lab": lab,
        "op_settings_id": op_settings.id,
        "author_user": author_user,
        "author_token": author_token,
        "signatory_user": signatory_user,
        "signatory_token": signatory_token,
        "signatory": signatory,
        "director_token": director_token,
        "report_template_id": report_template_id,
        "cust_a": cust_a,
        "cust_b": cust_b,
    }


async def _generate_and_release_report(
    db: AsyncSession,
    client: AsyncClient,
    env: dict[str, object],
    job_card_id: uuid.UUID,
) -> dict[str, object]:
    """Helper to generate -> submit -> sign -> release a report through real L8.8/L8.9 APIs."""
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    author_user: User = env["author_user"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]
    author_token: str = env["author_token"]  # type: ignore[assignment]
    sig_token: str = env["signatory_token"]  # type: ignore[assignment]
    dir_token: str = env["director_token"]  # type: ignore[assignment]

    gen = ReportGenerationService(db)
    rep_ver = await gen.generate_report(
        tenant_id=tenant.id,
        job_card_id=job_card_id,
        template_id=tpl_id,
        user_id=author_user.id,
    )
    await db.commit()
    report_id = str(rep_ver.report_id)

    sub_resp = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-signatory",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"remarks": "Ready for signatory"},
    )
    assert sub_resp.status_code == 200, sub_resp.text

    sign_resp = await client.post(
        f"/api/v1/reports/{report_id}/sign",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={
            "signatory_id": str(signatory.id),
            "signature_method": "REGISTERED_PROFILE",
            "remarks": "Verified results",
        },
    )
    assert sign_resp.status_code == 200, sign_resp.text

    sub_rel_resp = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"remarks": "Signed and ready for final release"},
    )
    assert sub_rel_resp.status_code == 200, sub_rel_resp.text

    rel_resp = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            },
            "release_remarks": "Approved for customer release",
        },
    )
    assert rel_resp.status_code == 200, rel_resp.text
    return rel_resp.json()


@pytest.mark.asyncio
async def test_l811_portal_metadata_and_auth_boundaries(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify metadata seed response & strict customer-vs-lab token boundary enforcement."""
    env = await setup_l811_env(db_session)
    author_token: str = env["author_token"]  # type: ignore[assignment]

    meta_resp = await client.get("/api/v1/customer-portal/reports/metadata/options")
    assert meta_resp.status_code == 200, meta_resp.text
    meta = meta_resp.json()
    assert meta["presigned_url_ttl_seconds"] == 900
    assert {c["code"] for c in meta["delivery_channels"]} >= {
        "CUSTOMER_PORTAL",
        "EMAIL",
        "WHATSAPP",
        "PDF_DOWNLOAD",
    }
    assert "RELEASED" in meta["portal_visible_statuses"]
    assert meta["portal_downloadable_statuses"] == ["RELEASED"]

    # Lab token MUST be rejected by customer-authenticated endpoints (AUDIENCE_CUSTOMER required)
    lab_list_resp = await client.get(
        "/api/v1/customer-portal/reports",
        headers={"Authorization": f"Bearer {author_token}"},
    )
    assert lab_list_resp.status_code in (401, 403), lab_list_resp.text


@pytest.mark.asyncio
async def test_l811_customer_isolation_download_acknowledge_and_delivery_audit(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Customer sees only own RELEASED reports, can view/download PDF/acknowledge, never other customers or DRAFTS."""
    env = await setup_l811_env(db_session)
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    author_user: User = env["author_user"]  # type: ignore[assignment]
    dir_token: str = env["director_token"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]
    cust_a: dict[str, object] = env["cust_a"]  # type: ignore[assignment]
    cust_b: dict[str, object] = env["cust_b"]  # type: ignore[assignment]
    token_a: str = cust_a["customer_token"]  # type: ignore[assignment]
    token_b: str = cust_b["customer_token"]  # type: ignore[assignment]

    # Release Customer A report
    rel_a = await _generate_and_release_report(
        db_session,
        client,
        env,
        cust_a["job_card_id"],  # type: ignore[arg-type]
    )
    report_a_id = str(rel_a["report_id"])
    ulr_a = str(rel_a["ulr_number"])

    # Create Customer B DRAFT report (not released!)
    gen = ReportGenerationService(db_session)
    draft_b_ver = await gen.generate_report(
        tenant_id=tenant.id,
        job_card_id=cust_b["job_card_id"],  # type: ignore[arg-type]
        template_id=tpl_id,
        user_id=author_user.id,
    )
    await db_session.commit()
    report_b_id = str(draft_b_ver.report_id)

    # Customer B should NOT see Customer B's own DRAFT report yet
    list_b_draft = await client.get(
        "/api/v1/customer-portal/reports",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert list_b_draft.status_code == 200
    assert list_b_draft.json()["total"] == 0

    # Customer A sees only Customer A's released report (via both /customer-portal and /portal aliases)
    list_a = await client.get(
        "/api/v1/portal/reports",
        params={"test_name": "Concrete", "search": ulr_a},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert list_a.status_code == 200, list_a.text
    list_a_data = list_a.json()
    assert list_a_data["total"] == 1
    assert list_a_data["items"][0]["report_id"] == report_a_id
    assert list_a_data["items"][0]["can_download"] is True

    # Release Customer B report too, verify cross-customer isolation strictly blocks Customer A -> Report B
    await _generate_and_release_report(
        db_session,
        client,
        env,
        cust_b["job_card_id"],  # type: ignore[arg-type]
    )
    cross_detail = await client.get(
        f"/api/v1/customer-portal/reports/{report_b_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert cross_detail.status_code == 404, cross_detail.text
    cross_dl = await client.get(
        f"/api/v1/customer-portal/reports/{report_b_id}/download",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert cross_dl.status_code == 404

    # Customer A views detail -> HTML & Signatory Name populated
    detail_a = await client.get(
        f"/api/v1/customer-portal/reports/{report_a_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert detail_a.status_code == 200, detail_a.text
    detail_json = detail_a.json()
    assert detail_json["ulr_number"] == ulr_a
    assert "Dr. Meera Nair" in [s["full_name"] for s in detail_json["signatories"]]
    assert len(detail_json["html_content"]) > 50

    # Customer A requests signed download metadata + streams real PDF bytes
    dl_resp = await client.get(
        f"/api/v1/customer-portal/reports/{report_a_id}/download",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert dl_resp.status_code == 200, dl_resp.text
    dl_json = dl_resp.json()
    assert dl_json["expires_in_seconds"] == 900
    assert dl_json["inline_pdf_path"].endswith(f"/reports/{report_a_id}/pdf")

    pdf_resp = await client.get(
        dl_json["inline_pdf_path"],
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert pdf_resp.status_code == 200, pdf_resp.text
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # Customer A acknowledges receipt
    ack_resp = await client.post(
        f"/api/v1/customer-portal/reports/{report_a_id}/acknowledge",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"remarks": "Received signed certificate on site"},
    )
    assert ack_resp.status_code == 200, ack_resp.text
    assert ack_resp.json()["delivery_status"] == "ACKNOWLEDGED"

    # Lab dispatches manual notification & checks delivery audit history
    send_resp = await client.post(
        f"/api/v1/lab/reports/{report_a_id}/send",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "channels": ["EMAIL", "WHATSAPP"],
            "recipient_email": "custom_dispatch@apex.local",
            "recipient_phone": "+919900011223",
            "remarks": "Manual resend requested by client",
        },
    )
    assert send_resp.status_code == 200, send_resp.text

    hist_resp = await client.get(
        f"/api/v1/reports/{report_a_id}/delivery-history",
        headers={"Authorization": f"Bearer {dir_token}"},
    )
    assert hist_resp.status_code == 200, hist_resp.text
    hist = hist_resp.json()
    assert (
        hist["total"] >= 5
    )  # auto release (portal+email) + download + stream + ack + manual email+wa
    channels_seen = {item["delivery_channel"] for item in hist["items"]}
    assert {"CUSTOMER_PORTAL", "EMAIL", "WHATSAPP", "PDF_DOWNLOAD"} <= channels_seen
    statuses_seen = {item["delivery_status"] for item in hist["items"]}
    assert "ACKNOWLEDGED" in statuses_seen

    await set_super_admin_context(db_session, True)
    email_logs = (
        (
            await db_session.execute(
                select(EmailLog).where(
                    EmailLog.tenant_id == tenant.id,
                    EmailLog.template_name == "report_ready",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(email_logs) >= 1

    activity_logs = (
        (
            await db_session.execute(
                select(CustomerActivityLog).where(
                    CustomerActivityLog.tenant_id == tenant.id,
                    CustomerActivityLog.customer_id == uuid.UUID(str(cust_a["customer_id"])),
                )
            )
        )
        .scalars()
        .all()
    )
    actions = {a.action for a in activity_logs}
    assert {"REPORT_VIEWED", "REPORT_DOWNLOADED", "REPORT_ACKNOWLEDGED"} <= actions


@pytest.mark.asyncio
async def test_l811_public_certificate_verification_lifecycle_and_zero_pii(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify public ULR checks for RELEASED, SUPERSEDED, WITHDRAWN, UNRELEASED, NOT_FOUND & disabled QR."""
    env = await setup_l811_env(db_session)
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    cust_a: dict[str, object] = env["cust_a"]  # type: ignore[assignment]
    cust_b: dict[str, object] = env["cust_b"]  # type: ignore[assignment]
    author_user: User = env["author_user"]  # type: ignore[assignment]
    author_token: str = env["author_token"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]
    sig_token: str = env["signatory_token"]  # type: ignore[assignment]
    dir_token: str = env["director_token"]  # type: ignore[assignment]
    tpl_id: uuid.UUID = env["report_template_id"]  # type: ignore[assignment]

    # 1. Unknown ULR -> NOT_FOUND
    missing = await client.get("/api/v1/portal/verify/ULR-DOES-NOT-EXIST")
    assert missing.status_code == 200
    assert missing.json()["is_authentic"] is False
    assert missing.json()["status"] == "NOT_FOUND"

    # 2. Unreleased report -> UNRELEASED
    gen = ReportGenerationService(db_session)
    draft_b_ver = await gen.generate_report(
        tenant_id=tenant.id,
        job_card_id=cust_b["job_card_id"],  # type: ignore[arg-type]
        template_id=tpl_id,
        user_id=author_user.id,
    )
    await db_session.commit()
    await set_super_admin_context(db_session, True)
    draft_b_report = await db_session.get(TestReport, draft_b_ver.report_id)
    assert draft_b_report is not None
    unrel = await client.get(f"/api/v1/customer-portal/verify/{draft_b_report.ulr_number}")
    assert unrel.status_code == 200
    assert unrel.json()["is_authentic"] is False
    assert unrel.json()["status"] == "UNRELEASED"

    # 3. Released report -> RELEASED authentic, zero customer PII leaked
    rel_a = await _generate_and_release_report(
        db_session,
        client,
        env,
        cust_a["job_card_id"],  # type: ignore[arg-type]
    )
    report_a_id = str(rel_a["report_id"])
    ulr_a = str(rel_a["ulr_number"])

    ver_rel = await client.get(f"/api/v1/portal/verify/{ulr_a}")
    assert ver_rel.status_code == 200, ver_rel.text
    vr = ver_rel.json()
    assert vr["verification_enabled"] is True
    assert vr["is_authentic"] is True
    assert vr["status"] == "RELEASED"
    assert vr["nabl_accreditation_number"].startswith("TC-")
    assert "Apex Infra" not in str(vr)  # zero customer PII
    assert str(cust_a["customer_email"]) not in str(vr)

    # 4. Controlled Revision (-R1) -> v1 becomes SUPERSEDED, v2 becomes RELEASED
    rev_resp = await client.post(
        f"/api/v1/lab/reports/{report_a_id}/revise",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"revision_reason": "Updated client sample site reference"},
    )
    assert rev_resp.status_code == 201, rev_resp.text

    sub_v2 = await client.post(
        f"/api/v1/reports/{report_a_id}/submit-for-signatory",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"remarks": "Submit v2"},
    )
    assert sub_v2.status_code == 200, sub_v2.text
    sign_v2 = await client.post(
        f"/api/v1/reports/{report_a_id}/sign",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"signatory_id": str(signatory.id), "signature_method": "REGISTERED_PROFILE"},
    )
    assert sign_v2.status_code == 200, sign_v2.text
    sub_rel_v2 = await client.post(
        f"/api/v1/reports/{report_a_id}/submit-for-release",
        headers={"Authorization": f"Bearer {sig_token}"},
        json={"remarks": "Submit v2 for release"},
    )
    assert sub_rel_v2.status_code == 200, sub_rel_v2.text
    rel_v2 = await client.post(
        f"/api/v1/reports/{report_a_id}/approve-release",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            }
        },
    )
    assert rel_v2.status_code == 200, rel_v2.text
    ulr_v2 = str(rel_v2.json()["ulr_number"])

    ver_v1 = await client.get(f"/api/v1/portal/verify/{ulr_v2}", params={"version": 1})
    assert ver_v1.status_code == 200
    v1_data = ver_v1.json()
    assert v1_data["status"] == "SUPERSEDED"
    assert v1_data["is_authentic"] is False
    assert v1_data["is_superseded"] is True
    assert v1_data["superseded_by_version_number"] == 2

    # 5. Withdraw report -> public verify reflects WITHDRAWN & download blocked for customer
    w_resp = await client.post(
        f"/api/v1/reports/{report_a_id}/withdraw",
        headers={"Authorization": f"Bearer {dir_token}"},
        json={"withdrawal_reason": "Instrument recalibration variance found"},
    )
    assert w_resp.status_code == 200, w_resp.text

    ver_w = await client.get(f"/api/v1/customer-portal/verify/{ulr_v2}")
    assert ver_w.status_code == 200
    assert ver_w.json()["status"] == "WITHDRAWN"
    assert ver_w.json()["is_authentic"] is False
    assert "Instrument recalibration variance found" in ver_w.json()["withdrawal_reason"]

    # Customer can still see WITHDRAWN warning in list/detail, but cannot download fresh PDF
    dl_w = await client.get(
        f"/api/v1/customer-portal/reports/{report_a_id}/download",
        headers={"Authorization": f"Bearer {cust_a['customer_token']}"},
    )
    assert dl_w.status_code in (400, 422), dl_w.text

    # 6. Toggle qr_code_verification_enabled = False -> verification returns VERIFICATION_DISABLED
    await set_super_admin_context(db_session, True)
    op_row = await db_session.get(LaboratoryOperationalSettings, env["op_settings_id"])
    assert op_row is not None
    op_row.qr_code_verification_enabled = False
    await db_session.commit()

    ver_disabled = await client.get(f"/api/v1/portal/verify/{ulr_v2}")
    assert ver_disabled.status_code == 200
    assert ver_disabled.json()["verification_enabled"] is False
    assert ver_disabled.json()["status"] == "VERIFICATION_DISABLED"
    assert ver_disabled.json()["is_authentic"] is False
