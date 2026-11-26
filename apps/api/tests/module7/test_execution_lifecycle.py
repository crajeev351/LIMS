"""Part L7.2 Test Execution Lifecycle, Technician Dashboard & Sample Verification Tests.

Test Matrix:
1. Technician workbench dashboard metrics (assigned, in-progress, draft datasheets, overdue).
2. Scoped Job Card execution context retrieval with pinned versions & required sample checks.
3. Scoped access control: unauthorized technician blocked with 403 Forbidden.
4. Test execution initiation with complete sample verification checklist.
5. Missing mandatory sample verification checks rejected with ValidationError.
6. Failed physical sample verification blocked for technician.
7. Equipment calibration lockout enforcement at execution start.
8. Execution pause and resume with dynamic reason audit and duration tracking.
9. Execution completion and automatic Job Card status synchronization.
10. Operational issue raising (ON_HOLD transition with audit logging).
11. Append-only event ledger verification across full lifecycle.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.equipment.models import Instrument
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.models import (
    ExecutionSettings,
)
from app.modules.testing_execution.schemas import (
    ExecutionCompletePayload,
    ExecutionIssuePayload,
    ExecutionPausePayload,
    ExecutionResumePayload,
    ExecutionStartPayload,
    SampleVerificationCheckItem,
    SampleVerificationPayload,
)
from app.modules.testing_execution.service import ExecutionService
from app.modules.users.models import LaboratorySection, User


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


async def setup_test_environment(session: AsyncSession, suffix: str) -> dict[str, Any]:
    """Provisions a test tenant, two users (technician & unauthorized), section, inward, sample, and pinned test."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(code=f"TYP_{suffix[:4]}", name=f"Type {suffix}")
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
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
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # Technician user
    tech_user = User(
        email=f"tech_{s}@facility.local",
        normalized_email=f"tech_{s}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    session.add(tech_user)

    # Other unauthorized user
    other_user = User(
        email=f"other_{s}@facility.local",
        normalized_email=f"other_{s}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    session.add(other_user)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Section {s}",
        code=f"SEC_{s[:6].upper()}",
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # Customer and Inward
    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id = uuid.uuid4()
    sample_id = uuid.uuid4()

    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant.id}', 'CUST_{s[:6]}', 'Customer {suffix}')"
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
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Material {suffix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{s[:6]}', 1)"
        )
    )

    # Master Test and Enabled Test
    master_test_id = uuid.uuid4()
    mt_code = f"MT_{s[:4]}_{uuid.uuid4().hex[:6]}"
    await session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Tensile Test', '{mt_code}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )

    # Datasheet Template
    tpl_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO datasheet_templates (id, tenant_id, code, name, version, is_published, parameters) "
            f"VALUES ('{tpl_id}', '{tenant.id}', 'TPL_{s[:6]}', 'Template {suffix}', 1, true, '[]'::jsonb)"
        )
    )

    # Test Request & Item
    req_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) "
            f"VALUES ('{req_id}', '{tenant.id}', '{inw_id}', 'REQ_{s[:6]}', 'CONFIRMED')"
        )
    )
    tri_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id}', '{tenant.id}', '{req_id}', '{item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )

    # Test Record
    tr_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{tpl_id}', 1, 'ASSIGNED')"
        )
    )

    # Job Card & Item
    jc_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{tech_user.id}', '{date.today()}', 'ASSIGNED')"
        )
    )
    sched_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id}', '{tenant.id}', '{tr_id}', '{section.id}', '{date.today()}', '{date.today()}', '09:00', '11:00', 120)"
        )
    )
    jci_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id}', '{tenant.id}', '{jc_id}', '{tr_id}', '{sched_id}', '{sample_id}', 1)"
        )
    )

    # Execution Settings
    settings = ExecutionSettings(
        tenant_id=tenant.id,
        required_sample_verification_checks=[
            "IDENTITY",
            "CONDITION",
            "CONTAINER",
            "SEAL",
            "QUANTITY",
        ],
        allow_technician_pause=True,
        max_pause_duration_hours=12,
        equipment_calibration_enforcement="BLOCK",
        max_attachment_size_mb=15,
        allowed_attachment_mimes=["image/jpeg", "image/png", "application/pdf"],
        offline_sync_max_batch_size=25,
        offline_cache_ttl_hours=48,
        idempotency_ttl_seconds=3600,
    )
    session.add(settings)

    # Reason catalogue entry
    reason_id = uuid.uuid4()
    await session.execute(
        text(
            f"INSERT INTO reason_catalogue (id, tenant_id, category, code, title, description, is_active) "
            f"VALUES ('{reason_id}', '{tenant.id}', 'HOLD', 'EQUIPMENT_MAINTENANCE', 'Equipment Maintenance', 'Equipment temporary failure', true)"
        )
    )

    await session.flush()
    await set_super_admin_context(session, False)

    return {
        "tenant_id": tenant.id,
        "lab_id": lab.id,
        "tech_user_id": tech_user.id,
        "other_user_id": other_user.id,
        "job_card_id": jc_id,
        "test_record_id": tr_id,
        "template_id": tpl_id,
        "reason_id": reason_id,
    }


