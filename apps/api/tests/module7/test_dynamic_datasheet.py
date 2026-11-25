"""Part L7.3 Dynamic Datasheet Engine, Observation Entry & Optimistic Draft Locking Tests.

Test Matrix:
1. Dynamic template schema rendering with all supported field types.
2. Draft autosave creates new field values and increments version counter.
3. Optimistic locking: concurrent edit conflict raises 409 Conflict.
4. Locked datasheet: editing locked datasheet raises 409 Conflict.
5. Field-level audit trail: alterations logged in DatasheetFieldValueHistory.
6. Multi-specimen tabular observation entries across specimen indices.
7. Type normalization and validation: numeric fields validated as exact Decimals.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    FieldValueInput,
    ObservationInput,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    TestExecution,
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
async def test_env(db_session: AsyncSession) -> dict[str, Any]:
    """Sets up a complete test environment with tenant, user, template, execution and datasheet."""
    await set_super_admin_context(db_session, True)

    suffix = uuid.uuid4().hex[:8]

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
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant_{s.replace('-', '_')}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()
    tenant_id = tenant.id

    user = User(
        email=f"technician_{suffix}@laboratory.test",
        normalized_email=f"technician_{suffix}@laboratory.test".lower(),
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

    # Customer and Inward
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

    # Master Test and Enabled Test
    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Physical Test', 'MT_{s[:6]}', 'MECHANICAL', true)"
        )
    )
    lab_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO laboratory_enabled_tests (id, tenant_id, laboratory_id, master_test_id, section_id, is_enabled) "
            f"VALUES ('{lab_test_id}', '{tenant.id}', '{lab.id}', '{master_test_id}', '{section.id}', true)"
        )
    )

    # Test Request and Item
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

    # Pinned DatasheetTemplate with various field types
    template_parameters = [
        {
            "id": "mass_reading",
            "label": "Mass Reading",
            "field_type": "DECIMAL",
            "required": True,
            "unit": "g",
        },
        {"id": "cycle_count", "label": "Cycle Count", "field_type": "INTEGER", "required": False},
        {"id": "remarks", "label": "Visual Remarks", "field_type": "TEXT", "required": False},
        {"id": "passed_check", "label": "Visual Passed", "field_type": "BOOLEAN", "required": True},
        {
            "id": "sample_table",
            "label": "Tabular Dimension",
            "field_type": "TABLE",
            "required": False,
        },
    ]

    template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        code=f"DT_{suffix.upper()}",
        name=f"Template {suffix}",
        version=1,
        is_active=True,
        parameters=template_parameters,
    )
    db_session.add(template)
    await db_session.flush()

    # Test Record
    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, 'ASSIGNED')"
        )
    )

    # Job Card
    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{user.id}', '{date.today()}', 'ASSIGNED')"
        )
    )

    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=user.id,
        status="IN_PROGRESS",
        started_at=datetime.now(UTC),
    )
    db_session.add(execution)
    await db_session.flush()

    datasheet = DatasheetRecord(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        test_record_id=tr_id,
        execution_id=execution.id,
        template_id=template.id,
        template_version=1,
        status="DRAFT",
        version=1,
        is_locked=False,
    )
    db_session.add(datasheet)
    await db_session.commit()

    return {
        "tenant_id": tenant_id,
        "user_id": user.id,
        "template_id": template.id,
        "execution_id": execution.id,
        "datasheet_id": datasheet.id,
        "test_record_id": tr_id,
    }


@pytest.mark.asyncio
async def test_get_datasheet_render_schema(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 1: Verify dynamic layout rendering with pinned parameters and initial draft state."""
    render_schema = await DatasheetService.get_datasheet_render_schema(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
    )

    assert render_schema.datasheet_id == test_env["datasheet_id"]
    assert render_schema.version == 1
    assert render_schema.is_locked is False
    assert len(render_schema.parameters) == 5
    assert len(render_schema.field_values) == 0


