"""Part L7.8 Notifications & Background Automations Tests.

Test Matrix:
1. Overdue test scanner: identifies and audits overdue test executions past scheduled date.
2. Pause duration breach scanner: detects executions exceeding tenant max_pause_duration_hours.
3. Dynamic event notification dispatch: loads seed template and formats notification audit.
4. Notification idempotency: duplicate event notifications with identical idempotency key are skipped.
5. Offline sync batch processing: processes queue of offline drafts with conflict handling.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.automation_tasks import TestingAutomationService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    ExecutionSettings,
    TestExecution,
    TestingAuditLog,
)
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


@pytest.fixture
async def auto_env(db_session: AsyncSession) -> dict[str, Any]:
    """Sets up an environment with an active test execution, job card, and settings."""
    await set_super_admin_context(db_session, True)

    suffix = uuid.uuid4().hex[:8]
    s = f"{suffix}_{uuid.uuid4().hex[:6]}"

    lab_type = (
        (await db_session.execute(text("SELECT id FROM laboratory_types LIMIT 1")))
        .scalars()
        .first()
    )
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_{suffix}",
            name=f"Testing Lab Type {suffix}",
            is_active=True,
        )
        db_session.add(lab_type_obj)
        await db_session.flush()
        lab_type_id = lab_type_obj.id
    elif hasattr(lab_type, "id"):
        lab_type_id = lab_type.id
    else:
        lab_type_id = lab_type

    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Facility {s}",
        legal_name=f"Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@facility.local",
        address_line1="123 Automation Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"tech_{suffix}@facility.local",
        normalized_email=f"tech_{suffix}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Section {s}",
        code=f"SEC_{s[:6].upper()}",
        is_active=True,
    )
    db_session.add(section)
    await db_session.flush()

    # Inward, Item, Sample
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
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{s[:6]}', '{cust_id}', '{user.id}', 'ACCEPTED')"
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

    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Auto Test', 'MT_{s[:6]}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )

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

    template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{suffix.upper()}",
        name=f"Template {suffix}",
        version=1,
        is_active=True,
        parameters=[
            {"id": "param1", "label": "Observation 1", "field_type": "DECIMAL"},
        ],
    )
    db_session.add(template)
    await db_session.flush()

    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, 'IN_PROGRESS')"
        )
    )

    # Job card scheduled yesterday to be overdue today
    jc_id = uuid.uuid4()
    past_date = date.today() - timedelta(days=2)
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{user.id}', '{past_date}', 'IN_PROGRESS')"
        )
    )

    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=user.id,
        status="IN_PROGRESS",
        started_at=datetime.now(UTC) - timedelta(days=2),
    )
    db_session.add(execution)
    await db_session.flush()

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
    )
    db_session.add(datasheet)

    settings = ExecutionSettings(
        tenant_id=tenant.id,
        max_pause_duration_hours=6,
    )
    db_session.add(settings)
    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "execution_id": execution.id,
        "datasheet_id": datasheet.id,
        "job_card_id": jc_id,
        "test_record_id": tr_id,
        "tr_number": f"TST_{s[:6]}",
    }


@pytest.mark.asyncio
async def test_scan_overdue_test_executions(
    db_session: AsyncSession,
    auto_env: dict[str, Any],
) -> None:
    """Test 1: Scans active executions where scheduled_date < today and logs audit alerts."""
    results = await TestingAutomationService.scan_overdue_executions(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
        target_date=date.today(),
    )
    assert results["total_overdue_flagged"] >= 1
    assert results["details"][str(auto_env["tenant_id"])] >= 1

    # Verify audit log created
    await set_tenant_context(db_session, auto_env["tenant_id"])
    audit_stmt = select(TestingAuditLog).where(
        TestingAuditLog.entity_id == auto_env["execution_id"],
        TestingAuditLog.action == "OVERDUE_ESCALATION",
    )
    audit = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit is not None
    assert "alert_title" in audit.details


@pytest.mark.asyncio
async def test_scan_prolonged_paused_executions(
    db_session: AsyncSession,
    auto_env: dict[str, Any],
) -> None:
    """Test 2: Scans paused executions exceeding max_pause_duration_hours (6 hours in settings)."""
    # Set execution to PAUSED 8 hours ago
    await set_tenant_context(db_session, auto_env["tenant_id"])
    stmt = select(TestExecution).where(TestExecution.id == auto_env["execution_id"])
    execution = (await db_session.execute(stmt)).scalars().first()
    assert execution is not None

    execution.status = "PAUSED"
    execution.paused_at = datetime.now(UTC) - timedelta(hours=8)
    await db_session.commit()

    results = await TestingAutomationService.scan_prolonged_paused_executions(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
    )
    assert results["breaches_flagged"] >= 1

    # Verify audit log
    audit_stmt = select(TestingAuditLog).where(
        TestingAuditLog.entity_id == auto_env["execution_id"],
        TestingAuditLog.action == "PAUSE_DURATION_BREACH",
    )
    audit = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit is not None
    assert audit.details["hours_paused"] >= 7.9


@pytest.mark.asyncio
async def test_dispatch_event_notification_with_template(
    db_session: AsyncSession,
    auto_env: dict[str, Any],
) -> None:
    """Test 3: Loads seed template and formats notification audit for TEST_STARTED."""
    context = {
        "test_id_number": auto_env["tr_number"],
        "technician_name": "Senior Technician",
        "test_name": "Compressive Strength Test",
        "job_card_number": "JC-2026-0001",
        "user_id": auto_env["user_id"],
    }

    resp = await TestingAutomationService.dispatch_event_notification(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
        execution_id=auto_env["execution_id"],
        event_code="TEST_STARTED",
        context=context,
        idempotency_key=f"notif:test:{auto_env['execution_id']}:1",
    )

    assert resp["status"] == "DISPATCHED"
    assert auto_env["tr_number"] in resp["title"]
    assert "Senior Technician" in resp["body"]


@pytest.mark.asyncio
async def test_dispatch_notification_idempotency(
    db_session: AsyncSession,
    auto_env: dict[str, Any],
) -> None:
    """Test 4: Duplicate notification dispatch with identical key is safely deduplicated."""
    key = f"notif:idemp:{uuid.uuid4()}"
    context = {"test_id_number": "TST-001"}

    # First dispatch
    resp1 = await TestingAutomationService.dispatch_event_notification(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
        execution_id=auto_env["execution_id"],
        event_code="TEST_STARTED",
        context=context,
        idempotency_key=key,
    )
    assert resp1["status"] in ("DISPATCHED", "SKIPPED_DUPLICATE")

    # Second dispatch with identical key
    resp2 = await TestingAutomationService.dispatch_event_notification(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
        execution_id=auto_env["execution_id"],
        event_code="TEST_STARTED",
        context=context,
        idempotency_key=key,
    )
    assert resp2["status"] == "SKIPPED_DUPLICATE"


@pytest.mark.asyncio
async def test_process_offline_sync_batch(
    db_session: AsyncSession,
    auto_env: dict[str, Any],
) -> None:
    """Test 5: Processes queued offline observation sync batch and updates draft."""
    sync_batch = [
        {
            "datasheet_id": str(auto_env["datasheet_id"]),
            "version": 1,
            "field_values": [
                {"parameter_id": "param1", "numeric_value": 78.4, "text_value": "78.4"},
            ],
            "change_reason": "Offline tablet sync",
        }
    ]

    res = await TestingAutomationService.process_offline_sync_batch(
        session=db_session,
        tenant_id=auto_env["tenant_id"],
        user_id=auto_env["user_id"],
        sync_batch=sync_batch,
    )

    assert res["total_items"] == 1
    assert res["processed"] == 1
    assert len(res["errors"]) == 0

    # Verify datasheet version incremented
    await set_tenant_context(db_session, auto_env["tenant_id"])
    stmt = select(DatasheetRecord).where(DatasheetRecord.id == auto_env["datasheet_id"])
    ds = (await db_session.execute(stmt)).scalars().first()
    assert ds is not None
    assert ds.version == 2