def make_valid_verification_payload() -> SampleVerificationPayload:
    """Helper returning all 5 mandatory sample verification checks passing."""
    return SampleVerificationPayload(
        checks=[
            SampleVerificationCheckItem(
                check_code="IDENTITY", passed=True, remarks="Matches label"
            ),
            SampleVerificationCheckItem(check_code="CONDITION", passed=True, remarks="Intact"),
            SampleVerificationCheckItem(check_code="CONTAINER", passed=True, remarks="Sealed box"),
            SampleVerificationCheckItem(
                check_code="SEAL", passed=True, remarks="Security seal intact"
            ),
            SampleVerificationCheckItem(
                check_code="QUANTITY", passed=True, remarks="3 specimens confirmed"
            ),
        ],
        overall_passed=True,
        remarks="Physical verification completed satisfactorily",
    )


@pytest.mark.asyncio
async def test_technician_dashboard_metrics(db_session: AsyncSession) -> None:
    """Verifies technician dashboard aggregates assigned job cards, in-progress runs, and draft counts."""
    env = await setup_test_environment(db_session, "dash")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]

    dashboard = await ExecutionService.get_technician_dashboard(
        db=db_session,
        tenant_id=tenant_id,
        user_id=tech_id,
    )

    assert dashboard.assigned_count >= 1
    assert dashboard.in_progress_count == 0
    assert len(dashboard.assigned_job_cards) >= 1
    assert dashboard.assigned_job_cards[0]["id"] == str(env["job_card_id"])


@pytest.mark.asyncio
async def test_job_card_execution_context_authorized(db_session: AsyncSession) -> None:
    """Verifies assigned technician accesses execution context with pinned versions & required checks."""
    env = await setup_test_environment(db_session, "ctx_ok")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]
    jc_id = env["job_card_id"]

    ctx = await ExecutionService.get_job_card_execution_context(
        db=db_session,
        tenant_id=tenant_id,
        job_card_id=jc_id,
        user_id=tech_id,
    )

    assert ctx.job_card_id == jc_id
    assert ctx.status == "ASSIGNED"
    assert len(ctx.required_sample_checks) == 5
    assert "IDENTITY" in ctx.required_sample_checks
    assert len(ctx.test_items) == 1
    assert ctx.test_items[0]["pinned_datasheet_template_id"] == str(env["template_id"])


@pytest.mark.asyncio
async def test_job_card_execution_context_unauthorized_blocked(db_session: AsyncSession) -> None:
    """Verifies unassigned technician is blocked from accessing another technician's job card."""
    env = await setup_test_environment(db_session, "ctx_blk")
    tenant_id = env["tenant_id"]
    other_id = env["other_user_id"]
    jc_id = env["job_card_id"]

    with pytest.raises(ForbiddenError) as exc_info:
        await ExecutionService.get_job_card_execution_context(
            db=db_session,
            tenant_id=tenant_id,
            job_card_id=jc_id,
            user_id=other_id,
            is_supervisor=False,
        )
    assert "not assigned" in str(exc_info.value)


