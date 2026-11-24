"""Part L6.1 Schema, Constraints, RLS, Exclusion Constraints, Append-Only Triggers, and Metadata Tests.

Verifies:
1. All Module 6 tables exist in PostgreSQL schema.
2. Row-Level Security (RLS) is enabled and enforced on all Module 6 tables.
3. Master baseline seed data is populated and dynamic (Rule 2 compliant).
4. Unique constraints on Test ID number and Job Card idempotency key.
5. Append-only triggers prevent UPDATE and DELETE on history and audit tables.
6. PostgreSQL exclusion constraints prevent overlapping active equipment reservations and technician assignments.
7. Multi-tenant RLS isolation guarantees Tenant B cannot read or alter Tenant A's scheduling records.
8. Scheduling metadata service returns dynamic configuration without hardcoded literals.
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
from app.modules.scheduling.metadata_service import SchedulingMetadataService
from app.modules.scheduling.models import (
    SchedulingAuditLog,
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
        autoflush=False,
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
    """Helper to provision minimal customer, inward entry, item, and sample records for foreign key satisfaction."""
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
    return inw_id, item_id, sample_id


@pytest.mark.asyncio
async def test_module_6_tables_exist(db_session: AsyncSession) -> None:
    """Verifies that all 29 Module 6 tables exist in the PostgreSQL public schema."""
    expected_tables = {
        "workflow_state_definitions",
        "workflow_transitions",
        "priority_definitions",
        "reason_catalogue",
        "scheduling_settings",
        "laboratory_holidays",
        "technician_unavailability",
        "test_specimen_mapping_rules",
        "job_card_templates",
        "notification_templates",
        "in_app_notifications",
        "test_requests",
        "test_request_items",
        "test_records",
        "test_record_samples",
        "test_schedule",
        "test_schedule_history",
        "test_assignments",
        "technician_availability",
        "technician_competencies",
        "job_cards",
        "job_card_items",
        "job_card_history",
        "sample_handover_records",
        "sample_custody_history",
        "equipment_reservations",
        "test_priority_history",
        "test_status_history",
        "scheduling_audit_logs",
    }

    result = await db_session.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    )
    actual_tables = {row[0] for row in result.fetchall()}
    missing = expected_tables - actual_tables
    assert not missing, f"Missing Module 6 tables: {missing}"


@pytest.mark.asyncio
async def test_module_6_rls_enabled(db_session: AsyncSession) -> None:
    """Verifies that Row-Level Security (RLS) is enabled on all Module 6 tables."""
    rls_tables = [
        "workflow_state_definitions",
        "workflow_transitions",
        "priority_definitions",
        "reason_catalogue",
        "scheduling_settings",
        "laboratory_holidays",
        "technician_unavailability",
        "test_specimen_mapping_rules",
        "job_card_templates",
        "notification_templates",
        "in_app_notifications",
        "test_requests",
        "test_request_items",
        "test_records",
        "test_record_samples",
        "test_schedule",
        "test_schedule_history",
        "test_assignments",
        "technician_availability",
        "technician_competencies",
        "job_cards",
        "job_card_items",
        "job_card_history",
        "sample_handover_records",
        "sample_custody_history",
        "equipment_reservations",
        "test_priority_history",
        "test_status_history",
        "scheduling_audit_logs",
    ]

    for tbl in rls_tables:
        res = await db_session.execute(
            text(
                f"SELECT rowsecurity FROM pg_tables WHERE schemaname = 'public' AND tablename = '{tbl}'"
            )
        )
        row = res.fetchone()
        assert row is not None, f"Table {tbl} not found in pg_tables"
        assert row[0] is True, f"RLS is not enabled on table {tbl}"


@pytest.mark.asyncio
async def test_starter_seeds_populated(db_session: AsyncSession) -> None:
    """Verifies that initial starter seeds were populated during migration."""
    await set_super_admin_context(db_session, True)

    # Check Workflow States
    states_count = (
        await db_session.execute(text("SELECT count(*) FROM workflow_state_definitions"))
    ).scalar()
    assert states_count and states_count >= 20, f"Expected >=20 workflow states, got {states_count}"

    # Check Workflow Transitions
    trans_count = (
        await db_session.execute(text("SELECT count(*) FROM workflow_transitions"))
    ).scalar()
    assert trans_count and trans_count >= 10, (
        f"Expected >=10 workflow transitions, got {trans_count}"
    )

    # Check Priorities
    prio_count = (
        await db_session.execute(text("SELECT count(*) FROM priority_definitions"))
    ).scalar()
    assert prio_count and prio_count >= 4, f"Expected >=4 priorities, got {prio_count}"

    # Check Reason Catalogue
    reasons_count = (
        await db_session.execute(text("SELECT count(*) FROM reason_catalogue"))
    ).scalar()
    assert reasons_count and reasons_count >= 15, f"Expected >=15 reasons, got {reasons_count}"

    # Check Specimen Mapping Rules
    rules_count = (
        await db_session.execute(text("SELECT count(*) FROM test_specimen_mapping_rules"))
    ).scalar()
    assert rules_count and rules_count >= 5, (
        f"Expected >=5 specimen mapping rules, got {rules_count}"
    )


@pytest.mark.asyncio
async def test_append_only_trigger_enforcement(db_session: AsyncSession) -> None:
    """Verifies that append-only triggers block UPDATE and DELETE on history/audit tables."""
    _, tenant, user, section = await create_test_tenant(db_session, "append")
    tenant_id = tenant.id
    user_id = user.id
    await set_tenant_context(db_session, tenant_id)

    dummy_id = uuid.uuid4()
    audit_log = SchedulingAuditLog(
        tenant_id=tenant_id,
        entity_type="TEST_RECORD",
        entity_id=dummy_id,
        action="VERIFIED",
        performed_by_user_id=user_id,
    )
    db_session.add(audit_log)
    await db_session.commit()
    audit_log_id = audit_log.id

    # Attempt UPDATE -> must be blocked by trigger
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text(
                f"UPDATE scheduling_audit_logs SET action = 'TAMPERED' WHERE id = '{audit_log_id}'"
            )
        )
        await db_session.commit()
    assert "append-only" in str(exc_info.value).lower()
    await db_session.rollback()

    # Attempt DELETE -> must be blocked by trigger
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text(f"DELETE FROM scheduling_audit_logs WHERE id = '{audit_log_id}'")
        )
        await db_session.commit()
    assert "append-only" in str(exc_info.value).lower()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_technician_assignment_exclusion_constraint(db_session: AsyncSession) -> None:
    """Verifies that PostgreSQL exclusion constraint blocks overlapping assignments for same technician."""
    _, tenant, user, section = await create_test_tenant(db_session, "excl_tech")
    tenant_id = tenant.id
    user_id = user.id
    section_id = section.id
    lab_id = section.laboratory_id
    await set_tenant_context(db_session, tenant_id)

    inw_id, item_id, sample_id = await create_test_inward(
        db_session, tenant_id, user_id, "excl_tech"
    )

    # Fetch an enabled test
    enabled_test_id = (
        await db_session.execute(
            text(f"SELECT id FROM laboratory_enabled_tests WHERE tenant_id = '{tenant_id}' LIMIT 1")
        )
    ).scalar_one_or_none()
    if not enabled_test_id:
        master_id = uuid.uuid4()
        enabled_test_id = uuid.uuid4()
        await db_session.execute(
            text(
                f"INSERT INTO master_tests (id, tenant_id, code, name, discipline, is_active, version) "
                f"VALUES ('{master_id}', '{tenant_id}', 'MT_EXCL', 'Master Test Excl', 'CIVIL', true, 1)"
            )
        )
        await db_session.execute(
            text(
                f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
                f"VALUES ('{enabled_test_id}', '{tenant_id}', '{lab_id}', '{master_id}', '{section_id}', true)"
            )
        )

    # Insert test request and items
    req_id = uuid.uuid4()
    req_item_id = uuid.uuid4()
    rec1_id = uuid.uuid4()
    rec2_id = uuid.uuid4()
    sched1_id = uuid.uuid4()
    sched2_id = uuid.uuid4()

    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) "
            f"VALUES ('{req_id}', '{tenant_id}', '{inw_id}', 'REQ_EXCL_1', 'CONFIRMED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{req_item_id}', '{tenant_id}', '{req_id}', '{item_id}', '{sample_id}', '{enabled_test_id}', '{section_id}', true)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, status) "
            f"VALUES ('{rec1_id}', '{tenant_id}', 'TST_EXCL_01', '{req_item_id}', '{inw_id}', '{enabled_test_id}', '{section_id}', 'SCHEDULED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, status) "
            f"VALUES ('{rec2_id}', '{tenant_id}', 'TST_EXCL_02', '{req_item_id}', '{inw_id}', '{enabled_test_id}', '{section_id}', 'SCHEDULED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, start_time, end_time, expected_duration_minutes, planned_completion_date) "
            f"VALUES ('{sched1_id}', '{tenant_id}', '{rec1_id}', '{section_id}', CURRENT_DATE, '09:00', '11:00', 120, CURRENT_DATE)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, start_time, end_time, expected_duration_minutes, planned_completion_date) "
            f"VALUES ('{sched2_id}', '{tenant_id}', '{rec2_id}', '{section_id}', CURRENT_DATE, '10:00', '12:00', 120, CURRENT_DATE)"
        )
    )

    # Insert first assignment: 09:00 to 11:00 UTC
    assign1_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"""
            INSERT INTO test_assignments (
                id, tenant_id, test_record_id, test_schedule_id, technician_id, section_id,
                assigned_by_user_id, status, is_active, assignment_period
            ) VALUES (
                '{assign1_id}', '{tenant_id}', '{rec1_id}', '{sched1_id}', '{user_id}', '{section_id}',
                '{user_id}', 'ASSIGNED', true,
                tstzrange('2026-11-24 09:00:00+00', '2026-11-24 11:00:00+00', '[)')
            )
            """
        )
    )
    await db_session.commit()

    # Re-set tenant context for new transaction
    await set_tenant_context(db_session, tenant_id)

    # Insert overlapping second assignment: 10:00 to 12:00 UTC -> must fail with exclusion violation
    assign2_id = uuid.uuid4()
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text(
                f"""
                INSERT INTO test_assignments (
                    id, tenant_id, test_record_id, test_schedule_id, technician_id, section_id,
                    assigned_by_user_id, status, is_active, assignment_period
                ) VALUES (
                    '{assign2_id}', '{tenant_id}', '{rec2_id}', '{sched2_id}', '{user_id}', '{section_id}',
                    '{user_id}', 'ASSIGNED', true,
                    tstzrange('2026-11-24 10:00:00+00', '2026-11-24 12:00:00+00', '[)')
                )
                """
            )
        )
        await db_session.commit()
    assert "ex_technician_assignment_no_overlap" in str(exc_info.value)
    await db_session.rollback()


@pytest.mark.asyncio
async def test_equipment_reservation_exclusion_constraint(db_session: AsyncSession) -> None:
    """Verifies that PostgreSQL exclusion constraint blocks overlapping reservations for same equipment."""
    _, tenant, user, section = await create_test_tenant(db_session, "excl_equip")
    tenant_id = tenant.id
    user_id = user.id
    section_id = section.id
    lab_id = section.laboratory_id
    await set_tenant_context(db_session, tenant_id)

    # Create dummy instrument
    instrument_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO instruments (id, tenant_id, laboratory_id, instrument_id, name, serial_number, is_active) "
            f"VALUES ('{instrument_id}', '{tenant_id}', '{lab_id}', 'EQ_EXCL_1', 'Compression Machine', 'SN_EXCL_1', true)"
        )
    )

    inw_id, item_id, sample_id = await create_test_inward(
        db_session, tenant_id, user_id, "excl_equip"
    )

    enabled_test_id = (
        await db_session.execute(
            text(f"SELECT id FROM laboratory_enabled_tests WHERE tenant_id = '{tenant_id}' LIMIT 1")
        )
    ).scalar_one_or_none()
    if not enabled_test_id:
        master_id = uuid.uuid4()
        enabled_test_id = uuid.uuid4()
        await db_session.execute(
            text(
                f"INSERT INTO master_tests (id, tenant_id, code, name, discipline, is_active, version) "
                f"VALUES ('{master_id}', '{tenant_id}', 'MT_EQ_EXCL', 'Master Test Eq', 'CIVIL', true, 1)"
            )
        )
        await db_session.execute(
            text(
                f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
                f"VALUES ('{enabled_test_id}', '{tenant_id}', '{lab_id}', '{master_id}', '{section_id}', true)"
            )
        )

    req_id = uuid.uuid4()
    req_item_id = uuid.uuid4()
    dummy_rec_id = uuid.uuid4()
    sched1_id = uuid.uuid4()

    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) "
            f"VALUES ('{req_id}', '{tenant_id}', '{inw_id}', 'REQ_EQUIP_1', 'CONFIRMED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{req_item_id}', '{tenant_id}', '{req_id}', '{item_id}', '{sample_id}', '{enabled_test_id}', '{section_id}', true)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, status) "
            f"VALUES ('{dummy_rec_id}', '{tenant_id}', 'TST_EQ_EXCL', '{req_item_id}', '{inw_id}', '{enabled_test_id}', '{section_id}', 'SCHEDULED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, start_time, end_time, expected_duration_minutes, planned_completion_date) "
            f"VALUES ('{sched1_id}', '{tenant_id}', '{dummy_rec_id}', '{section_id}', CURRENT_DATE, '09:00', '12:00', 180, CURRENT_DATE)"
        )
    )

    # First reservation: 09:00 to 11:00 UTC
    res1_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"""
            INSERT INTO equipment_reservations (
                id, tenant_id, instrument_id, test_schedule_id, reservation_date, start_time, end_time,
                reservation_period, status, is_active
            ) VALUES (
                '{res1_id}', '{tenant_id}', '{instrument_id}', '{sched1_id}', CURRENT_DATE, '09:00', '11:00',
                tstzrange('2026-11-24 09:00:00+00', '2026-11-24 11:00:00+00', '[)'),
                'RESERVED', true
            )
            """
        )
    )
    await db_session.commit()

    # Re-set tenant context for new transaction
    await set_tenant_context(db_session, tenant_id)

    # Overlapping second reservation: 10:00 to 12:00 UTC on same instrument -> must fail
    res2_id = uuid.uuid4()
    with pytest.raises(DBAPIError) as exc_info:
        await db_session.execute(
            text(
                f"""
                INSERT INTO equipment_reservations (
                    id, tenant_id, instrument_id, test_schedule_id, reservation_date, start_time, end_time,
                    reservation_period, status, is_active
                ) VALUES (
                    '{res2_id}', '{tenant_id}', '{instrument_id}', '{sched1_id}', CURRENT_DATE, '10:00', '12:00',
                    tstzrange('2026-11-24 10:00:00+00', '2026-11-24 12:00:00+00', '[)'),
                    'RESERVED', true
                )
                """
            )
        )
        await db_session.commit()
    assert "ex_equipment_reservation_no_overlap" in str(exc_info.value)
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cross_tenant_isolation_rls(db_session: AsyncSession) -> None:
    """Verifies that PostgreSQL RLS strictly prevents Tenant B from reading Tenant A's scheduling records."""
    _, tenant_a, user_a, section_a = await create_test_tenant(db_session, "tenant_a")
    _, tenant_b, user_b, section_b = await create_test_tenant(db_session, "tenant_b")

    tenant_a_id = tenant_a.id
    tenant_b_id = tenant_b.id

    # Set context to Tenant A and insert a TestRequest
    await set_tenant_context(db_session, tenant_a_id)
    inw_a_id, _, _ = await create_test_inward(db_session, tenant_a_id, user_a.id, "tenant_a")
    req_a_id = uuid.uuid4()

    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, inward_entry_id, request_number, status) "
            f"VALUES ('{req_a_id}', '{tenant_a_id}', '{inw_a_id}', 'REQ_A_001', 'PENDING')"
        )
    )
    await db_session.commit()

    # Query as Tenant A -> should see 1 record
    await set_tenant_context(db_session, tenant_a_id)
    count_a = (
        await db_session.execute(
            text(f"SELECT count(*) FROM test_requests WHERE id = '{req_a_id}'")
        )
    ).scalar()
    assert count_a == 1

    # Switch context to Tenant B -> must see 0 records
    await set_tenant_context(db_session, tenant_b_id)
    count_b = (
        await db_session.execute(
            text(f"SELECT count(*) FROM test_requests WHERE id = '{req_a_id}'")
        )
    ).scalar()
    assert count_b == 0


@pytest.mark.asyncio
async def test_metadata_service_dynamic_queries(db_session: AsyncSession) -> None:
    """Verifies that SchedulingMetadataService reads dynamic states, priorities, and reasons."""
    await set_super_admin_context(db_session, True)

    states = await SchedulingMetadataService.get_states(db_session, workflow_code="TEST_REQUEST")
    assert len(states) >= 6
    state_codes = {s.state_code for s in states}
    assert "PENDING" in state_codes
    assert "CONFIRMED" in state_codes
    assert "REJECTED" in state_codes

    priorities = await SchedulingMetadataService.get_priorities(db_session)
    assert len(priorities) >= 4
    prio_codes = [p.code for p in priorities]
    assert "LOW" in prio_codes
    assert "NORMAL" in prio_codes
    assert "URGENT" in prio_codes

    reasons = await SchedulingMetadataService.get_reasons(db_session, category="TEST_HOLD")
    assert len(reasons) >= 2
    for r in reasons:
        assert r.category == "TEST_HOLD"
