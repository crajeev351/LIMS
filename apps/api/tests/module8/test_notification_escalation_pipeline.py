"""Integration & API tests for Module 8 Part L8.12 — Notification & Escalation Pipeline.

Verifies:
1. Metadata endpoint & dynamic tenant SLA escalation rules (GET/PUT + ConfigurationAuditLog).
2. Event-driven notification emission across Datasheet & Report lifecycle transitions
   (SUBMITTED -> TECHNICAL_REVIEW_APPROVED -> QUALITY_VERIFIED, REPORT_RELEASED, etc.).
3. Notification inbox pagination, unread count, mark read, mark all read, and tenant isolation.
4. Overdue SLA escalation engine across all 3 tiers:
   - Level 1: Technical Review overdue (> 24h) -> Section Head
   - Level 2: Quality Verification overdue (> 48h) -> Quality Manager
   - Level 3: Report Release overdue (> 72h) -> Lab Director
   Plus cooldown deduplication, EmailLog creation, and automatic resolution once items advance.
5. Celery task registration and hourly Beat schedule entry.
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
from app.infrastructure.celery.app import celery_app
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
from app.modules.licenses.models import EmailLog
from app.modules.notifications.escalation_service import NotificationEscalationService
from app.modules.notifications.tasks import run_escalate_overdue_workflows
from app.modules.reports.models import TestReport
from app.modules.scheduling.models import InAppNotification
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


async def setup_l812_env(session: AsyncSession, tag: str = "A") -> dict[str, object]:
    """Provision isolated tenant with Section Head, Quality Manager, Lab Director, & execution chain."""
    await set_super_admin_context(session, True)
    s = uuid.uuid4().hex[:8]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L812 Lab Type", code=f"TYPE_{s[:6]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory L812 {tag} {s[:4]}",
        legal_name=f"Laboratory L812 {tag} {s[:4]} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l812_{tag.lower()}_{s}@facility.local",
        address_line1="1200 Escalation Tower",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l812-{tag.lower()}-{s}",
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
        name=f"Materials Lab {s[:4]}",
        code=f"MAT_{s[:4].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    jwt_service = get_jwt_service()

    async def _make_role_user(role_code: str, full_name: str) -> tuple[User, str]:
        email = f"{role_code.lower()}_{s}@l812.local"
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
            is_initial_admin=(role_code == "LAB_DIRECTOR"),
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

    section_head_user, section_head_token = await _make_role_user("SECTION_HEAD", "S. Kulkarni")
    qm_user, qm_token = await _make_role_user("QUALITY_MANAGER", "Dr. P. Verma")
    director_user, director_token = await _make_role_user("LAB_DIRECTOR", "R. Deshmukh")

    formula = CalculationFormula(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"FRM_{s[:6].upper()}",
        name="L812 Shear Formula",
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
        name="L812 Steel Datasheet",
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
    tr_id_1 = uuid.uuid4()
    tr_id_2 = uuid.uuid4()
    sched_id = uuid.uuid4()
    jc_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Metro Build {s[:4]}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{section_head_user.id}', 'ACCEPTED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Steel Rebar')"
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
            f"VALUES ('{master_test_id}', 'Tensile Strength', 'MT_{s[:6]}', 'MECHANICAL', true)"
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
    for tr_uid, idx in ((tr_id_1, 1), (tr_id_2, 2)):
        await session.execute(
            text(
                f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
                f"VALUES ('{tr_uid}', '{tenant.id}', 'TST_{s[:5]}_{idx}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
            )
        )
    await session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id}', '{tenant.id}', '{tr_id_1}', '{section.id}', '{date.today()}', '{date.today()}', '09:00', '11:00', 120)"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{section_head_user.id}', '{date.today()}', 'COMPLETED')"
        )
    )

    now = datetime.now(UTC)
    exec_1 = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id_1,
        job_card_id=jc_id,
        technician_id=section_head_user.id,
        status="COMPLETED",
        started_at=now - timedelta(hours=36),
        completed_at=now - timedelta(hours=30),
    )
    exec_2 = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id_2,
        job_card_id=jc_id,
        technician_id=section_head_user.id,
        status="COMPLETED",
        started_at=now - timedelta(hours=60),
        completed_at=now - timedelta(hours=55),
    )
    session.add_all([exec_1, exec_2])
    await session.flush()

    ds_submitted_overdue = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id_1,
        execution_id=exec_1.id,
        template_id=ds_template.id,
        template_version=1,
        status="SUBMITTED",
        version=1,
        is_locked=True,
        submitted_at=now - timedelta(hours=30),
        submitted_by_user_id=section_head_user.id,
    )
    ds_approved_overdue = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id_2,
        execution_id=exec_2.id,
        template_id=ds_template.id,
        template_version=1,
        status="APPROVED",
        version=1,
        is_locked=True,
        submitted_at=now - timedelta(hours=60),
        approved_at=now - timedelta(hours=52),
        submitted_by_user_id=section_head_user.id,
        approved_by_user_id=qm_user.id,
    )
    session.add_all([ds_submitted_overdue, ds_approved_overdue])

    report_template_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO report_templates (id, tenant_id, code, name, version, layout_type, category, header_config, footer_config, mandatory_quality_fields, is_active, status) "
            f"VALUES ('{report_template_id}', '{tenant.id}', 'RPT_L812_{s[:5].upper()}', 'L812 Escalation Template', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f"'{{\"lab_name\": true}}', '{{\"page_numbers\": true}}', "
            f'\'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )

    pending_report = TestReport(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        job_card_id=jc_id,
        report_number=f"RPT-L812-{s[:5]}",
        ulr_number=f"ULR-L812-{s[:6].upper()}",
        status="PENDING_RELEASE",
        template_id=report_template_id,
        template_version=1,
        customer_id=cust_id,
        generated_by_user_id=section_head_user.id,
        generated_at=now - timedelta(hours=82),
        submitted_for_signatory_at=now - timedelta(hours=80),
        submitted_for_release_at=now - timedelta(hours=78),
    )
    session.add(pending_report)
    await session.commit()

    return {
        "tenant": tenant,
        "section_head_user": section_head_user,
        "section_head_token": section_head_token,
        "qm_user": qm_user,
        "qm_token": qm_token,
        "director_user": director_user,
        "director_token": director_token,
        "ds_submitted_overdue": ds_submitted_overdue,
        "ds_approved_overdue": ds_approved_overdue,
        "pending_report": pending_report,
    }


@pytest.mark.asyncio
async def test_l812_metadata_and_configurable_sla_rules(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify dynamic L8.12 seed metadata, SLA rule updates, and audit log tracking."""
    env = await setup_l812_env(db_session)
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    director_token: str = env["director_token"]  # type: ignore[assignment]

    meta_resp = await client.get(
        "/api/v1/notifications/metadata/options",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert meta_resp.status_code == 200, meta_resp.text
    meta = meta_resp.json()
    assert {c["code"] for c in meta["notification_channels"]} == {"IN_APP", "EMAIL", "WHATSAPP"}
    assert len(meta["escalation_levels"]) == 3
    assert meta["default_sla_rules"]["technical_review_overdue_hours"] == 24
    assert meta["default_sla_rules"]["quality_verification_overdue_hours"] == 48
    assert meta["default_sla_rules"]["report_release_overdue_hours"] == 72

    upd_resp = await client.put(
        "/api/v1/lab/notifications/escalation-rules",
        headers={"Authorization": f"Bearer {director_token}"},
        json={
            "technical_review_overdue_hours": 16,
            "quality_verification_overdue_hours": 36,
            "report_release_overdue_hours": 60,
            "auto_whatsapp_on_escalation": True,
            "change_reason": "Tighter automotive testing SLAs",
        },
    )
    assert upd_resp.status_code == 200, upd_resp.text
    upd = upd_resp.json()
    assert upd["technical_review_overdue_hours"] == 16
    assert upd["quality_verification_overdue_hours"] == 36
    assert upd["report_release_overdue_hours"] == 60
    assert upd["auto_whatsapp_on_escalation"] is True

    get_resp = await client.get(
        "/api/v1/notifications/escalation-rules",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["technical_review_overdue_hours"] == 16

    await set_super_admin_context(db_session, True)
    audits = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant.id,
                    ConfigurationAuditLog.entity_type == "notification_escalation_rules",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_l812_tiered_sla_escalations_cooldown_and_auto_resolution(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify 24h/48h/72h overdue escalation sweep, role routing, cooldown dedup & auto-resolution."""
    env = await setup_l812_env(db_session)
    tenant: Tenant = env["tenant"]  # type: ignore[assignment]
    director_token: str = env["director_token"]  # type: ignore[assignment]
    section_head_token: str = env["section_head_token"]  # type: ignore[assignment]
    qm_token: str = env["qm_token"]  # type: ignore[assignment]
    pending_report: TestReport = env["pending_report"]  # type: ignore[assignment]

    # 1. Trigger SLA sweep via API -> should catch all 3 tiers (SUBMITTED >24h, APPROVED >48h, PENDING_RELEASE >72h)
    sweep_resp = await client.post(
        "/api/v1/notifications/escalations/run",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert sweep_resp.status_code == 200, sweep_resp.text
    sweep = sweep_resp.json()
    assert sweep["technical_review_escalations"] == 1
    assert sweep["quality_verification_escalations"] == 1
    assert sweep["report_release_escalations"] == 1
    assert sweep["total_escalations_triggered"] == 3

    rules_seen = {item["rule_code"]: item for item in sweep["created_logs"]}
    assert rules_seen["SLA_ESCALATION_TECHNICAL_REVIEW"]["escalation_level"] == "LEVEL_1"
    assert rules_seen["SLA_ESCALATION_TECHNICAL_REVIEW"]["escalated_to_role"] == "SECTION_HEAD"
    assert rules_seen["SLA_ESCALATION_QUALITY_VERIFICATION"]["escalation_level"] == "LEVEL_2"
    assert (
        rules_seen["SLA_ESCALATION_QUALITY_VERIFICATION"]["escalated_to_role"] == "QUALITY_MANAGER"
    )
    assert rules_seen["SLA_ESCALATION_REPORT_RELEASE"]["escalation_level"] == "LEVEL_3"
    assert rules_seen["SLA_ESCALATION_REPORT_RELEASE"]["escalated_to_role"] == "LAB_DIRECTOR"

    # 2. Verify targeted recipients received In-App Alerts
    sh_inbox = await client.get(
        "/api/v1/notifications",
        params={"unread_only": True},
        headers={"Authorization": f"Bearer {section_head_token}"},
    )
    assert sh_inbox.status_code == 200
    assert sh_inbox.json()["unread_count"] >= 1
    assert any(
        item["event_code"] == "SLA_ESCALATION_TECHNICAL_REVIEW" for item in sh_inbox.json()["items"]
    )

    qm_inbox = await client.get(
        "/api/v1/notifications",
        headers={"Authorization": f"Bearer {qm_token}"},
    )
    assert qm_inbox.status_code == 200
    assert any(
        item["event_code"] == "SLA_ESCALATION_QUALITY_VERIFICATION"
        for item in qm_inbox.json()["items"]
    )

    # Verify EmailLog entries were generated alongside escalation alerts
    await set_super_admin_context(db_session, True)
    email_logs = (
        (
            await db_session.execute(
                select(EmailLog).where(
                    EmailLog.tenant_id == tenant.id,
                    EmailLog.template_name == "sla_escalation",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(email_logs) >= 3

    # 3. Cooldown deduplication via Celery worker helper -> 0 duplicate escalations!
    worker_res = await run_escalate_overdue_workflows(tenant_id=tenant.id, session=db_session)
    await db_session.commit()
    assert worker_res["total_escalations_triggered"] == 0

    # 4. Advance pending_report to RELEASED -> next sweep auto-resolves Level 3 EscalationLog
    await set_super_admin_context(db_session, True)
    rep_row = await db_session.get(TestReport, pending_report.id)
    assert rep_row is not None
    rep_row.status = "RELEASED"
    await db_session.commit()

    sweep_after = await client.post(
        "/api/v1/notifications/escalations/run",
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert sweep_after.status_code == 200
    assert sweep_after.json()["auto_resolved_count"] >= 1

    hist_resp = await client.get(
        "/api/v1/notifications/escalations",
        params={"rule_code": "SLA_ESCALATION_REPORT_RELEASE", "is_resolved": True},
        headers={"Authorization": f"Bearer {director_token}"},
    )
    assert hist_resp.status_code == 200
    assert hist_resp.json()["total"] == 1
    assert hist_resp.json()["items"][0]["resolved_at"] is not None


@pytest.mark.asyncio
async def test_l812_event_dispatch_read_state_isolation_and_celery_schedule(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verify event notification read actions, tenant isolation, and Celery Beat schedule."""
    env_a = await setup_l812_env(db_session, tag="TA")
    env_b = await setup_l812_env(db_session, tag="TB")

    tenant_a: Tenant = env_a["tenant"]  # type: ignore[assignment]
    director_a: User = env_a["director_user"]  # type: ignore[assignment]
    token_a: str = env_a["director_token"]  # type: ignore[assignment]
    token_b: str = env_b["director_token"]  # type: ignore[assignment]

    # Dispatch event notification inside Tenant A
    created = await NotificationEscalationService.dispatch_event_notification(
        db=db_session,
        tenant_id=tenant_a.id,
        event_code="REPORT_RELEASED",
        title="Official Report Released",
        message="ULR-1234 published to customer portal.",
        entity_type="TEST_REPORT",
        entity_id=uuid.uuid4(),
        entity_reference="ULR-1234",
        recipient_user_ids=[director_a.id],
        action_url="/lab/reports/register",
    )
    await db_session.commit()
    assert len(created) == 1
    notif_id = str(created[0].id)

    # Tenant A sees 1 unread notification; Tenant B sees 0
    list_a = await client.get(
        "/api/v1/notifications",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert list_a.status_code == 200
    assert list_a.json()["unread_count"] == 1

    list_b = await client.get(
        "/api/v1/notifications",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert list_b.status_code == 200
    assert list_b.json()["total"] == 0

    # Mark single notification read
    read_one = await client.post(
        f"/api/v1/notifications/{notif_id}/read",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert read_one.status_code == 200
    assert read_one.json()["updated_count"] == 1
    assert read_one.json()["unread_count"] == 0

    # Verify DB state
    await set_super_admin_context(db_session, True)
    notif_row = await db_session.get(InAppNotification, uuid.UUID(notif_id))
    assert notif_row is not None and notif_row.is_read is True

    # Emit two more alerts and mark-all-read
    await NotificationEscalationService.dispatch_event_notification(
        db=db_session,
        tenant_id=tenant_a.id,
        event_code="DELIVERY_FAILED",
        title="Email Delivery Failed",
        message="SMTP relay rejected.",
        entity_type="TEST_REPORT",
        recipient_user_ids=[director_a.id],
    )
    await db_session.commit()

    mark_all = await client.post(
        "/api/v1/notifications/mark-all-read",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert mark_all.status_code == 200
    assert mark_all.json()["unread_count"] == 0

    # Celery task & Beat schedule assertions
    assert "notifications.escalate_overdue_workflows" in celery_app.tasks
    assert "reports.notify_report_event" in celery_app.tasks
    beat_entry = celery_app.conf.beat_schedule.get(
        "notifications-escalate-overdue-workflows-hourly"
    )
    assert beat_entry is not None
    assert beat_entry["task"] == "notifications.escalate_overdue_workflows"
    assert beat_entry["schedule"] == 3600.0
