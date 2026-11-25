"""EquipmentService: Equipment Calibration Snapshot, S3 Isolated Attachments, Method Deviations & Hardware Device Ingestion.

Compliance:
- Real-time calibration status snapshotting adhering to ISO/IEC 17025
- S3 tenant-isolated file key namespace enforcement
- Magic byte sniffing for secure upload validation (zero blind trust of headers)
- Formal method deviation lifecycle tracking
- Direct hardware instrument datastream ingestion
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.infrastructure.db.rls import set_tenant_context
from app.modules.equipment.calibration_service import CalibrationService
from app.modules.equipment.models import Instrument
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.testing_execution.device_adapter import get_device_adapter
from app.modules.testing_execution.equipment_schemas import (
    AttachmentUploadResponse,
    DeviceReadingIngestRequest,
    DeviceReadingIngestResponse,
    EquipmentUsageRecordRequest,
    EquipmentUsageResponse,
    TestDeviationCreateRequest,
    TestDeviationResponse,
)
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetObservation,
    DatasheetRecord,
    ExecutionSettings,
    TestAttachment,
    TestDeviationRecord,
    TestEquipmentUsage,
    TestExecution,
)

__test__ = False


def _sniff_mime_type(content: bytes) -> str | None:
    """Sniffs file magic bytes to determine actual binary MIME type securely."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    elif content.startswith(b"%PDF"):
        return "application/pdf"
    return None


