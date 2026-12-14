"""Integration & API tests for Module 8 Part L8.9 — Final Approval & Release Workflow.

Verifies:
1. Metadata endpoint returns DB-seeded TEST_REPORT workflow states, REPORT_REJECTION reasons,
   release checklist items, and tenant segregation policy.
2. Multi-stage flow: DRAFT -> PENDING_SIGNATORY -> SIGNED -> PENDING_RELEASE -> RELEASED -> WITHDRAWN.
3. Segregation of Duties enforcement: author/generator != signatory != final releaser (403 Forbidden).
4. Release checklist enforcement & cryptographic signature verification gate prior to release.
5. Pre-release rejection flow using ReasonCatalogue entries (terminal REJECTED + locked).
6. Released report withdrawal flow (WITHDRAWN preserving audit trail & immutable PDF).
7. Tenant segregation policy customization (PUT /release-workflow/policy) + RBAC + ConfigurationAuditLog.
8. Complete chronological workflow history endpoint & cross-tenant isolation (404).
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
    LaboratoryOperationalSettings,
)
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.models import AuthorizedSignatory
from app.modules.reports.service import ReportGenerationService
from app.modules.testing_execution.models import DatasheetRecord, TestExecution
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)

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


async def setup_l89_env(session: AsyncSession, prefix: str = "L89") -> dict[str, object]:
    """Provision lab, tenant, generator, signatory, director, verified job cards & report template."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L89 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix} {s[:5]}",
        legal_name=f"Laboratory {prefix} {s[:5]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l89_{s}@facility.local",
        address_line1="890 Compliance Parkway",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l89-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Civil Lab {s[:4]}",
        code=f"SEC_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    async def _make_actor(
        title: str,
        full_name: str,
        grants: list[tuple[str, str]],
    ) -> tuple[User, str]:
        email = f"{title.lower().replace(' ', '_')}_{s}@facility.local"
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
                employee_id=f"EMP-{title[:3].upper()}-{s[:5].upper()}",
                full_name=full_name,
                designation=title,
                official_email=email,
                mobile_number="+919876543210",
            )
        )
        role = Role(
            tenant_id=tenant.id,
            name=title,
            code=f"{title.upper().replace(' ', '_')}_{s[:5].upper()}",
            is_system_template=False,
        )
        session.add(role)
        await session.flush()
        session.add(UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=role.id))

        for mod, act in grants:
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
            session.add(RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=perm.id))

        token = get_jwt_service().create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        return u, token

    report_full_grants = [
        (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
        (PermissionModule.REPORTS.value, PermissionAction.CREATE.value),
        (PermissionModule.REPORTS.value, PermissionAction.APPROVE.value),
    ]
    author_user, author_token = await _make_actor(
        "Report Author",
        f"Author {prefix}",
        report_full_grants,
    )
    signatory_user, signatory_token = await _make_actor(
        "Signatory Officer",
        f"Signatory {prefix}",
        report_full_grants,
    )
    director_user, director_token = await _make_actor(
        "Lab Director",
        f"Director {prefix}",
        [
            *report_full_grants,
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
        ],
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
    session.add(
        FormulaVersion(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            formula_id=formula.id,
            version_number=1,
            expression="(load_kn * 1000) / area_mm2",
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
        name="Datasheet Template",
        version=1,
        is_active=True,
        parameters=[{"id": "load_kn", "label": "Load (kN)", "field_type": "DECIMAL"}],
    )
    session.add(ds_template)
    await session.flush()

    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    master_test_id = uuid.uuid4()
    lab_test_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Metro Infra {prefix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{author_user.id}', 'ACCEPTED')"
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

    async def _make_job_card(idx: int) -> uuid.UUID:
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
                f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
                f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', {idx}, 'Cube Specimen {idx}')"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
                f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:5]}_{idx}', 1)"
            )
        )
        await session.execute(
            text(
                f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
                f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{s[:5]}_{idx}', '{inw_id}', 'SCHEDULED')"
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
                f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:5]}_{idx}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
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
                f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:5]}_{idx}', '{section.id}', '{author_user.id}', '{date.today()}', 'COMPLETED')"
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
        return jc_id

    jc_1 = await _make_job_card(1)
    jc_2 = await _make_job_card(2)

    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=signatory_user.id,
        designation="Technical Signatory",
        qualification="M.Tech",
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
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L89_{s[:5].upper()}', 'L89 Official Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f"'{{\"lab_name\": true}}', '{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )
    await session.commit()

    return {
        "tenant": tenant,
        "author_user": author_user,
        "author_token": author_token,
        "signatory_user": signatory_user,
        "signatory_token": signatory_token,
        "director_user": director_user,
        "director_token": director_token,
        "job_card_1": jc_1,
        "job_card_2": jc_2,
        "report_template_id": report_template_id,
        "signatory": signatory,
    }


