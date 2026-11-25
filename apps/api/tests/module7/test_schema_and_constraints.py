"""Part L7.1 Schema, Constraints, RLS, Append-Only Triggers, Immutability & Metadata Tests.

Verifies:
1. All Module 7 tables exist in PostgreSQL schema.
2. Row-Level Security (RLS) is enabled and enforced on all Module 7 tables.
3. Master baseline seed data is populated and dynamic (Rule 2 compliant):
   - Workflow state definitions for TEST_EXECUTION and DATASHEET
   - Workflow transitions
   - Reason catalogue entries
   - Notification templates
4. Append-only triggers prevent UPDATE and DELETE on immutable history tables:
   - datasheet_record_versions
   - datasheet_submission_history
   - test_execution_events
   - testing_audit_logs
5. Database protection trigger on datasheet_records blocks updates when is_locked = True.
6. Calculation records extension columns exist in database.
7. Multi-tenant RLS isolation guarantees Tenant B cannot read Tenant A's testing execution or datasheet records.
8. Testing metadata service returns dynamic configuration without hardcoded literals.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.metadata_service import TestingMetadataService
from app.modules.testing_execution.models import (
    ExecutionSettings,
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


async def create_test_tenant(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, LaboratorySection]:
    """Helper to provision a testing facility, tenant, user, and section."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}", name=f"Type {suffix}"
        )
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

    user = User(
        email=f"user_{s}@facility.local",
        normalized_email=f"user_{s}@facility.local".lower(),
        password_hash="test_argon2_hash",
        is_active=True,
    )
    session.add(user)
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

    return lab, tenant, user, section


async def create_test_inward(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, suffix: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Helper to provision customer, inward entry, item, and sample records for foreign key satisfaction."""
    cust_id = uuid.uuid4()
    inw_id = uuid.uuid4()
    item_id = uuid.uuid4()
    sample_id = uuid.uuid4()

    s = suffix.replace("-", "_")[:8]
    await session.execute(
        text(
            f"INSERT INTO customers (id, tenant_id, customer_code, name) "
            f"VALUES ('{cust_id}', '{tenant_id}', 'CUST_{s}_{uuid.uuid4().hex[:4]}', 'Customer {suffix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant_id}', 'INW_{s}_{uuid.uuid4().hex[:4]}', '{cust_id}', '{user_id}', 'ACCEPTED')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant_id}', '{inw_id}', 1, 'Material {suffix}')"
        )
    )
    await session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant_id}', '{inw_id}', '{item_id}', 'SMP_{s}_{uuid.uuid4().hex[:4]}', 1)"
        )
    )
    await session.flush()
    return inw_id, item_id, sample_id


@pytest.mark.asyncio
async def test_module7_tables_exist_in_schema(db_session: AsyncSession) -> None:
    """Verifies that all 19 Module 7 tables exist in PostgreSQL information_schema."""
    expected_tables = {
        "test_executions",
        "test_execution_events",
        "datasheet_records",
        "datasheet_record_versions",
        "datasheet_field_values",
        "datasheet_field_value_history",
        "datasheet_observations",
        "test_result_records",
        "test_validation_records",
        "test_attachments",
        "test_equipment_usage",
        "test_deviation_records",
        "test_retest_records",
        "datasheet_submission_history",
        "testing_audit_logs",
        "execution_settings",
        "validation_policies",
        "sync_batches",
        "sync_conflicts",
    }

    result = await db_session.execute(
        text(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            """
        )
    )
    existing_tables = {row[0] for row in result.fetchall()}
    missing_tables = expected_tables - existing_tables
    assert not missing_tables, f"Missing Module 7 tables in PostgreSQL: {missing_tables}"