@pytest.mark.asyncio
async def test_start_execution_with_valid_sample_verification(db_session: AsyncSession) -> None:
    """Verifies execution start transitions status to IN_PROGRESS, provisions DRAFT datasheet, and logs START event."""
    env = await setup_test_environment(db_session, "start_ok")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]
    jc_id = env["job_card_id"]
    tr_id = env["test_record_id"]

    payload = ExecutionStartPayload(
        job_card_id=jc_id,
        test_record_id=tr_id,
        verification=make_valid_verification_payload(),
        remarks="Starting initial tensile run",
    )

    exec_resp = await ExecutionService.start_execution(
        db=db_session,
        tenant_id=tenant_id,
        user_id=tech_id,
        payload=payload,
    )

    assert exec_resp.status == "IN_PROGRESS"
    assert exec_resp.sample_verified is True
    assert exec_resp.sample_verification_mismatch is False
    assert exec_resp.started_at is not None

    # Check append-only event recorded
    events = await ExecutionService.get_execution_events(
        db=db_session, tenant_id=tenant_id, execution_id=exec_resp.id
    )
    assert len(events) == 1
    assert events[0].event_type == "START"
    assert events[0].to_status == "IN_PROGRESS"
    assert events[0].triggered_by_user_id == tech_id

    # Check DatasheetRecord auto-provisioned in DRAFT
    ds_res = await db_session.execute(
        text(
            f"SELECT status, is_locked FROM datasheet_records WHERE execution_id = '{exec_resp.id}'"
        )
    )
    ds_row = ds_res.fetchone()
    assert ds_row is not None
    assert ds_row[0] == "DRAFT"
    assert ds_row[1] is False

    # Check JobCard status synchronized to IN_PROGRESS
    jc_res = await db_session.execute(text(f"SELECT status FROM job_cards WHERE id = '{jc_id}'"))
    assert jc_res.fetchone()[0] == "IN_PROGRESS"


@pytest.mark.asyncio
async def test_start_execution_missing_mandatory_check_fails(db_session: AsyncSession) -> None:
    """Verifies starting execution with omitted required verification check is rejected."""
    env = await setup_test_environment(db_session, "miss_chk")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]

    # Provide only 3 of 5 required checks
    incomplete_payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=SampleVerificationPayload(
            checks=[
                SampleVerificationCheckItem(check_code="IDENTITY", passed=True),
                SampleVerificationCheckItem(check_code="CONDITION", passed=True),
            ],
            overall_passed=True,
        ),
    )

    with pytest.raises(ValidationError) as exc_info:
        await ExecutionService.start_execution(
            db=db_session,
            tenant_id=tenant_id,
            user_id=tech_id,
            payload=incomplete_payload,
        )
    assert "Missing mandatory sample verification checks" in str(exc_info.value)


@pytest.mark.asyncio
async def test_start_execution_failed_sample_check_blocked(db_session: AsyncSession) -> None:
    """Verifies testing execution cannot start when physical specimen verification fails."""
    env = await setup_test_environment(db_session, "fail_chk")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]

    failed_payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=SampleVerificationPayload(
            checks=[
                SampleVerificationCheckItem(check_code="IDENTITY", passed=True),
                SampleVerificationCheckItem(
                    check_code="CONDITION", passed=False, remarks="Specimen chipped"
                ),
                SampleVerificationCheckItem(check_code="CONTAINER", passed=True),
                SampleVerificationCheckItem(check_code="SEAL", passed=True),
                SampleVerificationCheckItem(check_code="QUANTITY", passed=True),
            ],
            overall_passed=False,
            remarks="Defective specimen received",
        ),
    )

    with pytest.raises(ValidationError) as exc_info:
        await ExecutionService.start_execution(
            db=db_session,
            tenant_id=tenant_id,
            user_id=tech_id,
            payload=failed_payload,
            is_supervisor=False,
        )
    assert "Physical sample verification failed on checks: CONDITION" in str(exc_info.value)


@pytest.mark.asyncio
async def test_start_execution_equipment_calibration_lockout(db_session: AsyncSession) -> None:
    """Verifies starting test with an uncalibrated instrument triggers calibration lockout."""
    env = await setup_test_environment(db_session, "eq_lock")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]

    # Provision expired instrument
    inst_id = uuid.uuid4()
    await set_tenant_context(db_session, tenant_id)
    inst = Instrument(
        id=inst_id,
        tenant_id=tenant_id,
        laboratory_id=env["lab_id"],
        instrument_id=f"EQ_{uuid.uuid4().hex[:6]}",
        name="Digital Caliper",
        status="OUT_OF_SERVICE",
        is_active=True,
    )
    db_session.add(inst)
    await db_session.flush()

    payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
        equipment_ids=[inst_id],
    )

    with pytest.raises(ValidationError) as exc_info:
        await ExecutionService.start_execution(
            db=db_session,
            tenant_id=tenant_id,
            user_id=tech_id,
            payload=payload,
        )
    assert "Cannot use instrument" in str(exc_info.value)
    assert "Calibration compliance enforced" in str(exc_info.value)