@pytest.mark.asyncio
async def test_full_approval_release_sod_checklist_withdrawal_and_history(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await setup_l89_env(db_session, prefix="FLOW")
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    author_user: User = env["author_user"]  # type: ignore[assignment]
    author_token: str = env["author_token"]  # type: ignore[assignment]
    signatory_token: str = env["signatory_token"]  # type: ignore[assignment]
    director_token: str = env["director_token"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]

    # 1. Metadata options seeded from migration 0020 & config JSON
    meta_resp = await client.get(
        "/api/v1/reports/release-workflow/metadata/options",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    state_codes = [s["state_code"] for s in meta["workflow_states"]]
    assert state_codes == [
        "DRAFT",
        "PENDING_SIGNATORY",
        "SIGNED",
        "PENDING_RELEASE",
        "RELEASED",
        "REJECTED",
        "WITHDRAWN",
    ]
    assert len(meta["rejection_reasons"]) >= 4
    assert len(meta["release_checklist_items"]) >= 3
    assert meta["segregation_policy"]["require_releaser_distinct_from_generator"] is True

    # 2. Generate DRAFT report (as author_user)
    gen_svc = ReportGenerationService(db_session)
    v1 = await gen_svc.generate_report(
        job_card_id=env["job_card_1"],  # type: ignore[arg-type]
        template_id=env["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant.id,
        user_id=author_user.id,
    )
    await db_session.commit()
    report_id = v1.report_id
    assert v1.status == "DRAFT"

    # 3. Cannot submit for release before signing (400)
    early_rel = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers={"Authorization": f"Bearer {director_token}"},
        json={},
    )
    assert early_rel.status_code == 400

    # 4. Submit DRAFT -> PENDING_SIGNATORY
    sub_sig = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-signatory",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"signatory_id": str(signatory.id), "remarks": "Ready for signatory review"},
    )
    assert sub_sig.status_code == 200
    assert sub_sig.json()["status"] == "PENDING_SIGNATORY"

    # 5. Sign via L8.8 endpoint -> SIGNED
    png_b64 = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
    sign_resp = await client.post(
        f"/api/v1/reports/{report_id}/sign",
        headers={"Authorization": f"Bearer {signatory_token}"},
        json={
            "signatory_id": str(signatory.id),
            "capture_mode": "DRAWN_PAD",
            "captured_signature_base64": f"data:image/png;base64,{png_b64}",
            "signing_remarks": "Technically verified & approved",
        },
    )
    assert sign_resp.status_code == 200
    assert sign_resp.json()["status"] == "SIGNED"

    # 6. Submit SIGNED -> PENDING_RELEASE
    sub_rel = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers={"Authorization": f"Bearer {signatory_token}"},
        json={"remarks": "Forwarding to QA Director for final release"},
    )
    assert sub_rel.status_code == 200
    assert sub_rel.json()["status"] == "PENDING_RELEASE"
    assert sub_rel.json()["verification_status"] == "VERIFIED"

    # 7. Check queue lists item under PENDING_RELEASE
    queue_resp = await client.get(
        "/api/v1/lab/reports/release-queue?status=PENDING_RELEASE",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert queue_resp.status_code == 200
    assert queue_resp.json()["total"] == 1
    assert queue_resp.json()["items"][0]["customer_name"] == "Metro Infra FLOW"
    assert queue_resp.json()["items"][0]["verification_status"] == "VERIFIED"

    # 8. Segregation of Duties checks: Generator & Signatory BOTH blocked from releasing (403)
    author_release = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {author_token}"},
        json={},
    )
    assert author_release.status_code == 403
    assert "generator" in author_release.text.lower()

    signatory_release = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {signatory_token}"},
        json={},
    )
    assert signatory_release.status_code == 403
    assert "signatory" in signatory_release.text.lower()

    # 9. Checklist validation rejects incomplete confirmations (422)
    bad_checklist = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {director_token}"},
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": False,
                "VERIFY_CUSTOMER_METADATA": True,
            }
        },
    )
    assert bad_checklist.status_code == 422

    # 10. Distinct Director approves final release -> RELEASED + locked
    ok_release = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers={"Authorization": f"Bearer {director_token}"},
        json={
            "release_remarks": "Final release authorized per ISO 17025",
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            },
        },
    )
    assert ok_release.status_code == 200, ok_release.text
    assert ok_release.json()["status"] == "RELEASED"
    assert ok_release.json()["is_locked"] is True

    # Released report cannot be rejected (must use withdrawal)
    reject_released = await client.post(
        f"/api/v1/reports/{report_id}/reject",
        headers={"Authorization": f"Bearer {director_token}"},
        json={"reason_text": "Attempt invalid rejection"},
    )
    assert reject_released.status_code == 400

    # 11. Withdraw RELEASED report -> WITHDRAWN preserving locked history
    withdraw_resp = await client.post(
        f"/api/v1/reports/{report_id}/withdraw",
        headers={"Authorization": f"Bearer {director_token}"},
        json={"withdrawal_reason": "Customer reported specimen labeling mix-up at site"},
    )
    assert withdraw_resp.status_code == 200
    assert withdraw_resp.json()["status"] == "WITHDRAWN"
    assert withdraw_resp.json()["is_locked"] is True

    # 12. Complete workflow history audit trail
    hist_resp = await client.get(
        f"/api/v1/reports/{report_id}/workflow-history",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert hist_resp.status_code == 200
    actions = [ev["action"] for ev in hist_resp.json()["audit_events"]]
    assert actions == [
        "SUBMIT_FOR_SIGNATORY",
        "SIGN_REPORT_VERSION",
        "SUBMIT_FOR_RELEASE",
        "RELEASE_REPORT",
        "WITHDRAW_REPORT",
    ]


@pytest.mark.asyncio
async def test_rejection_flow_policy_update_and_cross_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env_a = await setup_l89_env(db_session, prefix="REJ")
    env_b = await setup_l89_env(db_session, prefix="ISOB")

    tenant_a: Tenant = env_a["tenant"]  # type: ignore[assignment]
    author_user: User = env_a["author_user"]  # type: ignore[assignment]
    author_token: str = env_a["author_token"]  # type: ignore[assignment]
    director_token: str = env_a["director_token"]  # type: ignore[assignment]
    b_token: str = env_b["director_token"]  # type: ignore[assignment]

    gen_svc = ReportGenerationService(db_session)
    v2 = await gen_svc.generate_report(
        job_card_id=env_a["job_card_2"],  # type: ignore[arg-type]
        template_id=env_a["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant_a.id,
        user_id=author_user.id,
    )
    await db_session.commit()

    # Reject pre-release report using catalogue reason code
    rej_resp = await client.post(
        f"/api/v1/reports/{v2.report_id}/reject",
        headers={"Authorization": f"Bearer {director_token}"},
        json={
            "reason_code": "RPT_REJ_RESULT_DISCREPANCY",
            "reason_text": "Recalculate 28-day mean variance",
        },
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "REJECTED"
    assert rej_resp.json()["is_locked"] is True

    # Rejected report cannot be released or signed
    rel_rej = await client.post(
        f"/api/v1/reports/{v2.report_id}/approve-release",
        headers={"Authorization": f"Bearer {director_token}"},
        json={},
    )
    assert rel_rej.status_code == 400

    # Policy configuration update: unauthorized author (403) vs Director/Lab Admin (200)
    unauth_pol = await client.put(
        "/api/v1/reports/release-workflow/policy",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"allow_direct_release_from_signed": False},
    )
    assert unauth_pol.status_code == 403

    ok_pol = await client.put(
        "/api/v1/reports/release-workflow/policy",
        headers={"Authorization": f"Bearer {director_token}"},
        json={
            "allow_direct_release_from_signed": False,
            "change_reason": "Require explicit PENDING_RELEASE queue step",
        },
    )
    assert ok_pol.status_code == 200
    assert ok_pol.json()["allow_direct_release_from_signed"] is False

    # Persisted in LaboratoryOperationalSettings.custom_settings + ConfigurationAuditLog
    await set_super_admin_context(db_session, True)
    op_settings = (
        await db_session.execute(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_a.id
            )
        )
    ).scalar_one()
    assert (
        op_settings.custom_settings["report_release_policy"]["allow_direct_release_from_signed"]
        is False
    )

    pol_audits = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant_a.id,
                    ConfigurationAuditLog.entity_type == "report_release_policy",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(pol_audits) >= 1

    # Cross-tenant isolation (404)
    headers_b = {"Authorization": f"Bearer {b_token}"}
    assert (
        await client.get(
            f"/api/v1/reports/{v2.report_id}/workflow-history",
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/reports/{v2.report_id}/withdraw",
            headers=headers_b,
            json={"withdrawal_reason": "Cross-tenant tamper attempt"},
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_lab_admin_can_complete_full_report_workflow_solo(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Lab Admin (is_initial_admin / LAB_ADMIN) can generate, sign, submit & release solo without SoD lockouts."""
    env = await setup_l89_env(db_session, prefix="ADMIN")
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]

    s = uuid.uuid4().hex[:8]
    await set_super_admin_context(db_session, True)
    admin_email = f"lab_admin_solo_{s}@facility.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email,
        password_hash="not_used_in_token_tests",
        is_active=True,
    )
    db_session.add(admin_user)
    await db_session.flush()

    admin_mem = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=tenant.laboratory_id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    db_session.add(admin_mem)
    await db_session.flush()

    db_session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=admin_mem.id,
            employee_id=f"EMP-ADMIN-{s[:6]}",
            full_name="Solo Lab Admin",
            official_email=admin_email,
            mobile_number=f"+919988{int(uuid.uuid4().hex[:6], 16) % 1000000:06d}",
        )
    )
    admin_role = Role(
        tenant_id=tenant.id,
        name="Lab Admin Guard",
        code="LAB_ADMIN",
        is_system_template=False,
    )
    db_session.add(admin_role)
    await db_session.flush()
    db_session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_mem.id,
            role_id=admin_role.id,
        )
    )
    admin_token = get_jwt_service().create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        permission_version=1,
    )
    await db_session.commit()

    # Admin generates the report itself
    gen_svc = ReportGenerationService(db_session)
    v1 = await gen_svc.generate_report(
        job_card_id=env["job_card_1"],  # type: ignore[arg-type]
        template_id=env["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant.id,
        user_id=admin_user.id,
    )
    await db_session.commit()
    report_id = v1.report_id
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Submit for signatory
    sub_sig = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-signatory",
        headers=admin_headers,
        json={"signatory_id": str(signatory.id), "remarks": "Admin solo run"},
    )
    assert sub_sig.status_code == 200, sub_sig.text
    assert sub_sig.json()["status"] == "PENDING_SIGNATORY"

    # 2. Same Lab Admin signs even with distinct signatory record & generated_by_user_id == admin_user.id
    png_b64 = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
    sign_resp = await client.post(
        f"/api/v1/reports/{report_id}/sign",
        headers=admin_headers,
        json={
            "signatory_id": str(signatory.id),
            "capture_mode": "DRAWN_PAD",
            "captured_signature_base64": f"data:image/png;base64,{png_b64}",
            "signing_remarks": "Signed by Lab Admin solo",
        },
    )
    assert sign_resp.status_code == 200, sign_resp.text
    assert sign_resp.json()["status"] == "SIGNED"

    # 3. Same Lab Admin submits for release
    sub_rel = await client.post(
        f"/api/v1/reports/{report_id}/submit-for-release",
        headers=admin_headers,
        json={"remarks": "Admin forwarding to final release"},
    )
    assert sub_rel.status_code == 200, sub_rel.text
    assert sub_rel.json()["status"] == "PENDING_RELEASE"

    # 4. Same Lab Admin approves final release even though admin generated AND signed
    ok_release = await client.post(
        f"/api/v1/reports/{report_id}/approve-release",
        headers=admin_headers,
        json={
            "release_remarks": "Solo Lab Admin release verification",
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            },
        },
    )
    assert ok_release.status_code == 200, ok_release.text
    assert ok_release.json()["status"] == "RELEASED"
    assert ok_release.json()["is_locked"] is True
