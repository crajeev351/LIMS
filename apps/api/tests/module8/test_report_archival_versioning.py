"""Integration & API tests for Module 8 Part L8.10 — Report Archival, Retention & Versioning.

Verifies:
1. Archival & retention metadata endpoint (retention policies, archive statuses, revision pattern).
2. Controlled revision flow (-R1, -R2): preserves immutable prior version, marks superseded
   status & links, embeds controlled revision banner/reason in HTML, requires fresh authorization.
3. Version history & side-by-side comparison endpoints (including SUPERSEDED & ARCHIVED auditor access).
4. Archival & Sample.retention_expiry_date synchronization (`max(policy, sample_expiry)`).
5. LEGAL_HOLD prevents subsequent mutations/revisions while retaining auditor readability.
6. Searchable ISO 17025 Report Register (`GET /reports/register`) filtering by search, archive_status,
   and include_archived, plus cross-tenant isolation (404).
"""

from __future__ import annotations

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
from app.modules.configuration.models import ConfigurationAuditLog, DatasheetTemplate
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


async def setup_l810_env(
    session: AsyncSession, prefix: str = "L810", sample_retention_days: int = 3000
) -> dict[str, object]:
    """Provision tenant, author, signatory, director, sample with retention_expiry_date, & job card."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L810 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix} {s[:5]}",
        legal_name=f"Laboratory {prefix} {s[:5]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l810_{s}@facility.local",
        address_line1="1010 Archive Boulevard",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l810-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Geotech Lab {s[:4]}",
        code=f"SEC_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    async def _make_user(title: str, full_name: str) -> tuple[User, str]:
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

        token = get_jwt_service().create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        return u, token

    author_user, author_token = await _make_user("Author", f"Author {prefix}")
    signatory_user, signatory_token = await _make_user("Signatory", f"Signatory {prefix}")
    director_user, director_token = await _make_user("Director", f"Director {prefix}")

    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FORM_{s[:6].upper()}",
        name="Triaxial Shear",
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
        name="Soil Datasheet",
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

    sample_expiry = date.today() + timedelta(days=sample_retention_days)
    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Horizon Builders {prefix}')"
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
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Soil Core A')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index, retention_period_days, retention_expiry_date) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:6]}_1', 1, {sample_retention_days}, '{sample_expiry.isoformat()}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Soil Triaxial', 'MT_{s[:6]}', 'GEOTECH', true)"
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

    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=signatory_user.id,
        designation="Principal Geotechnical Engineer",
        qualification="Ph.D.",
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
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L810_{s[:5].upper()}', 'L810 Archival Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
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
        "job_card_id": jc_id,
        "report_template_id": report_template_id,
        "signatory": signatory,
        "sample_expiry": sample_expiry,
    }


@pytest.mark.asyncio
async def test_controlled_revisions_supersede_lineage_and_compare(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await setup_l810_env(db_session, prefix="REV")
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    author_user: User = env["author_user"]  # type: ignore[assignment]
    author_token: str = env["author_token"]  # type: ignore[assignment]
    signatory_token: str = env["signatory_token"]  # type: ignore[assignment]
    director_token: str = env["director_token"]  # type: ignore[assignment]
    signatory: AuthorizedSignatory = env["signatory"]  # type: ignore[assignment]

    # 1. Metadata options
    meta_resp = await client.get(
        "/api/v1/reports/archival/metadata/options",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert meta_resp.status_code == 200
    assert meta_resp.json()["revision_suffix_pattern"] == "-R{revision_index}"
    policy_codes = {p["code"] for p in meta_resp.json()["retention_policies"]}
    assert {"ISO_17025_DEFAULT", "NABL_EXTENDED_7Y", "REGULATORY_10Y", "SAMPLE_LINKED"}.issubset(
        policy_codes
    )

    # 2. Generate v1 (DRAFT)
    gen_svc = ReportGenerationService(db_session)
    v1 = await gen_svc.generate_report(
        job_card_id=env["job_card_id"],  # type: ignore[arg-type]
        template_id=env["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant.id,
        user_id=author_user.id,
    )
    await db_session.commit()
    report_id = v1.report_id

    # Draft cannot be archived or revised directly
    bad_rev = await client.post(
        f"/api/v1/reports/{report_id}/revise",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"revision_reason": "Attempting revision on unsaved draft"},
    )
    assert bad_rev.status_code == 400

    bad_arch = await client.post(
        f"/api/v1/reports/{report_id}/archive",
        headers={"Authorization": f"Bearer {director_token}"},
        json={"archive_status": "ARCHIVED"},
    )
    assert bad_arch.status_code == 400

    # Sign & Release v1
    assert (
        await client.post(
            f"/api/v1/reports/{report_id}/sign",
            headers={"Authorization": f"Bearer {signatory_token}"},
            json={"signatory_id": str(signatory.id), "capture_mode": "CERTIFICATE_HASH"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reports/{report_id}/approve-release",
            headers={"Authorization": f"Bearer {director_token}"},
            json={},
        )
    ).status_code == 200

    # Capture signed/released v1 hash before revision
    pre_rev_hist = await client.get(
        f"/api/v1/reports/{report_id}/versions/history",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert pre_rev_hist.status_code == 200
    v1_hash = pre_rev_hist.json()["versions"][0]["pdf_hash_sha256"]

    # 3. Create controlled revision v2 (-R1)
    rev2_resp = await client.post(
        f"/api/v1/reports/{report_id}/revise",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"revision_reason": "Clarified bore depth coordinates per customer instruction"},
    )
    assert rev2_resp.status_code == 201, rev2_resp.text
    rev2 = rev2_resp.json()
    assert rev2["version_number"] == 2
    assert rev2["status"] == "DRAFT"
    assert rev2["report_number"].endswith("-R1")

    # Verify HTML banner in v2 references controlled revision & reason
    v2_prev = await client.get(
        f"/api/v1/reports/versions/{rev2['version_id']}/preview",
        headers={"Authorization": f"Bearer {author_token}"},
    )
    assert v2_prev.status_code == 200
    assert "Controlled Revision R1" in v2_prev.json()["html_content"]
    assert "Clarified bore depth coordinates" in v2_prev.json()["html_content"]

    # 4. Version history confirms v1 SUPERSEDED with original PDF hash intact & v2 DRAFT
    hist_resp = await client.get(
        f"/api/v1/reports/{report_id}/versions/history",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert hist_resp.status_code == 200
    versions = hist_resp.json()["versions"]
    assert len(versions) == 2
    v2_hist, v1_hist = versions[0], versions[1]
    assert v2_hist["version_number"] == 2
    assert v2_hist["previous_version_id"] == str(v1.id)
    assert v1_hist["status"] == "SUPERSEDED"
    assert v1_hist["is_superseded"] is True
    assert v1_hist["superseded_by_version_id"] == str(v2_hist["version_id"])
    assert v1_hist["pdf_hash_sha256"] == v1_hash

    # 5. Side-by-side comparison
    cmp_resp = await client.get(
        f"/api/v1/reports/{report_id}/versions/compare",
        params={"version_a_id": str(v1.id), "version_b_id": rev2["version_id"]},
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert cmp_resp.status_code == 200
    cmp_body = cmp_resp.json()
    assert cmp_body["html_changed"] is True
    changed_fields = {d["field"] for d in cmp_body["metadata_diffs"] if d["changed"]}
    assert {"revision_number_label", "status", "is_superseded", "amendment_reason"}.issubset(
        changed_fields
    )


@pytest.mark.asyncio
async def test_archival_sample_retention_sync_legal_hold_and_register(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env_a = await setup_l810_env(db_session, prefix="ARCH", sample_retention_days=3000)
    env_b = await setup_l810_env(db_session, prefix="ISOB")

    tenant_a: Tenant = env_a["tenant"]  # type: ignore[assignment]
    author_a: User = env_a["author_user"]  # type: ignore[assignment]
    signatory_a_token: str = env_a["signatory_token"]  # type: ignore[assignment]
    director_a_token: str = env_a["director_token"]  # type: ignore[assignment]
    b_token: str = env_b["director_token"]  # type: ignore[assignment]
    signatory_a: AuthorizedSignatory = env_a["signatory"]  # type: ignore[assignment]
    sample_expiry: date = env_a["sample_expiry"]  # type: ignore[assignment]

    gen_svc = ReportGenerationService(db_session)
    v1 = await gen_svc.generate_report(
        job_card_id=env_a["job_card_id"],  # type: ignore[arg-type]
        template_id=env_a["report_template_id"],  # type: ignore[arg-type]
        tenant_id=tenant_a.id,
        user_id=author_a.id,
    )
    await db_session.commit()
    report_id = v1.report_id

    # Sign & Release
    assert (
        await client.post(
            f"/api/v1/reports/{report_id}/sign",
            headers={"Authorization": f"Bearer {signatory_a_token}"},
            json={"signatory_id": str(signatory_a.id), "capture_mode": "CERTIFICATE_HASH"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reports/{report_id}/approve-release",
            headers={"Authorization": f"Bearer {director_a_token}"},
            json={},
        )
    ).status_code == 200

    # 1. Archive with ISO_17025_DEFAULT (1825d) — syncs to longer Sample.retention_expiry_date (3000d)
    arch_resp = await client.post(
        f"/api/v1/reports/{report_id}/archive",
        headers={"Authorization": f"Bearer {director_a_token}"},
        json={
            "retention_policy_code": "ISO_17025_DEFAULT",
            "archive_status": "ARCHIVED",
            "archive_reason": "Completed annual compliance batch archive",
        },
    )
    assert arch_resp.status_code == 200, arch_resp.text
    arch = arch_resp.json()
    assert arch["archive_status"] == "ARCHIVED"
    assert arch["sample_retention_expiry_date"] == sample_expiry.isoformat()
    assert arch["retention_until_date"] == sample_expiry.isoformat()

    # 2. Register search finds customer + archive filter behaves accurately
    reg_all = await client.get(
        "/api/v1/lab/reports/register?search=Horizon%20Builders%20ARCH&include_archived=true",
        headers={"Authorization": f"Bearer {director_a_token}"},
    )
    assert reg_all.status_code == 200
    assert reg_all.json()["total"] == 1
    assert reg_all.json()["items"][0]["archive_status"] == "ARCHIVED"

    reg_active_only = await client.get(
        "/api/v1/lab/reports/register?search=Horizon%20Builders%20ARCH&include_archived=false",
        headers={"Authorization": f"Bearer {director_a_token}"},
    )
    assert reg_active_only.status_code == 200
    assert reg_active_only.json()["total"] == 0

    # 3. Escalate to LEGAL_HOLD + TOXIC/REGULATORY_10Y retention -> blocks revision
    hold_resp = await client.put(
        f"/api/v1/reports/{report_id}/retention",
        headers={"Authorization": f"Bearer {director_a_token}"},
        json={
            "retention_policy_code": "REGULATORY_10Y",
            "archive_status": "LEGAL_HOLD",
            "change_reason": "NABL surveillance audit preservation order",
        },
    )
    assert hold_resp.status_code == 200
    assert hold_resp.json()["archive_status"] == "LEGAL_HOLD"
    assert hold_resp.json()["retention_policy_code"] == "REGULATORY_10Y"

    rev_blocked = await client.post(
        f"/api/v1/reports/{report_id}/revise",
        headers={"Authorization": f"Bearer {director_a_token}"},
        json={"revision_reason": "Blocked by legal hold"},
    )
    assert rev_blocked.status_code == 400
    assert "LEGAL_HOLD" in rev_blocked.text

    # Audit log entry recorded
    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant_a.id,
                    ConfigurationAuditLog.entity_id == report_id,
                    ConfigurationAuditLog.entity_type == "test_report_archival",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audits) == 2

    # 4. Cross-tenant isolation
    headers_b = {"Authorization": f"Bearer {b_token}"}
    assert (
        await client.get(f"/api/v1/reports/{report_id}/versions/history", headers=headers_b)
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/reports/{report_id}/archive",
            headers=headers_b,
            json={"archive_status": "ARCHIVED"},
        )
    ).status_code == 404