@pytest.mark.asyncio
async def test_pause_and_resume_execution_lifecycle(db_session: AsyncSession) -> None:
    """Verifies pause with reason code, resume duration accumulation, and event ledger logging."""
    env = await setup_test_environment(db_session, "pause_res")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]
    reason_id = env["reason_id"]

    # Start
    start_payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
    )
    exec_resp = await ExecutionService.start_execution(
        db=db_session, tenant_id=tenant_id, user_id=tech_id, payload=start_payload
    )

    # Pause
    pause_payload = ExecutionPausePayload(reason_id=reason_id, remarks="Machine oil top-up")
    paused = await ExecutionService.pause_execution(
        db=db_session,
        tenant_id=tenant_id,
        execution_id=exec_resp.id,
        user_id=tech_id,
        payload=pause_payload,
    )
    assert paused.status == "PAUSED"
    assert paused.paused_at is not None
    assert paused.hold_reason_id == reason_id

    # Resume
    resume_payload = ExecutionResumePayload(remarks="Resuming after oil maintenance")
    resumed = await ExecutionService.resume_execution(
        db=db_session,
        tenant_id=tenant_id,
        execution_id=exec_resp.id,
        user_id=tech_id,
        payload=resume_payload,
    )
    assert resumed.status == "IN_PROGRESS"
    assert resumed.paused_at is None
    assert resumed.resumed_at is not None

    # Verify event trail: START -> PAUSE -> RESUME
    events = await ExecutionService.get_execution_events(
        db=db_session, tenant_id=tenant_id, execution_id=exec_resp.id
    )
    assert len(events) == 3
    assert [e.event_type for e in events] == ["START", "PAUSE", "RESUME"]


@pytest.mark.asyncio
async def test_complete_execution_and_job_card_sync(db_session: AsyncSession) -> None:
    """Verifies completion of test execution synchronizes Job Card status to COMPLETED."""
    env = await setup_test_environment(db_session, "comp_jc")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]
    jc_id = env["job_card_id"]

    start_payload = ExecutionStartPayload(
        job_card_id=jc_id,
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
    )
    exec_resp = await ExecutionService.start_execution(
        db=db_session, tenant_id=tenant_id, user_id=tech_id, payload=start_payload
    )

    comp_payload = ExecutionCompletePayload(remarks="All test cycles successfully finished")
    completed = await ExecutionService.complete_execution(
        db=db_session,
        tenant_id=tenant_id,
        execution_id=exec_resp.id,
        user_id=tech_id,
        payload=comp_payload,
    )
    assert completed.status == "COMPLETED"
    assert completed.completed_at is not None

    # JobCard must be COMPLETED because all items on it are completed
    jc_res = await db_session.execute(text(f"SELECT status FROM job_cards WHERE id = '{jc_id}'"))
    assert jc_res.fetchone()[0] == "COMPLETED"


@pytest.mark.asyncio
async def test_raise_issue_puts_execution_on_hold(db_session: AsyncSession) -> None:
    """Verifies raising an issue transitions execution to ON_HOLD with audit reason."""
    env = await setup_test_environment(db_session, "issue_hold")
    tenant_id = env["tenant_id"]
    tech_id = env["tech_user_id"]
    reason_id = env["reason_id"]

    start_payload = ExecutionStartPayload(
        job_card_id=env["job_card_id"],
        test_record_id=env["test_record_id"],
        verification=make_valid_verification_payload(),
    )
    exec_resp = await ExecutionService.start_execution(
        db=db_session, tenant_id=tenant_id, user_id=tech_id, payload=start_payload
    )

    issue_payload = ExecutionIssuePayload(
        reason_id=reason_id,
        remarks="Hydraulic actuator pressure drop detected during calibration check",
    )
    on_hold = await ExecutionService.raise_issue(
        db=db_session,
        tenant_id=tenant_id,
        execution_id=exec_resp.id,
        user_id=tech_id,
        payload=issue_payload,
    )
    assert on_hold.status == "ON_HOLD"
    assert on_hold.hold_reason_id == reason_id
    assert "Hydraulic actuator" in on_hold.remarks

    events = await ExecutionService.get_execution_events(
        db=db_session, tenant_id=tenant_id, execution_id=exec_resp.id
    )
    assert events[-1].event_type == "ISSUE_RAISED"
    assert events[-1].to_status == "ON_HOLD"
