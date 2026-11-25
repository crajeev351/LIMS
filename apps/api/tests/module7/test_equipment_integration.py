"""Part L7.6 Equipment Calibration Snapshot, S3 Isolated Attachments, Deviations & Device-Adapter Tests.

Test Matrix:
1. Equipment usage recording: calibrated instrument captures immutable snapshot in TestEquipmentUsage.
2. Calibration lockout: expired instrument without override rejected with ValidationError.
3. Supervised calibration override: expired instrument with override justification recorded with audit trail.
4. Secure attachment upload: valid PNG with magic byte sniffing persists isolated storage key and SHA-256 hash.
5. Attachment upload: valid PDF format validated via magic bytes.
6. Spoofed MIME rejection: file with invalid magic bytes rejected with ValidationError.
7. Test procedure deviation: formal deviation logged in TestDeviationRecord.
8. Serial scale hardware ingestion: ASCII datastream parsed and applied to datasheet parameter.
9. TCP UTM hardware ingestion: JSON network datastream parsed and applied to datasheet.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ValidationError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.equipment.models import Instrument, InstrumentCalibration
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.testing_execution.equipment_schemas import (
    DeviceReadingIngestRequest,
    EquipmentUsageRecordRequest,
    TestDeviationCreateRequest,
)
from app.modules.testing_execution.equipment_service import EquipmentService
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetRecord,
    ExecutionSettings,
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
async def equip_env(db_session: AsyncSession) -> dict[str, Any]:
    """Sets up an execution environment with Tenant, Laboratory, Instruments, and Test Execution."""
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

    user = User(
        email=f"technician_{suffix}@facility.local",
        normalized_email=f"technician_{suffix}@facility.local".lower(),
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

    # Instruments
    calibrated_inst = Instrument(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        instrument_id=f"EQ-CAL-{s[:6].upper()}",
        name=f"Digital Load Frame {suffix}",
        serial_number=f"SN-{suffix[:6]}",
        status="ACTIVE",
        current_calibration_due=date.today() + timedelta(days=90),
        is_active=True,
    )
    expired_inst = Instrument(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        instrument_id=f"EQ-EXP-{s[:6].upper()}",
        name=f"Vernier Caliper {suffix}",
        serial_number=f"SN-EXP-{suffix[:6]}",
        status="OUT_OF_SERVICE",
        current_calibration_due=date.today() - timedelta(days=10),
        is_active=True,
    )
    db_session.add_all([calibrated_inst, expired_inst])
    await db_session.flush()

    cal = InstrumentCalibration(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        instrument_id=calibrated_inst.id,
        calibration_date=date.today() - timedelta(days=30),
        due_date=date.today() + timedelta(days=90),
        calibrated_by_agency="Accredited Metrology Lab",
        certificate_number=f"CAL-{s[:6].upper()}",
        status="VALID",
    )
    db_session.add(cal)
    await db_session.flush()

    # Reason catalogue
    reason = ReasonCatalogue(
        tenant_id=tenant.id,
        category="DEVIATION",
        code=f"DEV_{s[:6].upper()}",
        title="Unstable Ambient Temperature",
        requires_explanation=True,
        is_active=True,
    )
    db_session.add(reason)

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

    # Enabled test
    master_test_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO master_tests (id, name, code, discipline, is_active) "
            f"VALUES ('{master_test_id}', 'Equipment Test', 'MT_{s[:6]}', 'MECHANICAL', true)"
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
            {"id": "weight_reading", "label": "Specimen Weight", "field_type": "DECIMAL"},
            {"id": "load_kn", "label": "Failure Load", "field_type": "DECIMAL"},
        ],
    )
    db_session.add(template)
    await db_session.flush()

    tr_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{s[:6]}', '{tri_id}', '{inw_id}', '{lab_test_id}', '{section.id}', '{template.id}', 1, 'ASSIGNED')"
        )
    )

    jc_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{s[:6]}', '{section.id}', '{user.id}', '{date.today()}', 'ASSIGNED')"
        )
    )

    execution = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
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
        equipment_calibration_enforcement="BLOCK",
        max_attachment_size_mb=10,
        allowed_attachment_mimes=["image/jpeg", "image/png", "application/pdf"],
    )
    db_session.add(settings)
    await db_session.commit()

    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "execution_id": execution.id,
        "datasheet_id": datasheet.id,
        "calibrated_inst_id": calibrated_inst.id,
        "expired_inst_id": expired_inst.id,
        "reason_id": reason.id,
    }


@pytest.mark.asyncio
async def test_record_equipment_usage_calibrated(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 1: Recording calibrated equipment captures immutable snapshot with valid status."""
    usage_resp = await EquipmentService.record_equipment_usage(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        payload=EquipmentUsageRecordRequest(
            instrument_id=equip_env["calibrated_inst_id"],
            equipment_readings={"tare_weight": 0.0},
        ),
    )

    assert usage_resp.is_calibration_valid is True
    assert usage_resp.calibration_status_at_test == "CALIBRATED"
    assert usage_resp.override_applied is False

    # Verify listing
    records = await EquipmentService.list_equipment_usage(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
    )
    assert len(records) == 1
    assert records[0].id == usage_resp.id