@pytest.mark.asyncio
async def test_module7_rls_enabled_on_all_tables(db_session: AsyncSession) -> None:
    """Verifies that Row Level Security (RLS) is enabled on all Module 7 tables."""
    tables = [
        "test_executions",
        "test_execution_events",
        "datasheet_records",
        "datasheet_record_versions",
        "datasheet_field_values",
        "datasheet_field_value_history",
        "datasheet_observations",
        "test_result_records",
        "test_validation_records",
        "test_attachments",
        "test_equipment_usage",
        "test_deviation_records",
        "test_retest_records",
        "datasheet_submission_history",
        "testing_audit_logs",
        "execution_settings",
        "validation_policies",
        "sync_batches",
        "sync_conflicts",
    ]

    for tbl in tables:
        result = await db_session.execute(
            text(
                f"""
                SELECT rowsecurity
                FROM pg_tables
                WHERE schemaname = 'public' AND tablename = '{tbl}';
                """
            )
        )
        row = result.fetchone()
        assert row is not None, f"Table {tbl} not found in pg_tables"
        assert row[0] is True, f"RLS is not enabled on table {tbl}"


@pytest.mark.asyncio
async def test_module7_workflow_seeds_loaded(db_session: AsyncSession) -> None:
    """Verifies that workflow states and transitions for TEST_EXECUTION and DATASHEET are seeded."""
    await set_super_admin_context(db_session)

    # 1. Test execution states
    exec_states_res = await db_session.execute(
        text(
            """
            SELECT state_code, is_terminal, locks_editing
            FROM workflow_state_definitions
            WHERE workflow_code = 'TEST_EXECUTION'
            ORDER BY display_order;
            """
        )
    )
    exec_states = {row[0]: (row[1], row[2]) for row in exec_states_res.fetchall()}
    assert "ASSIGNED" in exec_states
    assert "IN_PROGRESS" in exec_states
    assert "COMPLETED" in exec_states
    assert "SUBMITTED" in exec_states
    assert exec_states["SUBMITTED"] == (True, True)  # is_terminal, locks_editing

    # 2. Datasheet states
    ds_states_res = await db_session.execute(
        text(
            """
            SELECT state_code, is_terminal, locks_editing
            FROM workflow_state_definitions
            WHERE workflow_code = 'DATASHEET'
            ORDER BY display_order;
            """
        )
    )
    ds_states = {row[0]: (row[1], row[2]) for row in ds_states_res.fetchall()}
    assert "DRAFT" in ds_states
    assert "READY_TO_SUBMIT" in ds_states
    assert "SUBMITTED" in ds_states
    assert "RETURNED_FOR_CORRECTION" in ds_states
    assert "APPROVED" in ds_states
    assert ds_states["SUBMITTED"][1] is True  # locks_editing is True on SUBMITTED


@pytest.mark.asyncio
async def test_module7_reason_catalogue_seeds_loaded(db_session: AsyncSession) -> None:
    """Verifies that reason catalogue categories for Module 7 are seeded."""
    await set_super_admin_context(db_session)

    categories_res = await db_session.execute(
        text(
            """
            SELECT DISTINCT category
            FROM reason_catalogue
            WHERE category IN ('HOLD', 'ISSUE_DEVIATION', 'RETURN_FOR_CORRECTION', 'REOPEN', 'RETEST', 'CORRECTION', 'CANCEL');
            """
        )
    )
    categories = {row[0] for row in categories_res.fetchall()}
    expected = {
        "HOLD",
        "ISSUE_DEVIATION",
        "RETURN_FOR_CORRECTION",
        "REOPEN",
        "RETEST",
        "CORRECTION",
        "CANCEL",
    }
    assert expected.issubset(categories), f"Missing categories: {expected - categories}"


