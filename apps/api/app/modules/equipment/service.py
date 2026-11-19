"""Service layer for Laboratory Equipment, Instrument Register, and Maintenance Logs."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.catalogues.models import MasterTest, MeasurementUnit
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.equipment.models import EquipmentTestLink, Instrument, InstrumentMaintenanceLog
from app.modules.equipment.schemas import (
    CreateInstrumentRequest,
    CreateMaintenanceLogRequest,
    EquipmentTestLinkRequest,
    EquipmentTestLinkResponse,
    InstrumentListResponse,
    InstrumentResponse,
    InstrumentStatusTransitionRequest,
    MaintenanceLogListResponse,
    MaintenanceLogResponse,
    UpdateInstrumentRequest,
)
from app.modules.users.models import LaboratorySection


class EquipmentService:
    """Business operations for equipment asset registry and maintenance history."""

    @staticmethod
    def _to_instrument_response(
        instrument: Instrument,
        section_name: str | None = None,
        unit_symbol: str | None = None,
    ) -> InstrumentResponse:
        """Transforms an Instrument entity and lookups into an InstrumentResponse."""
        return InstrumentResponse(
            id=instrument.id,
            tenant_id=instrument.tenant_id,
            laboratory_id=instrument.laboratory_id,
            section_id=instrument.section_id,
            section_name=section_name,
            instrument_id=instrument.instrument_id,
            name=instrument.name,
            manufacturer=instrument.manufacturer,
            model_number=instrument.model_number,
            serial_number=instrument.serial_number,
            range_minimum=instrument.range_minimum,
            range_maximum=instrument.range_maximum,
            unit_id=instrument.unit_id,
            unit_symbol=unit_symbol,
            least_count=instrument.least_count,
            purchase_date=instrument.purchase_date,
            installation_date=instrument.installation_date,
            calibration_frequency_days=instrument.calibration_frequency_days,
            current_calibration_due=instrument.current_calibration_due,
            status=instrument.status,
            is_active=instrument.is_active,
            created_at=instrument.created_at,
            updated_at=instrument.updated_at,
        )

    @classmethod
    async def create_instrument(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        payload: CreateInstrumentRequest,
    ) -> InstrumentResponse:
        """Registers a new instrument asset within the laboratory."""
        normalized_asset_code = payload.instrument_id.strip()

        # 1. Uniqueness check within tenant
        existing = (
            await db.execute(
                select(Instrument).where(
                    Instrument.tenant_id == tenant_id,
                    Instrument.instrument_id == normalized_asset_code,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise ConflictError(
                f"An instrument with asset code '{normalized_asset_code}' already exists in this laboratory."
            )

        # 2. Validate section if assigned
        section_name = None
        if payload.section_id:
            section = (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.id == payload.section_id,
                        LaboratorySection.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not section:
                raise NotFoundError(f"Laboratory section '{payload.section_id}' not found.")
            section_name = section.name

        # 3. Validate unit if specified
        unit_symbol = None
        if payload.unit_id:
            unit = (
                await db.execute(
                    select(MeasurementUnit).where(
                        MeasurementUnit.id == payload.unit_id,
                        or_(
                            MeasurementUnit.tenant_id == tenant_id,
                            MeasurementUnit.tenant_id.is_(None),
                        ),
                    )
                )
            ).scalar_one_or_none()
            if not unit:
                raise NotFoundError(f"Measurement unit '{payload.unit_id}' not found.")
            unit_symbol = unit.symbol

        instrument = Instrument(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            section_id=payload.section_id,
            instrument_id=normalized_asset_code,
            name=payload.name.strip(),
            manufacturer=payload.manufacturer.strip() if payload.manufacturer else None,
            model_number=payload.model_number.strip() if payload.model_number else None,
            serial_number=payload.serial_number.strip() if payload.serial_number else None,
            range_minimum=payload.range_minimum,
            range_maximum=payload.range_maximum,
            unit_id=payload.unit_id,
            least_count=payload.least_count,
            purchase_date=payload.purchase_date,
            installation_date=payload.installation_date,
            calibration_frequency_days=payload.calibration_frequency_days,
            status=payload.status.value,
            is_active=payload.is_active,
        )
        db.add(instrument)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EQUIPMENT",
            entity_id=instrument.id,
            action="CREATE",
            after_state={
                "asset_code": instrument.instrument_id,
                "name": instrument.name,
                "status": instrument.status,
            },
        )

        return cls._to_instrument_response(instrument, section_name, unit_symbol)

    @classmethod
    async def get_instrument(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
    ) -> InstrumentResponse:
        """Retrieves instrument asset details by ID."""
        stmt = (
            select(Instrument, LaboratorySection.name, MeasurementUnit.symbol)
            .outerjoin(LaboratorySection, Instrument.section_id == LaboratorySection.id)
            .outerjoin(MeasurementUnit, Instrument.unit_id == MeasurementUnit.id)
            .where(
                Instrument.id == instrument_id,
                Instrument.tenant_id == tenant_id,
            )
        )
        row = (await db.execute(stmt)).first()
        if not row:
            raise NotFoundError(f"Instrument '{instrument_id}' not found.")

        instrument, section_name, unit_symbol = row
        return cls._to_instrument_response(instrument, section_name, unit_symbol)

    @classmethod
    async def update_instrument(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        payload: UpdateInstrumentRequest,
    ) -> InstrumentResponse:
        """Updates specifications and section assignment for an existing instrument."""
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

        # Validate section if updated
        if payload.section_id is not None:
            section = (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.id == payload.section_id,
                        LaboratorySection.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not section:
                raise NotFoundError(f"Laboratory section '{payload.section_id}' not found.")
            instrument.section_id = payload.section_id

        # Validate unit if updated
        if payload.unit_id is not None:
            unit = (
                await db.execute(
                    select(MeasurementUnit).where(
                        MeasurementUnit.id == payload.unit_id,
                        or_(
                            MeasurementUnit.tenant_id == tenant_id,
                            MeasurementUnit.tenant_id.is_(None),
                        ),
                    )
                )
            ).scalar_one_or_none()
            if not unit:
                raise NotFoundError(f"Measurement unit '{payload.unit_id}' not found.")
            instrument.unit_id = payload.unit_id

        # Validate range boundary consistency against combined current/updated values
        new_min = (
            payload.range_minimum if payload.range_minimum is not None else instrument.range_minimum
        )
        new_max = (
            payload.range_maximum if payload.range_maximum is not None else instrument.range_maximum
        )
        if new_min is not None and new_max is not None and new_min > new_max:
            raise ValidationError(
                f"Operational range minimum ({new_min}) cannot be greater than range maximum ({new_max})."
            )

        # Apply update fields
        if payload.name is not None:
            instrument.name = payload.name.strip()
        if payload.manufacturer is not None:
            instrument.manufacturer = payload.manufacturer.strip()
        if payload.model_number is not None:
            instrument.model_number = payload.model_number.strip()
        if payload.serial_number is not None:
            instrument.serial_number = payload.serial_number.strip()
        if payload.range_minimum is not None:
            instrument.range_minimum = payload.range_minimum
        if payload.range_maximum is not None:
            instrument.range_maximum = payload.range_maximum
        if payload.least_count is not None:
            instrument.least_count = payload.least_count
        if payload.purchase_date is not None:
            instrument.purchase_date = payload.purchase_date
        if payload.installation_date is not None:
            instrument.installation_date = payload.installation_date
        if payload.calibration_frequency_days is not None:
            instrument.calibration_frequency_days = payload.calibration_frequency_days
        if payload.is_active is not None:
            instrument.is_active = payload.is_active

        await db.flush()

        # Fetch joined metadata for response
        return await cls.get_instrument(db=db, tenant_id=tenant_id, instrument_id=instrument.id)

    @classmethod
    async def transition_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        payload: InstrumentStatusTransitionRequest,
    ) -> InstrumentResponse:
        """Transitions the operational state of an instrument (ACTIVE, MAINTENANCE, OUT_OF_SERVICE, DECOMMISSIONED)."""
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

        instrument.status = payload.status.value
        await db.flush()

        return await cls.get_instrument(db=db, tenant_id=tenant_id, instrument_id=instrument.id)

    @classmethod
    async def list_instruments(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        section_id: uuid.UUID | None = None,
        status: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> InstrumentListResponse:
        """Lists laboratory instruments with filtering and pagination."""
        stmt = (
            select(Instrument, LaboratorySection.name, MeasurementUnit.symbol)
            .outerjoin(LaboratorySection, Instrument.section_id == LaboratorySection.id)
            .outerjoin(MeasurementUnit, Instrument.unit_id == MeasurementUnit.id)
            .where(
                Instrument.tenant_id == tenant_id,
                Instrument.laboratory_id == laboratory_id,
            )
        )
        count_stmt = select(func.count(Instrument.id)).where(
            Instrument.tenant_id == tenant_id,
            Instrument.laboratory_id == laboratory_id,
        )

        if section_id is not None:
            stmt = stmt.where(Instrument.section_id == section_id)
            count_stmt = count_stmt.where(Instrument.section_id == section_id)

        if status is not None:
            stmt = stmt.where(Instrument.status == status)
            count_stmt = count_stmt.where(Instrument.status == status)

        if is_active is not None:
            stmt = stmt.where(Instrument.is_active == is_active)
            count_stmt = count_stmt.where(Instrument.is_active == is_active)

        if search:
            search_pattern = f"%{search.strip()}%"
            filter_expr = or_(
                Instrument.instrument_id.ilike(search_pattern),
                Instrument.name.ilike(search_pattern),
                Instrument.manufacturer.ilike(search_pattern),
                Instrument.model_number.ilike(search_pattern),
                Instrument.serial_number.ilike(search_pattern),
            )
            stmt = stmt.where(filter_expr)
            count_stmt = count_stmt.where(filter_expr)

        total = (await db.execute(count_stmt)).scalar() or 0

        stmt = (
            stmt.order_by(Instrument.instrument_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await db.execute(stmt)).all()

        items = [
            cls._to_instrument_response(inst, sec_name, u_sym) for inst, sec_name, u_sym in rows
        ]
        return InstrumentListResponse(items=items, total=total)

    @staticmethod
    async def create_maintenance_log(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        payload: CreateMaintenanceLogRequest,
    ) -> MaintenanceLogResponse:
        """Logs a preventive, breakdown, or verification maintenance event for an instrument."""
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

        log = InstrumentMaintenanceLog(
            tenant_id=tenant_id,
            instrument_id=instrument.id,
            maintenance_date=payload.maintenance_date,
            event_type=payload.event_type.value,
            service_provider=payload.service_provider.strip() if payload.service_provider else None,
            description=payload.description.strip(),
            cost=payload.cost,
            performed_by_name=payload.performed_by_name.strip()
            if payload.performed_by_name
            else None,
            next_scheduled_date=payload.next_scheduled_date,
        )
        db.add(log)

        if payload.update_status_to is not None:
            instrument.status = payload.update_status_to.value

        await db.flush()

        return MaintenanceLogResponse(
            id=log.id,
            tenant_id=log.tenant_id,
            instrument_id=log.instrument_id,
            maintenance_date=log.maintenance_date,
            event_type=log.event_type,
            service_provider=log.service_provider,
            description=log.description,
            cost=log.cost,
            performed_by_name=log.performed_by_name,
            next_scheduled_date=log.next_scheduled_date,
            created_at=log.created_at,
            updated_at=log.updated_at,
        )

    @staticmethod
    async def list_maintenance_logs(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        event_type: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> MaintenanceLogListResponse:
        """Lists historical maintenance entries recorded for an instrument."""
        # Verify instrument belongs to tenant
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

        stmt = select(InstrumentMaintenanceLog).where(
            InstrumentMaintenanceLog.tenant_id == tenant_id,
            InstrumentMaintenanceLog.instrument_id == instrument_id,
        )
        count_stmt = select(func.count(InstrumentMaintenanceLog.id)).where(
            InstrumentMaintenanceLog.tenant_id == tenant_id,
            InstrumentMaintenanceLog.instrument_id == instrument_id,
        )

        if event_type:
            stmt = stmt.where(InstrumentMaintenanceLog.event_type == event_type)
            count_stmt = count_stmt.where(InstrumentMaintenanceLog.event_type == event_type)

        total = (await db.execute(count_stmt)).scalar() or 0

        stmt = (
            stmt.order_by(
                InstrumentMaintenanceLog.maintenance_date.desc(),
                InstrumentMaintenanceLog.created_at.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        logs = (await db.execute(stmt)).scalars().all()

        items = [
            MaintenanceLogResponse(
                id=log.id,
                tenant_id=log.tenant_id,
                instrument_id=log.instrument_id,
                maintenance_date=log.maintenance_date,
                event_type=log.event_type,
                service_provider=log.service_provider,
                description=log.description,
                cost=log.cost,
                performed_by_name=log.performed_by_name,
                next_scheduled_date=log.next_scheduled_date,
                created_at=log.created_at,
                updated_at=log.updated_at,
            )
            for log in logs
        ]
        return MaintenanceLogListResponse(items=items, total=total)

    @classmethod
    async def link_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        payload: EquipmentTestLinkRequest,
    ) -> EquipmentTestLinkResponse:
        """Links an instrument to a master test qualification."""
        inst = await cls.get_instrument(db, tenant_id, instrument_id)
        test_stmt = select(MasterTest).where(
            MasterTest.id == payload.master_test_id,
            or_(MasterTest.tenant_id.is_(None), MasterTest.tenant_id == tenant_id),
        )
        test = (await db.execute(test_stmt)).scalar_one_or_none()
        if not test:
            raise NotFoundError(f"Master test '{payload.master_test_id}' not found.")

        # Check existing link
        link_stmt = select(EquipmentTestLink).where(
            EquipmentTestLink.tenant_id == tenant_id,
            EquipmentTestLink.instrument_id == instrument_id,
            EquipmentTestLink.master_test_id == payload.master_test_id,
        )
        existing = (await db.execute(link_stmt)).scalar_one_or_none()
        if existing:
            existing.is_mandatory = payload.is_mandatory
            existing.is_active = True
            await db.flush()
            return EquipmentTestLinkResponse(
                id=existing.id,
                tenant_id=existing.tenant_id,
                instrument_id=existing.instrument_id,
                master_test_id=existing.master_test_id,
                master_test_code=test.code,
                master_test_name=test.name,
                instrument_code=inst.instrument_id,
                instrument_name=inst.name,
                is_mandatory=existing.is_mandatory,
                is_active=existing.is_active,
                created_at=existing.created_at,
                updated_at=existing.updated_at,
            )

        link = EquipmentTestLink(
            tenant_id=tenant_id,
            instrument_id=instrument_id,
            master_test_id=payload.master_test_id,
            is_mandatory=payload.is_mandatory,
            is_active=True,
        )
        db.add(link)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EQUIPMENT",
            entity_id=instrument_id,
            action="LINK_TEST",
            after_state={"test_code": test.code, "is_mandatory": link.is_mandatory},
        )

        return EquipmentTestLinkResponse(
            id=link.id,
            tenant_id=link.tenant_id,
            instrument_id=link.instrument_id,
            master_test_id=link.master_test_id,
            master_test_code=test.code,
            master_test_name=test.name,
            instrument_code=inst.instrument_id,
            instrument_name=inst.name,
            is_mandatory=link.is_mandatory,
            is_active=link.is_active,
            created_at=link.created_at,
            updated_at=link.updated_at,
        )

    @classmethod
    async def unlink_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
        master_test_id: uuid.UUID,
    ) -> None:
        """Removes qualification link between instrument and test."""
        stmt = select(EquipmentTestLink).where(
            EquipmentTestLink.tenant_id == tenant_id,
            EquipmentTestLink.instrument_id == instrument_id,
            EquipmentTestLink.master_test_id == master_test_id,
        )
        link = (await db.execute(stmt)).scalar_one_or_none()
        if not link:
            raise NotFoundError("Equipment test link not found.")

        await db.delete(link)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EQUIPMENT",
            entity_id=instrument_id,
            action="UNLINK_TEST",
            after_state={"test_id": str(master_test_id)},
        )

    @classmethod
    async def list_linked_tests(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        instrument_id: uuid.UUID,
    ) -> list[EquipmentTestLinkResponse]:
        """Lists all master tests qualified for a specific instrument."""
        stmt = (
            select(
                EquipmentTestLink,
                MasterTest.code,
                MasterTest.name,
                Instrument.instrument_id,
                Instrument.name,
            )
            .join(MasterTest, EquipmentTestLink.master_test_id == MasterTest.id)
            .join(Instrument, EquipmentTestLink.instrument_id == Instrument.id)
            .where(
                EquipmentTestLink.tenant_id == tenant_id,
                EquipmentTestLink.instrument_id == instrument_id,
                EquipmentTestLink.is_active.is_(True),
            )
        )
        rows = (await db.execute(stmt)).all()
        return [
            EquipmentTestLinkResponse(
                id=link.id,
                tenant_id=link.tenant_id,
                instrument_id=link.instrument_id,
                master_test_id=link.master_test_id,
                master_test_code=test_code,
                master_test_name=test_name,
                instrument_code=inst_code,
                instrument_name=inst_name,
                is_mandatory=link.is_mandatory,
                is_active=link.is_active,
                created_at=link.created_at,
                updated_at=link.updated_at,
            )
            for link, test_code, test_name, inst_code, inst_name in rows
        ]

    @classmethod
    async def list_qualified_instruments_for_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        master_test_id: uuid.UUID,
    ) -> list[EquipmentTestLinkResponse]:
        """Lists all instruments qualified to perform a specific test."""
        stmt = (
            select(
                EquipmentTestLink,
                MasterTest.code,
                MasterTest.name,
                Instrument.instrument_id,
                Instrument.name,
            )
            .join(MasterTest, EquipmentTestLink.master_test_id == MasterTest.id)
            .join(Instrument, EquipmentTestLink.instrument_id == Instrument.id)
            .where(
                EquipmentTestLink.tenant_id == tenant_id,
                EquipmentTestLink.master_test_id == master_test_id,
                EquipmentTestLink.is_active.is_(True),
            )
        )
        rows = (await db.execute(stmt)).all()
        return [
            EquipmentTestLinkResponse(
                id=link.id,
                tenant_id=link.tenant_id,
                instrument_id=link.instrument_id,
                master_test_id=link.master_test_id,
                master_test_code=test_code,
                master_test_name=test_name,
                instrument_code=inst_code,
                instrument_name=inst_name,
                is_mandatory=link.is_mandatory,
                is_active=link.is_active,
                created_at=link.created_at,
                updated_at=link.updated_at,
            )
            for link, test_code, test_name, inst_code, inst_name in rows
        ]
