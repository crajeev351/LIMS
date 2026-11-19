"""Service layer for Equipment Calibration Governance, Expiry Enforcement, and Overrides."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.storage.service import get_storage_service
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.equipment.calibration_schemas import (
    CalibrationListResponse,
    CalibrationResponse,
    CalibrationStatus,
    CreateCalibrationRequest,
    ExpiringInstrumentResponse,
    ExpiringInstrumentsListResponse,
    InstrumentReadinessResponse,
    OverrideCalibrationRequest,
    PresignedUploadUrlResponse,
)
from app.modules.equipment.models import Instrument, InstrumentCalibration
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    UserTenantMembership,
)


class CalibrationService:
    """Business operations for accredited equipment calibrations, expiry tracking, and auditable overrides."""

    @staticmethod
    def _to_calibration_response(
        calibration: InstrumentCalibration,
        overridden_by_name: str | None = None,
    ) -> CalibrationResponse:
        """Transforms InstrumentCalibration entity into CalibrationResponse with dynamic expiry status."""
        today = date.today()
        days_left = (calibration.due_date - today).days

        # Dynamic status evaluation
        status = calibration.status
        if status != CalibrationStatus.OVERRIDDEN.value:
            if calibration.due_date < today:
                status = CalibrationStatus.EXPIRED.value
            else:
                status = CalibrationStatus.VALID.value

        return CalibrationResponse(
            id=calibration.id,
            tenant_id=calibration.tenant_id,
            instrument_id=calibration.instrument_id,
            calibration_date=calibration.calibration_date,
            due_date=calibration.due_date,
            calibrated_by_agency=calibration.calibrated_by_agency,
            certificate_number=calibration.certificate_number,
            certificate_file_url=calibration.certificate_file_url,
            traceability_details=calibration.traceability_details,
            uncertainty_measurement=calibration.uncertainty_measurement,
            status=status,
            override_reason=calibration.override_reason,
            overridden_by_user_id=calibration.overridden_by_user_id,
            overridden_by_name=overridden_by_name,
            overridden_at=calibration.overridden_at,
            days_until_expiry=days_left,
            created_at=calibration.created_at,
            updated_at=calibration.updated_at,
        )

    @classmethod
    async def create_calibration(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        payload: CreateCalibrationRequest,
    ) -> CalibrationResponse:
        """Records an accredited calibration event and synchronizes instrument due date."""
        # 1. Verify instrument exists for tenant
        instrument = (
            await db.execute(
                select(Instrument).where(
                    Instrument.id == instrument_id,
                    Instrument.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not instrument:
            raise NotFoundError(f"Instrument '{instrument_id}' not found.")

        # 2. Compute due date if not explicitly supplied
        effective_due_date = payload.due_date
        if effective_due_date is None:
            effective_due_date = payload.calibration_date + timedelta(
                days=instrument.calibration_frequency_days
            )

        if effective_due_date <= payload.calibration_date:
            raise ValidationError(
                f"Calibration expiration due date ({effective_due_date}) must be later than "
                f"the calibration execution date ({payload.calibration_date})."
            )

        # 3. Check certificate number uniqueness within tenant
        normalized_cert = payload.certificate_number.strip()
        existing = (
            await db.execute(
                select(InstrumentCalibration).where(
                    InstrumentCalibration.tenant_id == tenant_id,
                    InstrumentCalibration.certificate_number == normalized_cert,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise ConflictError(
                f"Calibration certificate number '{normalized_cert}' already exists in this laboratory."
            )

        # 4. Determine initial status
        today = date.today()
        initial_status = (
            CalibrationStatus.EXPIRED.value
            if effective_due_date < today
            else CalibrationStatus.VALID.value
        )

        calibration = InstrumentCalibration(
            tenant_id=tenant_id,
            instrument_id=instrument.id,
            calibration_date=payload.calibration_date,
            due_date=effective_due_date,
            calibrated_by_agency=payload.calibrated_by_agency.strip(),
            certificate_number=normalized_cert,
            certificate_file_url=payload.certificate_file_url.strip()
            if payload.certificate_file_url
            else None,
            traceability_details=payload.traceability_details.strip()
            if payload.traceability_details
            else None,
            uncertainty_measurement=payload.uncertainty_measurement.strip()
            if payload.uncertainty_measurement
            else None,
            status=initial_status,
        )
        db.add(calibration)

        # 5. Synchronize instrument current_calibration_due cache
        if (
            instrument.current_calibration_due is None
            or effective_due_date >= instrument.current_calibration_due
        ):
            instrument.current_calibration_due = effective_due_date

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EQUIPMENT",
            entity_id=instrument.id,
            action="CALIBRATE",
            after_state={
                "certificate_number": normalized_cert,
                "due_date": str(effective_due_date),
                "calibrated_by_agency": payload.calibrated_by_agency,
            },
        )

        return cls._to_calibration_response(calibration)

    @classmethod
    async def get_calibration(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        calibration_id: uuid.UUID,
    ) -> CalibrationResponse:
        """Retrieves a specific calibration record by ID."""
        stmt = (
            select(InstrumentCalibration, EmployeeProfile.full_name)
            .outerjoin(
                UserTenantMembership,
                InstrumentCalibration.overridden_by_user_id == UserTenantMembership.user_id,
            )
            .outerjoin(
                EmployeeProfile,
                UserTenantMembership.id == EmployeeProfile.membership_id,
            )
            .where(
                InstrumentCalibration.id == calibration_id,
                InstrumentCalibration.instrument_id == instrument_id,
                InstrumentCalibration.tenant_id == tenant_id,
            )
        )
        row = (await db.execute(stmt)).first()
        if not row:
            raise NotFoundError(f"Calibration record '{calibration_id}' not found.")

        calibration, approver_name = row
        return cls._to_calibration_response(calibration, approver_name)

    @classmethod
    async def list_calibrations(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        page: int = 1,
        page_size: int = 50,
    ) -> CalibrationListResponse:
        """Lists all calibration history entries for an instrument."""
        # Verify instrument exists
        inst = (
            await db.execute(
                select(Instrument.id).where(
                    Instrument.id == instrument_id,
                    Instrument.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not inst:
            raise NotFoundError(f"Instrument '{instrument_id}' not found.")

        count_stmt = select(func.count(InstrumentCalibration.id)).where(
            InstrumentCalibration.instrument_id == instrument_id,
            InstrumentCalibration.tenant_id == tenant_id,
        )
        total = (await db.execute(count_stmt)).scalar() or 0

        stmt = (
            select(InstrumentCalibration, EmployeeProfile.full_name)
            .outerjoin(
                UserTenantMembership,
                InstrumentCalibration.overridden_by_user_id == UserTenantMembership.user_id,
            )
            .outerjoin(
                EmployeeProfile,
                UserTenantMembership.id == EmployeeProfile.membership_id,
            )
            .where(
                InstrumentCalibration.instrument_id == instrument_id,
                InstrumentCalibration.tenant_id == tenant_id,
            )
            .order_by(
                InstrumentCalibration.due_date.desc(),
                InstrumentCalibration.calibration_date.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await db.execute(stmt)).all()

        items = [cls._to_calibration_response(cal, approver_name) for cal, approver_name in rows]
        return CalibrationListResponse(items=items, total=total)

    @classmethod
    async def override_calibration(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        calibration_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: OverrideCalibrationRequest,
    ) -> CalibrationResponse:
        """Auditable Quality Head authorization granting exceptional testing clearance for expired calibration."""
        calibration = (
            await db.execute(
                select(InstrumentCalibration).where(
                    InstrumentCalibration.id == calibration_id,
                    InstrumentCalibration.instrument_id == instrument_id,
                    InstrumentCalibration.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not calibration:
            raise NotFoundError(f"Calibration record '{calibration_id}' not found.")

        calibration.status = CalibrationStatus.OVERRIDDEN.value
        calibration.override_reason = payload.override_reason.strip()
        calibration.overridden_by_user_id = user_id
        calibration.overridden_at = datetime.now(UTC)

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EQUIPMENT",
            entity_id=instrument_id,
            action="CALIBRATION_OVERRIDE",
            changed_by_user_id=user_id,
            change_reason=payload.override_reason.strip(),
            after_state={
                "calibration_id": str(calibration.id),
                "status": CalibrationStatus.OVERRIDDEN.value,
            },
        )

        # Query approver profile name
        approver = (
            await db.execute(
                select(EmployeeProfile.full_name)
                .join(
                    UserTenantMembership,
                    EmployeeProfile.membership_id == UserTenantMembership.id,
                )
                .where(UserTenantMembership.user_id == user_id)
            )
        ).scalar_one_or_none()

        return cls._to_calibration_response(calibration, approver)

    @classmethod
    async def check_instrument_readiness(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
    ) -> InstrumentReadinessResponse:
        """Verifies whether an instrument is compliant and authorized for test scheduling under ISO 17025."""
        instrument = (
            await db.execute(
                select(Instrument).where(
                    Instrument.id == instrument_id,
                    Instrument.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not instrument:
            raise NotFoundError(f"Instrument '{instrument_id}' not found.")

        # Query latest calibration record
        latest_cal = (
            (
                await db.execute(
                    select(InstrumentCalibration)
                    .where(
                        InstrumentCalibration.instrument_id == instrument.id,
                        InstrumentCalibration.tenant_id == tenant_id,
                    )
                    .order_by(
                        InstrumentCalibration.due_date.desc(),
                        InstrumentCalibration.calibration_date.desc(),
                    )
                )
            )
            .scalars()
            .first()
        )

        blocking_reasons: list[str] = []
        warnings: list[str] = []
        today = date.today()

        # Query laboratory operational setting for restriction mode
        setting_stmt = select(LaboratoryOperationalSettings.equipment_restriction_mode).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
        restriction_mode = (await db.execute(setting_stmt)).scalar_one_or_none() or "BLOCK"

        # Operational status check
        if instrument.status != "ACTIVE":
            blocking_reasons.append(
                f"Instrument operational status is '{instrument.status}' (must be ACTIVE)."
            )

        # Calibration status check
        if not latest_cal:
            cal_status = "UNCALIBRATED"
            days_left = None
            cal_due = None
            if restriction_mode == "WARN":
                warnings.append("Instrument has no accredited calibration record on file.")
            else:
                blocking_reasons.append(
                    "Instrument has no accredited calibration record on file. "
                    "Testing is prohibited under ISO 17025 clause 6.4."
                )
        else:
            cal_due = latest_cal.due_date
            days_left = (cal_due - today).days

            if latest_cal.status == CalibrationStatus.OVERRIDDEN.value:
                cal_status = CalibrationStatus.OVERRIDDEN.value
                if restriction_mode == "BLOCK":
                    blocking_reasons.append(
                        f"Instrument calibration expired on {cal_due} ({abs(days_left)} days overdue). "
                        "Laboratory policy strictly blocks testing on expired equipment even if override is present."
                    )
            elif cal_due < today:
                cal_status = CalibrationStatus.EXPIRED.value
                if latest_cal.status != CalibrationStatus.EXPIRED.value:
                    latest_cal.status = CalibrationStatus.EXPIRED.value
                    await db.flush()

                if restriction_mode == "WARN":
                    warnings.append(
                        f"Instrument calibration expired on {cal_due} ({abs(days_left)} days overdue)."
                    )
                else:
                    blocking_reasons.append(
                        f"Instrument calibration expired on {cal_due} ({abs(days_left)} days overdue). "
                        "Testing is strictly prohibited under ISO 17025 clause 6.4 unless authorized with Quality Head override."
                    )
            else:
                cal_status = CalibrationStatus.VALID.value

        is_usable = len(blocking_reasons) == 0

        return InstrumentReadinessResponse(
            instrument_id=instrument.id,
            asset_code=instrument.instrument_id,
            name=instrument.name,
            operational_status=instrument.status,
            calibration_status=cal_status,
            current_calibration_due=cal_due,
            days_until_expiry=days_left,
            is_usable_for_testing=is_usable,
            blocking_reasons=blocking_reasons,
            warnings=warnings,
            restriction_mode=restriction_mode,
        )

    @classmethod
    async def list_expiring_instruments(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        within_days: int = 30,
        include_overdue: bool = True,
        page: int = 1,
        page_size: int = 50,
    ) -> ExpiringInstrumentsListResponse:
        """Lists active instruments with imminent or overdue calibration expiration dates."""
        today = date.today()
        threshold_date = today + timedelta(days=within_days)

        base_stmt = (
            select(Instrument, LaboratorySection.name)
            .outerjoin(LaboratorySection, Instrument.section_id == LaboratorySection.id)
            .where(
                Instrument.tenant_id == tenant_id,
                Instrument.laboratory_id == laboratory_id,
                Instrument.is_active.is_(True),
                Instrument.current_calibration_due.isnot(None),
            )
        )
        count_stmt = select(func.count(Instrument.id)).where(
            Instrument.tenant_id == tenant_id,
            Instrument.laboratory_id == laboratory_id,
            Instrument.is_active.is_(True),
            Instrument.current_calibration_due.isnot(None),
        )

        if include_overdue:
            base_stmt = base_stmt.where(Instrument.current_calibration_due <= threshold_date)
            count_stmt = count_stmt.where(Instrument.current_calibration_due <= threshold_date)
        else:
            base_stmt = base_stmt.where(
                Instrument.current_calibration_due >= today,
                Instrument.current_calibration_due <= threshold_date,
            )
            count_stmt = count_stmt.where(
                Instrument.current_calibration_due >= today,
                Instrument.current_calibration_due <= threshold_date,
            )

        total = (await db.execute(count_stmt)).scalar() or 0

        stmt = (
            base_stmt.order_by(Instrument.current_calibration_due.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await db.execute(stmt)).all()

        items = []
        for inst, section_name in rows:
            cal_due = inst.current_calibration_due
            days_left = (cal_due - today).days if cal_due else 0
            is_overdue = days_left < 0
            cal_status = (
                CalibrationStatus.EXPIRED.value if is_overdue else CalibrationStatus.VALID.value
            )

            items.append(
                ExpiringInstrumentResponse(
                    instrument_id=inst.id,
                    asset_code=inst.instrument_id,
                    name=inst.name,
                    section_name=section_name,
                    current_calibration_due=cal_due,
                    days_until_expiry=days_left,
                    calibration_status=cal_status,
                    is_overdue=is_overdue,
                )
            )

        return ExpiringInstrumentsListResponse(items=items, total=total)

    @classmethod
    def generate_certificate_upload_url(
        cls,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
    ) -> PresignedUploadUrlResponse:
        """Generates a secure short-lived presigned upload URL for direct certificate PDF upload."""
        storage = get_storage_service()
        res = storage.generate_presigned_upload_url(
            tenant_id=str(tenant_id),
            category="instruments",
            extension="pdf",
        )
        return PresignedUploadUrlResponse(
            upload_url=res["upload_url"],
            object_key=res["object_key"],
            expires_in=res["expires_in"],
        )