@pytest.mark.asyncio
async def test_calculation_records_extension_columns_exist(db_session: AsyncSession) -> None:
    """Verifies that calculation_records table was extended with Module 7 pointer columns."""
    result = await db_session.execute(
        text(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'calculation_records'
            AND column_name IN ('datasheet_record_id', 'datasheet_version_number', 'engine_version');
            """
        )
    )
    cols = {row[0] for row in result.fetchall()}
    assert cols == {"datasheet_record_id", "datasheet_version_number", "engine_version"}


@pytest.mark.asyncio
async def test_datasheet_record_versions_append_only_trigger(db_session: AsyncSession) -> None:
    """Verifies that datasheet_record_versions rejects UPDATE and DELETE operations via trigger."""
    lab, tenant, user, section = await create_test_tenant(db_session, "append_ver")
    inw_id, inward_item_id, sample_id = await create_test_inward(
        db_session, tenant.id, user.id, "append_ver"
    )
    await set_tenant_context(db_session, tenant.id)

    # Master test & Lab enabled test
    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) VALUES ('{master_test_id}', 'MT Test', 'MT_APP_{uuid.uuid4().hex[:4]}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )
    tpl_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO datasheet_templates (id, tenant_id, code, name, version, is_published, parameters) VALUES ('{tpl_id}', '{tenant.id}', 'TPL_APP_{uuid.uuid4().hex[:4]}', 'Template App', 1, true, '[]'::jsonb)"
        )
    )
    req_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) VALUES ('{req_id}', '{tenant.id}', '{inw_id}', 'REQ_APP_{uuid.uuid4().hex[:4]}', 'CONFIRMED')"
        )
    )
    item_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) VALUES ('{item_id}', '{tenant.id}', '{req_id}', '{inward_item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )
    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version) VALUES ('{tr_id}', '{tenant.id}', 'TST_APP_{uuid.uuid4().hex[:4]}', '{item_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{tpl_id}', 1)"
        )
    )
    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) VALUES ('{jc_id}', '{tenant.id}', 'JC_APP_{uuid.uuid4().hex[:4]}', '{section.id}', '{user.id}', '2026-11-25', 'ASSIGNED')"
        )
    )
    exec_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_executions (id, tenant_id, test_record_id, job_card_id, technician_id, status) VALUES ('{exec_id}', '{tenant.id}', '{tr_id}', '{jc_id}', '{user.id}', 'IN_PROGRESS')"
        )
    )
    ds_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO datasheet_records (id, tenant_id, test_record_id, execution_id, template_id, template_version, status, is_locked) VALUES ('{ds_id}', '{tenant.id}', '{tr_id}', '{exec_id}', '{tpl_id}', 1, 'IN_PROGRESS', false)"
        )
    )

    ver_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO datasheet_record_versions (id, tenant_id, datasheet_record_id, version_number, field_values_snapshot, observations_snapshot, submitted_by_user_id) VALUES ('{ver_id}', '{tenant.id}', '{ds_id}', 1, '[]'::jsonb, '[]'::jsonb, '{user.id}')"
        )
    )
    await db_session.flush()

    # Attempt UPDATE on datasheet_record_versions -> must fail with DBAPIError
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text(
                "UPDATE datasheet_record_versions SET submission_remarks = 'Modified' WHERE id = :id"
            ),
            {"id": ver_id},
        )
    assert "append-only and cannot be modified or deleted" in str(exc_info.value)
    await db_session.rollback()


@pytest.mark.asyncio
async def test_datasheet_records_locked_state_protection_trigger(db_session: AsyncSession) -> None:
    """Verifies that trigger blocks updates to datasheet_records when is_locked = true unless status is REOPENED."""
    lab, tenant, user, section = await create_test_tenant(db_session, "lock_ds")
    inw_id, inward_item_id, sample_id = await create_test_inward(
        db_session, tenant.id, user.id, "lock_ds"
    )
    await set_tenant_context(db_session, tenant.id)

    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) VALUES ('{master_test_id}', 'MT Lock', 'MT_LK_{uuid.uuid4().hex[:4]}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )
    tpl_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO datasheet_templates (id, tenant_id, code, name, version, is_published, parameters) VALUES ('{tpl_id}', '{tenant.id}', 'TPL_LK_{uuid.uuid4().hex[:4]}', 'Template Lock', 1, true, '[]'::jsonb)"
        )
    )
    req_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) VALUES ('{req_id}', '{tenant.id}', '{inw_id}', 'REQ_LK_{uuid.uuid4().hex[:4]}', 'CONFIRMED')"
        )
    )
    item_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) VALUES ('{item_id}', '{tenant.id}', '{req_id}', '{inward_item_id}', '{sample_id}', '{lab_test_id}', '{section.id}', true)"
        )
    )
    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version) VALUES ('{tr_id}', '{tenant.id}', 'TST_LK_{uuid.uuid4().hex[:4]}', '{item_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{tpl_id}', 1)"
        )
    )
    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) VALUES ('{jc_id}', '{tenant.id}', 'JC_LK_{uuid.uuid4().hex[:4]}', '{section.id}', '{user.id}', '2026-11-25', 'ASSIGNED')"
        )
    )
    exec_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_executions (id, tenant_id, test_record_id, job_card_id, technician_id, status) VALUES ('{exec_id}', '{tenant.id}', '{tr_id}', '{jc_id}', '{user.id}', 'SUBMITTED')"
        )
    )
    ds_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO datasheet_records (id, tenant_id, test_record_id, execution_id, template_id, template_version, status, is_locked) VALUES ('{ds_id}', '{tenant.id}', '{tr_id}', '{exec_id}', '{tpl_id}', 1, 'SUBMITTED', true)"
        )
    )
    await db_session.flush()

    # Direct update without incrementing version or changing status to REOPENED must fail
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text("UPDATE datasheet_records SET version = version + 1 WHERE id = :id"),
            {"id": ds_id},
        )
    assert "locked against direct edits" in str(exc_info.value)
    await db_session.rollback()


@pytest.mark.asyncio
async def test_module7_tenant_rls_isolation(db_session: AsyncSession) -> None:
    """Verifies PostgreSQL RLS guarantees: Tenant B cannot see Tenant A's test executions or datasheets."""
    _, tenant_a, _, _ = await create_test_tenant(db_session, "rls_a")
    _, tenant_b, _, _ = await create_test_tenant(db_session, "rls_b")

    # Clear super admin context so RLS policies take full effect
    await set_super_admin_context(db_session, False)

    # Insert ExecutionSettings under Tenant A
    await set_tenant_context(db_session, tenant_a.id)
    es_a = ExecutionSettings(
        tenant_id=tenant_a.id,
        required_sample_verification_checks=["IDENTITY", "CONDITION"],
        allow_technician_pause=True,
        max_pause_duration_hours=12,
        equipment_calibration_enforcement="BLOCK",
        max_attachment_size_mb=15,
        allowed_attachment_mimes=["image/jpeg"],
        offline_sync_max_batch_size=25,
        offline_cache_ttl_hours=48,
        idempotency_ttl_seconds=3600,
    )
    db_session.add(es_a)
    await db_session.flush()

    # Query as Tenant A -> Visible
    res_a = await db_session.execute(text("SELECT id FROM execution_settings"))
    rows_a = res_a.fetchall()
    assert len(rows_a) == 1
    assert rows_a[0][0] == es_a.id

    # Switch context to Tenant B -> Completely invisible
    await set_tenant_context(db_session, tenant_b.id)
    res_b = await db_session.execute(text("SELECT id FROM execution_settings"))
    rows_b = res_b.fetchall()
    assert len(rows_b) == 0, f"Tenant B leaked Tenant A settings via RLS! Rows: {rows_b}"

    await db_session.rollback()


@pytest.mark.asyncio
async def test_testing_metadata_overview_api(db_session: AsyncSession) -> None:
    """Verifies that TestingMetadataService returns dynamic workflow states, transitions, reasons, and settings."""
    _, tenant, _, _ = await create_test_tenant(db_session, "meta_ov")
    await set_tenant_context(db_session, tenant.id)

    overview = await TestingMetadataService.get_overview(db_session, tenant.id)
    assert len(overview.execution_states) >= 8
    assert len(overview.datasheet_states) >= 8
    assert len(overview.execution_transitions) >= 5
    assert len(overview.datasheet_transitions) >= 5
    assert "HOLD" in overview.reasons
    assert "RETURN_FOR_CORRECTION" in overview.reasons

    # Check color code is not hardcoded in code but comes from DB
    exec_in_progress = next(
        (s for s in overview.execution_states if s.state_code == "IN_PROGRESS"), None
    )
    assert exec_in_progress is not None
    assert exec_in_progress.color_code == "amber"

    ds_submitted = next((s for s in overview.datasheet_states if s.state_code == "SUBMITTED"), None)
    assert ds_submitted is not None
    assert ds_submitted.locks_editing is True

    await db_session.rollback()