class EquipmentService:
    """Core domain service for equipment integration, evidence uploads, deviations and device adapters."""

    @classmethod
    async def record_equipment_usage(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: EquipmentUsageRecordRequest,
        is_supervisor: bool = True,
    ) -> EquipmentUsageResponse:
        """Verifies instrument calibration, enforces lockouts, and captures immutable usage snapshot."""
        await set_tenant_context(db, tenant_id)

        if payload.override_applied and not is_supervisor:
            raise ForbiddenError("Only supervisors can authorize a calibration lockout override.")

        # 1. Load Execution
        exec_stmt = select(TestExecution).where(
            TestExecution.id == execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if not execution:
            raise NotFoundError("Test execution record not found.")

        # 2. Load Instrument
        inst_stmt = select(Instrument).where(
            Instrument.id == payload.instrument_id,
            Instrument.tenant_id == tenant_id,
        )
        instrument = (await db.execute(inst_stmt)).scalars().first()
        if not instrument:
            raise NotFoundError("Instrument not found in equipment inventory.")

        # 3. Check Calibration Readiness via Module 4 Calibration Service
        readiness = await CalibrationService.check_instrument_readiness(
            db=db,
            tenant_id=tenant_id,
            instrument_id=instrument.id,
        )

        now = datetime.now(UTC)
        is_usable = readiness.is_usable_for_testing
        blocking_reasons = readiness.blocking_reasons

        # 4. Enforce calibration lockout policy
        settings_stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tenant_id)
        settings = (await db.execute(settings_stmt)).scalars().first()
        enforcement = settings.equipment_calibration_enforcement if settings else "BLOCK"

        if not is_usable and not payload.override_applied:
            if enforcement in ("BLOCK", "STRICT"):
                reasons_str = (
                    "; ".join(blocking_reasons)
                    if blocking_reasons
                    else "Calibration expired or invalid"
                )
                raise ValidationError(
                    f"Instrument '{instrument.name}' is calibration locked ({reasons_str}). "
                    f"Supervised calibration override required to proceed."
                )

        cal_status = "CALIBRATED" if is_usable else "CALIBRATION_EXPIRED"

        # 5. Persist TestEquipmentUsage snapshot
        usage = TestEquipmentUsage(
            tenant_id=tenant_id,
            execution_id=execution.id,
            instrument_id=instrument.id,
            instrument_name=instrument.name,
            serial_number=instrument.serial_number,
            calibration_status_at_test=cal_status,
            calibration_valid_until=instrument.current_calibration_due,
            is_calibration_valid=is_usable,
            override_applied=payload.override_applied,
            override_reason=payload.override_reason if payload.override_applied else None,
            override_authorized_by_user_id=user_id if payload.override_applied else None,
            equipment_readings=payload.equipment_readings,
            recorded_by_user_id=user_id,
            created_at=now,
        )
        db.add(usage)
        await db.flush()

        return EquipmentUsageResponse.model_validate(usage)

    @classmethod
    async def list_equipment_usage(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> list[EquipmentUsageResponse]:
        """Lists all equipment bound to the given test execution."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestEquipmentUsage)
            .where(
                TestEquipmentUsage.execution_id == execution_id,
                TestEquipmentUsage.tenant_id == tenant_id,
            )
            .order_by(TestEquipmentUsage.created_at.asc())
        )
        records = (await db.execute(stmt)).scalars().all()
        return [EquipmentUsageResponse.model_validate(r) for r in records]

    @classmethod
    async def upload_attachment(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        file_name: str,
        content_bytes: bytes,
        caption: str | None = None,
        attachment_type: str = "EVIDENCE_PHOTO",
        datasheet_record_id: uuid.UUID | None = None,
        parameter_id: str | None = None,
    ) -> AttachmentUploadResponse:
        """Validates file magic bytes, enforces tenant storage isolation, and records attachment metadata."""
        await set_tenant_context(db, tenant_id)

        # 1. Verify Execution
        exec_stmt = select(TestExecution).where(
            TestExecution.id == execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if not execution:
            raise NotFoundError("Test execution record not found.")

        # 2. Load execution settings
        settings_stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tenant_id)
        settings = (await db.execute(settings_stmt)).scalars().first()
        max_size_bytes = (settings.max_attachment_size_mb if settings else 10) * 1024 * 1024
        allowed_mimes = (
            settings.allowed_attachment_mimes
            if (settings and settings.allowed_attachment_mimes)
            else ["image/jpeg", "image/png", "application/pdf"]
        )

        file_size = len(content_bytes)
        if file_size > max_size_bytes:
            raise ValidationError(
                f"File size ({file_size / (1024 * 1024):.2f} MB) exceeds maximum allowed limit of {max_size_bytes / (1024 * 1024):.0f} MB."
            )

        # 3. Magic Byte Sniffing (Never trust client Content-Type)
        sniffed_mime = _sniff_mime_type(content_bytes)
        if not sniffed_mime or sniffed_mime not in allowed_mimes:
            raise ValidationError(
                f"File type '{sniffed_mime or 'unknown'}' is not permitted. Allowed MIME types: {', '.join(allowed_mimes)}."
            )

        # 4. Generate isolated tenant storage key & SHA-256 hash
        file_hash = hashlib.sha256(content_bytes).hexdigest()
        unique_file_id = uuid.uuid4()
        storage_key = f"{tenant_id}/testing/{execution_id}/{unique_file_id}-{file_name}"
        now = datetime.now(UTC)

        # 5. Persist TestAttachment
        attachment = TestAttachment(
            tenant_id=tenant_id,
            execution_id=execution.id,
            datasheet_record_id=datasheet_record_id,
            parameter_id=parameter_id,
            file_name=file_name,
            file_size_bytes=file_size,
            mime_type=sniffed_mime,
            storage_key=storage_key,
            sha256_hash=file_hash,
            caption=caption,
            attachment_type=attachment_type,
            uploaded_by_user_id=user_id,
        )
        db.add(attachment)
        await db.flush()

        return AttachmentUploadResponse(
            id=attachment.id,
            execution_id=execution.id,
            datasheet_record_id=datasheet_record_id,
            parameter_id=parameter_id,
            file_name=file_name,
            file_size_bytes=file_size,
            mime_type=sniffed_mime,
            storage_key=storage_key,
            sha256_hash=file_hash,
            caption=caption,
            attachment_type=attachment_type,
            uploaded_at=attachment.created_at or now,
        )

    @classmethod
    async def list_attachments(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> list[AttachmentUploadResponse]:
        """Lists all attachments uploaded for the given execution."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestAttachment)
            .where(
                TestAttachment.execution_id == execution_id,
                TestAttachment.tenant_id == tenant_id,
            )
            .order_by(TestAttachment.created_at.asc())
        )
        attachments = (await db.execute(stmt)).scalars().all()
        return [
            AttachmentUploadResponse(
                id=a.id,
                execution_id=a.execution_id,
                datasheet_record_id=a.datasheet_record_id,
                parameter_id=a.parameter_id,
                file_name=a.file_name,
                file_size_bytes=a.file_size_bytes,
                mime_type=a.mime_type,
                storage_key=a.storage_key,
                sha256_hash=a.sha256_hash,
                caption=a.caption,
                attachment_type=a.attachment_type,
                uploaded_at=a.created_at,
            )
            for a in attachments
        ]

    @classmethod
    async def record_deviation(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: TestDeviationCreateRequest,
    ) -> TestDeviationResponse:
        """Records a formal test procedure or environmental deviation."""
        await set_tenant_context(db, tenant_id)

        exec_stmt = select(TestExecution).where(
            TestExecution.id == execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if not execution:
            raise NotFoundError("Test execution record not found.")

        # Check optional reason code
        if payload.reason_id:
            reason_stmt = select(ReasonCatalogue).where(
                ReasonCatalogue.id == payload.reason_id,
                and_(
                    (ReasonCatalogue.tenant_id == tenant_id) | (ReasonCatalogue.tenant_id.is_(None))
                ),
            )
            reason = (await db.execute(reason_stmt)).scalars().first()
            if not reason:
                raise NotFoundError("Reason catalogue code not found.")

        now = datetime.now(UTC)
        deviation = TestDeviationRecord(
            tenant_id=tenant_id,
            execution_id=execution.id,
            deviation_type=payload.deviation_type,
            severity=payload.severity,
            description=payload.description,
            reason_id=payload.reason_id,
            affected_parameter_id=payload.affected_parameter_id,
            observed_value=payload.observed_value,
            expected_range=payload.expected_range,
            is_approved=False,
            reported_by_user_id=user_id,
            created_at=now,
        )
        db.add(deviation)
        await db.flush()

        return TestDeviationResponse.model_validate(deviation)

    @classmethod
    async def list_deviations(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> list[TestDeviationResponse]:
        """Lists all recorded deviations for an execution."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestDeviationRecord)
            .where(
                TestDeviationRecord.execution_id == execution_id,
                TestDeviationRecord.tenant_id == tenant_id,
            )
            .order_by(TestDeviationRecord.created_at.asc())
        )
        records = (await db.execute(stmt)).scalars().all()
        return [TestDeviationResponse.model_validate(r) for r in records]

    @classmethod
    async def ingest_device_reading(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DeviceReadingIngestRequest,
    ) -> DeviceReadingIngestResponse:
        """Parses hardware datastream via DeviceAdapter and populates active observation values."""
        await set_tenant_context(db, tenant_id)

        # 1. Load Execution & associated Datasheet
        exec_stmt = select(TestExecution).where(
            TestExecution.id == execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if not execution:
            raise NotFoundError("Test execution record not found.")

        ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.execution_id == execution.id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(ds_stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Active datasheet record not found for this execution.")

        if datasheet.is_locked:
            raise ConflictError("Datasheet is locked and cannot receive device readings.")

        # 2. Invoke Device Adapter
        adapter = get_device_adapter(payload.adapter_type)
        try:
            parsed = adapter.parse_payload(payload.raw_payload.encode("utf-8"))
        except Exception as exc:
            raise ValidationError(f"Failed to parse hardware device payload: {exc}") from exc

        parsed_val = parsed.get("value")
        if parsed_val is None:
            # Check for alternative keys like 'force_kn' or 'load_kn'
            for k in ("force_kn", "load_kn", "weight"):
                if k in parsed:
                    parsed_val = parsed[k]
                    break

        if parsed_val is None:
            raise ValidationError(
                f"Parsed device payload does not contain numeric reading: {parsed}"
            )

        unit = parsed.get("unit")
        now = datetime.now(UTC)

        # 3. Apply to Datasheet
        if payload.row_index is not None:
            # Tabular observation row
            obs_stmt = select(DatasheetObservation).where(
                DatasheetObservation.datasheet_record_id == datasheet.id,
                DatasheetObservation.row_index == payload.row_index,
                DatasheetObservation.tenant_id == tenant_id,
            )
            obs = (await db.execute(obs_stmt)).scalars().first()
            if obs:
                new_data = dict(obs.observation_data)
                new_data[payload.target_parameter_id] = float(parsed_val)
                obs.observation_data = new_data
                obs.updated_at = now
            else:
                new_obs = DatasheetObservation(
                    tenant_id=tenant_id,
                    datasheet_record_id=datasheet.id,
                    row_index=payload.row_index,
                    observation_data={payload.target_parameter_id: float(parsed_val)},
                )
                db.add(new_obs)
        else:
            # Top-level field value
            fv_stmt = select(DatasheetFieldValue).where(
                DatasheetFieldValue.datasheet_record_id == datasheet.id,
                DatasheetFieldValue.parameter_id == payload.target_parameter_id,
                DatasheetFieldValue.tenant_id == tenant_id,
            )
            fv = (await db.execute(fv_stmt)).scalars().first()
            if fv:
                fv.numeric_value = float(parsed_val)
                fv.text_value = str(parsed_val)
                if unit:
                    fv.unit_symbol = unit
                fv.updated_at = now
            else:
                new_fv = DatasheetFieldValue(
                    tenant_id=tenant_id,
                    datasheet_record_id=datasheet.id,
                    parameter_id=payload.target_parameter_id,
                    field_type="DECIMAL",
                    numeric_value=float(parsed_val),
                    text_value=str(parsed_val),
                    unit_symbol=unit,
                    entered_by_user_id=user_id,
                )
                db.add(new_fv)

        datasheet.version += 1
        datasheet.updated_at = now
        await db.flush()

        return DeviceReadingIngestResponse(
            target_parameter_id=payload.target_parameter_id,
            parsed_reading=Decimal(str(parsed_val)),
            unit=unit,
            adapter_type=adapter.get_adapter_type(),
            applied_to_datasheet=True,
            ingested_at=now,
        )