@pytest.mark.asyncio
async def test_record_equipment_usage_expired_blocked(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 2: Expired instrument without override raises ValidationError under BLOCK policy."""
    with pytest.raises(ValidationError) as exc_info:
        await EquipmentService.record_equipment_usage(
            db=db_session,
            tenant_id=equip_env["tenant_id"],
            execution_id=equip_env["execution_id"],
            user_id=equip_env["user_id"],
            payload=EquipmentUsageRecordRequest(
                instrument_id=equip_env["expired_inst_id"],
                override_applied=False,
            ),
        )

    assert "calibration locked" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_record_equipment_usage_expired_with_override(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 3: Expired instrument proceeds when supervised override is applied with reason."""
    usage_resp = await EquipmentService.record_equipment_usage(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        payload=EquipmentUsageRecordRequest(
            instrument_id=equip_env["expired_inst_id"],
            override_applied=True,
            override_reason="Interim secondary verification against master standard gauge",
        ),
    )

    assert usage_resp.override_applied is True
    assert (
        usage_resp.override_reason == "Interim secondary verification against master standard gauge"
    )


@pytest.mark.asyncio
async def test_upload_attachment_valid_png(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 4: Uploading valid PNG file sniffs magic bytes and stores isolated S3 key & SHA-256."""
    png_magic_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    att_resp = await EquipmentService.upload_attachment(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        file_name="specimen_break.png",
        content_bytes=png_magic_bytes,
        caption="Specimen fracture plane photo",
        attachment_type="EVIDENCE_PHOTO",
    )

    assert att_resp.mime_type == "image/png"
    assert att_resp.sha256_hash is not None
    assert f"{equip_env['tenant_id']}/testing/{equip_env['execution_id']}" in att_resp.storage_key

    # Check listing
    attachments = await EquipmentService.list_attachments(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
    )
    assert len(attachments) == 1
    assert attachments[0].id == att_resp.id


@pytest.mark.asyncio
async def test_upload_attachment_valid_pdf(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 5: Uploading valid PDF document passes magic byte validation."""
    pdf_magic_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    att_resp = await EquipmentService.upload_attachment(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        file_name="external_cert.pdf",
        content_bytes=pdf_magic_bytes,
        caption="Third-party calibration certificate",
        attachment_type="CALIBRATION_CERT",
    )

    assert att_resp.mime_type == "application/pdf"


@pytest.mark.asyncio
async def test_upload_attachment_rejects_spoofed_mime(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 6: Plain text file disguised as .png is rejected by magic byte sniffer."""
    fake_png = b"This is plain text pretending to be an image."
    with pytest.raises(ValidationError) as exc_info:
        await EquipmentService.upload_attachment(
            db=db_session,
            tenant_id=equip_env["tenant_id"],
            execution_id=equip_env["execution_id"],
            user_id=equip_env["user_id"],
            file_name="fake_image.png",
            content_bytes=fake_png,
        )

    assert "not permitted" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_record_method_deviation(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 7: Formal method deviation is logged in TestDeviationRecord."""
    dev_resp = await EquipmentService.record_deviation(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        payload=TestDeviationCreateRequest(
            deviation_type="PROCEDURE_DEVIATION",
            severity="MEDIUM",
            description="Specimen kept in curing tank 2 hours past scheduled testing window due to power outage.",
            reason_id=equip_env["reason_id"],
            affected_parameter_id="load_kn",
        ),
    )

    assert dev_resp.deviation_type == "PROCEDURE_DEVIATION"
    assert dev_resp.is_approved is False

    # Check listing
    deviations = await EquipmentService.list_deviations(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
    )
    assert len(deviations) == 1
    assert deviations[0].id == dev_resp.id


@pytest.mark.asyncio
async def test_ingest_device_reading_serial_scale(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 8: Serial scale ASCII datastream is parsed and applied to active datasheet parameter."""
    serial_stream = "ST,GS,+   145.82 g\r\n"
    ingest_resp = await EquipmentService.ingest_device_reading(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        payload=DeviceReadingIngestRequest(
            adapter_type="SERIAL_SCALE",
            raw_payload=serial_stream,
            target_parameter_id="weight_reading",
        ),
    )

    assert ingest_resp.parsed_reading == Decimal("145.82")
    assert ingest_resp.applied_to_datasheet is True

    # Verify value in datasheet
    await set_tenant_context(db_session, equip_env["tenant_id"])
    fv_stmt = select(DatasheetFieldValue).where(
        DatasheetFieldValue.datasheet_record_id == equip_env["datasheet_id"],
        DatasheetFieldValue.parameter_id == "weight_reading",
    )
    fv = (await db_session.execute(fv_stmt)).scalars().first()
    assert fv is not None
    assert Decimal(str(fv.numeric_value)) == Decimal("145.82")


@pytest.mark.asyncio
async def test_ingest_device_reading_tcp_utm(
    db_session: AsyncSession,
    equip_env: dict[str, Any],
) -> None:
    """Test 9: TCP UTM network JSON datastream is parsed and applied to active datasheet."""
    tcp_json = '{"load_kn": 450.25, "displacement_mm": 3.42}'
    ingest_resp = await EquipmentService.ingest_device_reading(
        db=db_session,
        tenant_id=equip_env["tenant_id"],
        execution_id=equip_env["execution_id"],
        user_id=equip_env["user_id"],
        payload=DeviceReadingIngestRequest(
            adapter_type="TCP_UTM",
            raw_payload=tcp_json,
            target_parameter_id="load_kn",
        ),
    )

    assert ingest_resp.parsed_reading == Decimal("450.25")
    assert ingest_resp.applied_to_datasheet is True

    # Verify value in datasheet
    await set_tenant_context(db_session, equip_env["tenant_id"])
    fv_stmt = select(DatasheetFieldValue).where(
        DatasheetFieldValue.datasheet_record_id == equip_env["datasheet_id"],
        DatasheetFieldValue.parameter_id == "load_kn",
    )
    fv = (await db_session.execute(fv_stmt)).scalars().first()
    assert fv is not None
    assert Decimal(str(fv.numeric_value)) == Decimal("450.25")