@pytest.mark.asyncio
async def test_autosave_draft_updates_values_and_version(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 2: Autosaving draft stores field values and increments optimistic locking version counter."""
    payload = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(
                parameter_id="mass_reading",
                text_value="145.82",
                numeric_value=Decimal("145.82"),
                unit_symbol="g",
            ),
            FieldValueInput(
                parameter_id="remarks",
                text_value="Homogeneous test specimen",
            ),
            FieldValueInput(
                parameter_id="passed_check",
                text_value="true",
                boolean_value=True,
            ),
        ],
        change_reason="Initial reading recorded",
    )

    updated_schema = await DatasheetService.save_draft(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
        user_id=test_env["user_id"],
        payload=payload,
    )

    assert updated_schema.version == 2
    assert len(updated_schema.field_values) == 3

    # Verify decimal parsing
    mass_fv = next(fv for fv in updated_schema.field_values if fv.parameter_id == "mass_reading")
    assert mass_fv.numeric_value == Decimal("145.82")
    assert mass_fv.unit_symbol == "g"

    # Verify boolean parsing
    bool_fv = next(fv for fv in updated_schema.field_values if fv.parameter_id == "passed_check")
    assert bool_fv.boolean_value is True


@pytest.mark.asyncio
async def test_optimistic_locking_concurrency_conflict(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 3: Concurrency conflict triggers 409 ConflictError when version doesn't match server state."""
    # First save increments version from 1 to 2
    payload1 = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="remarks", text_value="First technician update"),
        ],
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
        user_id=test_env["user_id"],
        payload=payload1,
    )

    # Second concurrent client attempts to save with stale version 1
    stale_payload = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="remarks", text_value="Stale concurrent save"),
        ],
    )

    with pytest.raises(ConflictError) as exc_info:
        await DatasheetService.save_draft(
            db=db_session,
            tenant_id=test_env["tenant_id"],
            datasheet_id=test_env["datasheet_id"],
            user_id=test_env["user_id"],
            payload=stale_payload,
        )

    assert "Concurrent edit conflict" in str(exc_info.value)


@pytest.mark.asyncio
async def test_locked_datasheet_blocks_draft_save(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 4: Attempting to save draft on a locked datasheet raises 409 Conflict."""
    # Lock datasheet in database
    await set_tenant_context(db_session, test_env["tenant_id"])
    ds = await db_session.get(DatasheetRecord, test_env["datasheet_id"])
    assert ds is not None
    ds.is_locked = True
    await db_session.commit()

    payload = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="remarks", text_value="Should not save"),
        ],
    )

    with pytest.raises(ConflictError) as exc_info:
        await DatasheetService.save_draft(
            db=db_session,
            tenant_id=test_env["tenant_id"],
            datasheet_id=test_env["datasheet_id"],
            user_id=test_env["user_id"],
            payload=payload,
        )

    assert "locked" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_field_history_audit_trail(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 5: Modifying an observation logs field history with old/new values and justification."""
    # 1. Initial save
    p1 = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="remarks", text_value="Observation A"),
        ],
        change_reason="Initial reading",
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
        user_id=test_env["user_id"],
        payload=p1,
    )

    # 2. Update value
    p2 = DatasheetDraftSaveRequest(
        version=2,
        field_values=[
            FieldValueInput(parameter_id="remarks", text_value="Observation B (corrected)"),
        ],
        change_reason="Corrected typo in sample description",
    )
    await DatasheetService.save_draft(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
        user_id=test_env["user_id"],
        payload=p2,
    )

    history = await DatasheetService.get_field_history(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
    )

    assert len(history) == 2
    # Most recent first
    latest = history[0]
    assert latest.old_value is not None
    assert latest.old_value["text_value"] == "Observation A"
    assert latest.new_value["text_value"] == "Observation B (corrected)"
    assert latest.reason_text == "Corrected typo in sample description"


@pytest.mark.asyncio
async def test_multi_specimen_tabular_observations(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 6: Multi-specimen repeat observations are recorded across specimen indices."""
    payload = DatasheetDraftSaveRequest(
        version=1,
        observations=[
            ObservationInput(
                row_index=1, specimen_identifier="SPEC-01", observation_data={"load_kn": 450.2}
            ),
            ObservationInput(
                row_index=2, specimen_identifier="SPEC-02", observation_data={"load_kn": 455.0}
            ),
            ObservationInput(
                row_index=3, specimen_identifier="SPEC-03", observation_data={"load_kn": 448.7}
            ),
        ],
    )

    updated = await DatasheetService.save_draft(
        db=db_session,
        tenant_id=test_env["tenant_id"],
        datasheet_id=test_env["datasheet_id"],
        user_id=test_env["user_id"],
        payload=payload,
    )

    assert len(updated.observations) == 3
    indices = {obs.row_index for obs in updated.observations}
    assert indices == {1, 2, 3}


@pytest.mark.asyncio
async def test_numeric_validation_rejects_invalid_decimal(
    db_session: AsyncSession,
    test_env: dict[str, Any],
) -> None:
    """Test 7: Type normalization raises ValidationError on non-numeric input for DECIMAL parameter."""
    payload = DatasheetDraftSaveRequest(
        version=1,
        field_values=[
            FieldValueInput(parameter_id="mass_reading", text_value="NOT_A_NUMBER"),
        ],
    )

    with pytest.raises(ValidationError) as exc_info:
        await DatasheetService.save_draft(
            db=db_session,
            tenant_id=test_env["tenant_id"],
            datasheet_id=test_env["datasheet_id"],
            user_id=test_env["user_id"],
            payload=payload,
        )

    assert "valid numeric value" in str(exc_info.value)
