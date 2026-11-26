"""Service layer for Test Scheduling Engine, Conflict Detection, and Calendar."""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.equipment.models import Instrument
from app.modules.scheduling.models import (
    EquipmentReservation,
    LaboratoryHoliday,
    PriorityDefinition,
    ReasonCatalogue,
    SchedulingAuditLog,
    SchedulingSettings,
    TechnicianCompetency,
    TechnicianUnavailability,
    TestAssignment,
    TestRecord,
    TestSchedule,
    TestScheduleHistory,
    TestStatusHistory,
    WorkflowStateDefinition,
    WorkflowTransition,
)
from app.modules.scheduling.schedule_schemas import (
    CalendarEventItem,
    CalendarFeedResponse,
    ScheduleConflictCheckRequest,
    ScheduleConflictCheckResponse,
    ScheduleConflictItem,
    TestScheduleCancelRequest,
    TestScheduleCreateRequest,
    TestScheduleListResponse,
    TestScheduleRescheduleRequest,
    TestScheduleResponse,
)
from app.modules.users.models import LaboratorySection, User

logger = logging.getLogger("app.scheduling.schedule_service")

# Prevent pytest from collecting this file as tests
__test__ = False


class TestScheduleService:
    """Enterprise scheduling engine managing slots, conflict detection, and calendar events."""

    # =========================================================================
    # Conflict Diagnosis Engine
    # =========================================================================

    @classmethod
    async def check_conflicts(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: ScheduleConflictCheckRequest,
        exclude_schedule_id: uuid.UUID | None = None,
    ) -> ScheduleConflictCheckResponse:
        """Simulates slot assignment and returns all diagnosed conflicts and severity."""
        await set_tenant_context(db, tenant_id)

        conflicts: list[ScheduleConflictItem] = []

        # Validate time format and order
        try:
            start_h, start_m = map(int, payload.start_time.split(":"))
            end_h, end_m = map(int, payload.end_time.split(":"))
            s_time = time(start_h, start_m)
            e_time = time(end_h, end_m)
            if s_time >= e_time:
                conflicts.append(
                    ScheduleConflictItem(
                        conflict_type="INVALID_TIME_RANGE",
                        severity="BLOCKING",
                        message=f"Start time '{payload.start_time}' must precede end time '{payload.end_time}'.",
                    )
                )
        except Exception:
            conflicts.append(
                ScheduleConflictItem(
                    conflict_type="INVALID_TIME_FORMAT",
                    severity="BLOCKING",
                    message="Times must be provided in valid HH:MM format (e.g. '09:30').",
                )
            )

        # 1. Fetch Tenant Scheduling Settings
        settings_stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant_id)
        sched_settings = (await db.execute(settings_stmt)).scalars().first()

        if sched_settings:
            # Check working days (ISO weekday: Monday=1, Sunday=7)
            weekday = payload.scheduled_date.isoweekday()
            if weekday not in sched_settings.working_days:
                conflicts.append(
                    ScheduleConflictItem(
                        conflict_type="OUTSIDE_WORKING_DAYS",
                        severity="WARNING",
                        message=f"Scheduled date ({payload.scheduled_date.strftime('%A')}) is outside laboratory working days.",
                    )
                )

            # Check working hours
            if (
                payload.start_time < sched_settings.working_hours_start
                or payload.end_time > sched_settings.working_hours_end
            ):
                conflicts.append(
                    ScheduleConflictItem(
                        conflict_type="OUTSIDE_WORKING_HOURS",
                        severity="WARNING",
                        message=(
                            f"Slot ({payload.start_time} - {payload.end_time}) falls outside standard working hours "
                            f"({sched_settings.working_hours_start} - {sched_settings.working_hours_end})."
                        ),
                    )
                )

        # 2. Check Laboratory Holidays
        hol_stmt = select(LaboratoryHoliday).where(
            LaboratoryHoliday.tenant_id == tenant_id,
            LaboratoryHoliday.holiday_date == payload.scheduled_date,
        )
        holiday = (await db.execute(hol_stmt)).scalars().first()
        if holiday:
            severity = "WARNING" if holiday.is_half_day else "BLOCKING"
            conflicts.append(
                ScheduleConflictItem(
                    conflict_type="LAB_HOLIDAY",
                    severity=severity,
                    message=f"Date coincides with laboratory holiday: '{holiday.holiday_name}' (Half-day: {holiday.is_half_day}).",
                )
            )

        # 3. Check Equipment Conflicts & Calibration Restrictions
        if payload.equipment_id:
            eq_stmt = select(Instrument).where(
                Instrument.id == payload.equipment_id,
                Instrument.tenant_id == tenant_id,
            )
            instrument = (await db.execute(eq_stmt)).scalars().first()
            if not instrument:
                conflicts.append(
                    ScheduleConflictItem(
                        conflict_type="EQUIPMENT_NOT_FOUND",
                        severity="BLOCKING",
                        message=f"Assigned equipment '{payload.equipment_id}' not found.",
                        conflicting_entity_id=payload.equipment_id,
                    )
                )
            else:
                # Operational status check
                if not instrument.is_active or instrument.status != "ACTIVE":
                    conflicts.append(
                        ScheduleConflictItem(
                            conflict_type="EQUIPMENT_INACTIVE",
                            severity="BLOCKING",
                            message=f"Equipment '{instrument.name}' ({instrument.instrument_id}) status is '{instrument.status}'. Cannot schedule.",
                            conflicting_entity_id=instrument.id,
                            conflicting_entity_name=instrument.name,
                        )
                    )

                # Calibration expiration restriction
                if (
                    instrument.current_calibration_due
                    and payload.scheduled_date > instrument.current_calibration_due
                ):
                    conflicts.append(
                        ScheduleConflictItem(
                            conflict_type="CALIBRATION_RESTRICTION",
                            severity="BLOCKING",
                            message=(
                                f"Calibration expired on {instrument.current_calibration_due} for "
                                f"'{instrument.name}' ({instrument.instrument_id}). Testing restricted under QA standards."
                            ),
                            conflicting_entity_id=instrument.id,
                            conflicting_entity_name=instrument.name,
                        )
                    )

                # Equipment Overlap check
                res_stmt = select(EquipmentReservation).where(
                    EquipmentReservation.tenant_id == tenant_id,
                    EquipmentReservation.instrument_id == payload.equipment_id,
                    EquipmentReservation.reservation_date == payload.scheduled_date,
                    EquipmentReservation.status == "ACTIVE",
                    EquipmentReservation.start_time < payload.end_time,
                    EquipmentReservation.end_time > payload.start_time,
                )
                if exclude_schedule_id:
                    res_stmt = res_stmt.where(
                        EquipmentReservation.test_schedule_id != exclude_schedule_id
                    )

                overlapping_res = (await db.execute(res_stmt)).scalars().first()
                if overlapping_res:
                    conflicts.append(
                        ScheduleConflictItem(
                            conflict_type="EQUIPMENT_OVERLAP",
                            severity="BLOCKING",
                            message=(
                                f"Equipment '{instrument.name}' is already reserved on {payload.scheduled_date} "
                                f"from {overlapping_res.start_time} to {overlapping_res.end_time}."
                            ),
                            conflicting_entity_id=instrument.id,
                            conflicting_entity_name=instrument.name,
                        )
                    )

        # 4. Check Technician Conflicts & Unavailability
        if payload.technician_id:
            tech_stmt = select(User).where(User.id == payload.technician_id)
            tech = (await db.execute(tech_stmt)).scalars().first()
            if not tech or not tech.is_active:
                conflicts.append(
                    ScheduleConflictItem(
                        conflict_type="TECHNICIAN_INACTIVE",
                        severity="BLOCKING",
                        message="Assigned technician is inactive or not found.",
                        conflicting_entity_id=payload.technician_id,
                    )
                )
            else:
                tech_name = (
                    f"{tech.first_name} {tech.last_name}".strip()
                    if hasattr(tech, "first_name") and tech.first_name
                    else tech.email
                )

                # Check Unavailability / Leave
                start_dt = datetime.combine(payload.scheduled_date, time(0, 0))
                end_dt = datetime.combine(payload.scheduled_date, time(23, 59, 59))
                unavail_stmt = select(TechnicianUnavailability).where(
                    TechnicianUnavailability.tenant_id == tenant_id,
                    TechnicianUnavailability.user_id == payload.technician_id,
                    TechnicianUnavailability.start_time <= end_dt,
                    TechnicianUnavailability.end_time >= start_dt,
                )
                unavail = (await db.execute(unavail_stmt)).scalars().first()
                if unavail:
                    conflicts.append(
                        ScheduleConflictItem(
                            conflict_type="TECHNICIAN_UNAVAILABLE",
                            severity="BLOCKING",
                            message=(
                                f"Technician '{tech_name}' is unavailable on {payload.scheduled_date} "
                                f"({unavail.unavailability_type}: {unavail.reason or 'Scheduled leave'})."
                            ),
                            conflicting_entity_id=tech.id,
                            conflicting_entity_name=tech_name,
                        )
                    )

                # Check Assignment Overlap
                assign_stmt = (
                    select(TestAssignment, TestSchedule.start_time, TestSchedule.end_time)
                    .join(TestSchedule, TestAssignment.test_schedule_id == TestSchedule.id)
                    .where(
                        TestAssignment.tenant_id == tenant_id,
                        TestAssignment.technician_id == payload.technician_id,
                        TestSchedule.scheduled_date == payload.scheduled_date,
                        TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
                        TestSchedule.start_time < payload.end_time,
                        TestSchedule.end_time > payload.start_time,
                    )
                )
                if exclude_schedule_id:
                    assign_stmt = assign_stmt.where(
                        TestAssignment.test_schedule_id != exclude_schedule_id
                    )

                overlapping_assign = (await db.execute(assign_stmt)).first()
                if overlapping_assign:
                    conflicts.append(
                        ScheduleConflictItem(
                            conflict_type="TECHNICIAN_OVERLAP",
                            severity="BLOCKING",
                            message=(
                                f"Technician '{tech_name}' has an overlapping assignment on {payload.scheduled_date} "
                                f"between {overlapping_assign[1]} and {overlapping_assign[2]}."
                            ),
                            conflicting_entity_id=tech.id,
                            conflicting_entity_name=tech_name,
                        )
                    )

                # Competency check if enforced
                if (
                    sched_settings
                    and sched_settings.enforce_technician_competencies
                    and payload.test_record_id
                ):
                    # Get test record and master test
                    rec_stmt = select(TestRecord.lab_test_id).where(
                        TestRecord.id == payload.test_record_id,
                        TestRecord.tenant_id == tenant_id,
                    )
                    lab_test_id = (await db.execute(rec_stmt)).scalar()
                    if lab_test_id:
                        mt_stmt = (
                            select(MasterTest)
                            .join(
                                LaboratoryEnabledTest,
                                LaboratoryEnabledTest.master_test_id == MasterTest.id,
                            )
                            .where(LaboratoryEnabledTest.id == lab_test_id)
                        )
                        master_test = (await db.execute(mt_stmt)).scalars().first()
                        if master_test:
                            comp_stmt = select(TechnicianCompetency).where(
                                TechnicianCompetency.tenant_id == tenant_id,
                                TechnicianCompetency.user_id == payload.technician_id,
                                TechnicianCompetency.master_test_id == master_test.id,
                                TechnicianCompetency.is_active.is_(True),
                                or_(
                                    TechnicianCompetency.expiry_date.is_(None),
                                    TechnicianCompetency.expiry_date >= payload.scheduled_date,
                                ),
                            )
                            competency = (await db.execute(comp_stmt)).scalars().first()
                            if not competency:
                                conflicts.append(
                                    ScheduleConflictItem(
                                        conflict_type="COMPETENCY_MISSING",
                                        severity="BLOCKING",
                                        message=(
                                            f"Technician '{tech_name}' is not authorized/competent for "
                                            f"'{master_test.name}'."
                                        ),
                                        conflicting_entity_id=tech.id,
                                        conflicting_entity_name=tech_name,
                                    )
                                )

        has_conflicts = len(conflicts) > 0
        has_blocking = any(c.severity == "BLOCKING" for c in conflicts)
        return ScheduleConflictCheckResponse(
            has_conflicts=has_conflicts,
            has_blocking_conflicts=has_blocking,
            conflicts=conflicts,
        )

    # =========================================================================
    # Slot Creation & Booking
    # =========================================================================

    @classmethod
    async def create_schedule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: TestScheduleCreateRequest,
        user_id: uuid.UUID,
    ) -> TestScheduleResponse:
        """Schedules a confirmed TestRecord, registering equipment and technician reservations."""
        await set_tenant_context(db, tenant_id)

        # 1. Load Test Record
        rec_stmt = select(TestRecord).where(
            TestRecord.id == payload.test_record_id, TestRecord.tenant_id == tenant_id
        )
        test_rec = (await db.execute(rec_stmt)).scalars().first()
        if not test_rec:
            raise NotFoundError(f"Test record '{payload.test_record_id}' not found.")

        # Check existing schedule
        exist_stmt = select(TestSchedule).where(
            TestSchedule.test_record_id == test_rec.id,
            TestSchedule.tenant_id == tenant_id,
        )
        existing = (await db.execute(exist_stmt)).scalars().first()
        if existing and existing.status != "CANCELLED":
            raise ConflictError(
                f"Test record '{test_rec.test_id_number}' is already scheduled (Status: {existing.status}). "
                "Use the reschedule endpoint to update the slot."
            )

        # 2. Validate workflow transition for TestRecord
        await cls._validate_workflow_transition(
            db, tenant_id, "TEST_RECORD", test_rec.status, "SCHEDULED"
        )

        # 3. Check for conflicts
        conflict_req = ScheduleConflictCheckRequest(
            test_record_id=payload.test_record_id,
            scheduled_date=payload.scheduled_date,
            start_time=payload.start_time,
            end_time=payload.end_time,
            technician_id=payload.technician_id,
            equipment_id=payload.equipment_id,
            section_id=payload.section_id or test_rec.section_id,
        )
        conflict_result = await cls.check_conflicts(db, tenant_id, conflict_req)

        if conflict_result.has_blocking_conflicts and not payload.override_conflicts:
            reasons = "; ".join(
                [c.message for c in conflict_result.conflicts if c.severity == "BLOCKING"]
            )
            raise ConflictError(f"Cannot schedule test due to blocking conflicts: {reasons}")

        # Compute duration
        duration = payload.expected_duration_minutes
        if not duration:
            try:
                s_h, s_m = map(int, payload.start_time.split(":"))
                e_h, e_m = map(int, payload.end_time.split(":"))
                duration = max(15, (e_h * 60 + e_m) - (s_h * 60 + s_m))
            except Exception:
                duration = 60

        target_section_id = payload.section_id or test_rec.section_id
        target_priority = payload.priority or test_rec.priority or "NORMAL"
        planned_completion = payload.planned_completion_date or payload.scheduled_date

        initial_sched_status = await cls._get_initial_workflow_state(db, tenant_id, "TEST_SCHEDULE")

        # 4. Create TestSchedule
        schedule = TestSchedule(
            tenant_id=tenant_id,
            test_record_id=test_rec.id,
            section_id=target_section_id,
            scheduled_date=payload.scheduled_date,
            start_time=payload.start_time,
            end_time=payload.end_time,
            expected_duration_minutes=duration,
            priority=target_priority,
            status=initial_sched_status,
            requested_completion_date=payload.requested_completion_date,
            planned_completion_date=planned_completion,
            assigned_technician_id=payload.technician_id,
            assigned_reviewer_id=payload.reviewer_id,
            assigned_equipment_id=payload.equipment_id,
            schedule_remarks=payload.schedule_remarks,
            is_active=True,
        )
        db.add(schedule)
        await db.flush()

        # 5. Create Equipment Reservation
        if payload.equipment_id:
            res = EquipmentReservation(
                tenant_id=tenant_id,
                instrument_id=payload.equipment_id,
                test_schedule_id=schedule.id,
                reservation_date=payload.scheduled_date,
                start_time=payload.start_time,
                end_time=payload.end_time,
                status="ACTIVE",
            )
            db.add(res)

        # 6. Create Technician Assignment
        if payload.technician_id:
            assign = TestAssignment(
                tenant_id=tenant_id,
                test_record_id=test_rec.id,
                test_schedule_id=schedule.id,
                technician_id=payload.technician_id,
                section_id=target_section_id,
                assigned_by_user_id=user_id,
                status="ASSIGNED",
                instructions=payload.schedule_remarks,
            )
            db.add(assign)

        # 7. Create Schedule History Entry
        history_entry = TestScheduleHistory(
            tenant_id=tenant_id,
            test_schedule_id=schedule.id,
            test_record_id=test_rec.id,
            change_type="INITIAL_SCHEDULE",
            new_scheduled_date=payload.scheduled_date,
            new_start_time=payload.start_time,
            new_completion_date=planned_completion,
            changed_by_user_id=user_id,
            remarks=payload.schedule_remarks,
        )
        db.add(history_entry)

        # 8. Update Test Record Status
        test_rec.status = "SCHEDULED"
        db.add(
            TestStatusHistory(
                tenant_id=tenant_id,
                test_record_id=test_rec.id,
                from_status="CREATED",
                to_status="SCHEDULED",
                changed_by_user_id=user_id,
                reason=f"Scheduled for {payload.scheduled_date} {payload.start_time}-{payload.end_time}",
            )
        )

        # 9. Audit Log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_SCHEDULE",
                entity_id=schedule.id,
                action="CREATED",
                performed_by_user_id=user_id,
                after_state={
                    "test_record_id": str(test_rec.id),
                    "test_id_number": test_rec.test_id_number,
                    "scheduled_date": payload.scheduled_date.isoformat(),
                    "start_time": payload.start_time,
                    "end_time": payload.end_time,
                    "technician_id": str(payload.technician_id) if payload.technician_id else None,
                    "equipment_id": str(payload.equipment_id) if payload.equipment_id else None,
                },
            )
        )

        await db.commit()
        return await cls.get_schedule(db, tenant_id, schedule.id)

    # =========================================================================
    # Rescheduling
    # =========================================================================

    @classmethod
    async def reschedule_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        schedule_id: uuid.UUID,
        payload: TestScheduleRescheduleRequest,
        user_id: uuid.UUID,
    ) -> TestScheduleResponse:
        """Reschedules an existing test slot with mandatory ReasonCatalogue audit enforcement."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch Schedule
        sched_stmt = (
            select(TestSchedule)
            .where(TestSchedule.id == schedule_id, TestSchedule.tenant_id == tenant_id)
            .options(
                selectinload(TestSchedule.test_record),
                selectinload(TestSchedule.history_entries),
            )
        )
        schedule = (await db.execute(sched_stmt)).scalars().first()
        if not schedule:
            raise NotFoundError(f"Schedule '{schedule_id}' not found.")

        # Check schedule status
        if schedule.status in ("COMPLETED", "CANCELLED"):
            raise ConflictError(f"Cannot reschedule test in terminal '{schedule.status}' status.")

        # 2. Validate Reason Catalogue Reference
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            or_(ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)),
            ReasonCatalogue.is_active.is_(True),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise ValidationError(
                f"Invalid or inactive rescheduling reason ID: '{payload.reason_id}'."
            )

        # 3. Check Conflicts for New Slot
        target_tech_id = (
            payload.technician_id
            if payload.technician_id is not None
            else schedule.assigned_technician_id
        )
        target_eq_id = (
            payload.equipment_id
            if payload.equipment_id is not None
            else schedule.assigned_equipment_id
        )

        conflict_req = ScheduleConflictCheckRequest(
            test_record_id=schedule.test_record_id,
            scheduled_date=payload.new_scheduled_date,
            start_time=payload.new_start_time,
            end_time=payload.new_end_time,
            technician_id=target_tech_id,
            equipment_id=target_eq_id,
            section_id=schedule.section_id,
        )
        conflicts = await cls.check_conflicts(
            db, tenant_id, conflict_req, exclude_schedule_id=schedule.id
        )
        if conflicts.has_blocking_conflicts and not payload.override_conflicts:
            reasons = "; ".join(
                [c.message for c in conflicts.conflicts if c.severity == "BLOCKING"]
            )
            raise ConflictError(f"Rescheduling blocked by conflicts: {reasons}")

        # Capture previous parameters
        prev_date = schedule.scheduled_date
        prev_start = schedule.start_time
        prev_end = schedule.end_time
        prev_tech = schedule.assigned_technician_id
        prev_eq = schedule.assigned_equipment_id

        # 4. Update TestSchedule
        schedule.scheduled_date = payload.new_scheduled_date
        schedule.start_time = payload.new_start_time
        schedule.end_time = payload.new_end_time
        schedule.assigned_technician_id = target_tech_id
        schedule.assigned_equipment_id = target_eq_id
        if payload.reviewer_id is not None:
            schedule.assigned_reviewer_id = payload.reviewer_id
        if payload.planned_completion_date:
            schedule.planned_completion_date = payload.planned_completion_date
        schedule.status = "RESCHEDULED"

        # 5. Update / Recreate Equipment Reservation
        # Cancel previous reservation
        prev_res_stmt = select(EquipmentReservation).where(
            EquipmentReservation.test_schedule_id == schedule.id,
            EquipmentReservation.status == "ACTIVE",
        )
        for prev_res in (await db.execute(prev_res_stmt)).scalars().all():
            prev_res.status = "CANCELLED"

        if target_eq_id:
            new_res = EquipmentReservation(
                tenant_id=tenant_id,
                instrument_id=target_eq_id,
                test_schedule_id=schedule.id,
                reservation_date=payload.new_scheduled_date,
                start_time=payload.new_start_time,
                end_time=payload.new_end_time,
                status="ACTIVE",
            )
            db.add(new_res)

        # 6. Update / Recreate Technician Assignment
        prev_assign_stmt = select(TestAssignment).where(
            TestAssignment.test_schedule_id == schedule.id,
            TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
        )
        for prev_assign in (await db.execute(prev_assign_stmt)).scalars().all():
            prev_assign.status = "REASSIGNED"

        if target_tech_id:
            new_assign = TestAssignment(
                tenant_id=tenant_id,
                test_record_id=schedule.test_record_id,
                test_schedule_id=schedule.id,
                technician_id=target_tech_id,
                section_id=schedule.section_id,
                assigned_by_user_id=user_id,
                status="ASSIGNED",
                instructions=payload.remarks,
            )
            db.add(new_assign)

        # 7. Create History Entry
        history_entry = TestScheduleHistory(
            tenant_id=tenant_id,
            test_schedule_id=schedule.id,
            test_record_id=schedule.test_record_id,
            change_type="RESCHEDULE",
            previous_scheduled_date=prev_date,
            previous_start_time=prev_start,
            previous_completion_date=schedule.planned_completion_date,
            new_scheduled_date=payload.new_scheduled_date,
            new_start_time=payload.new_start_time,
            new_completion_date=payload.planned_completion_date or payload.new_scheduled_date,
            reschedule_reason_id=payload.reason_id,
            remarks=payload.remarks,
            changed_by_user_id=user_id,
        )
        db.add(history_entry)

        # 8. Update Test Record Status
        if schedule.test_record:
            schedule.test_record.status = "SCHEDULED"
            db.add(
                TestStatusHistory(
                    tenant_id=tenant_id,
                    test_record_id=schedule.test_record_id,
                    from_status="SCHEDULED",
                    to_status="SCHEDULED",
                    changed_by_user_id=user_id,
                    reason=f"Rescheduled to {payload.new_scheduled_date} {payload.new_start_time}-{payload.new_end_time}. Reason: {reason.title}",
                )
            )

        # 9. Audit Log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_SCHEDULE",
                entity_id=schedule.id,
                action="RESCHEDULED",
                performed_by_user_id=user_id,
                before_state={
                    "scheduled_date": prev_date.isoformat(),
                    "start_time": prev_start,
                    "end_time": prev_end,
                    "technician_id": str(prev_tech) if prev_tech else None,
                    "equipment_id": str(prev_eq) if prev_eq else None,
                },
                after_state={
                    "previous_date": prev_date.isoformat(),
                    "new_date": payload.new_scheduled_date.isoformat(),
                    "reason_id": str(payload.reason_id),
                    "reason_name": reason.title,
                    "remarks": payload.remarks,
                },
            )
        )

        await db.commit()
        return await cls.get_schedule(db, tenant_id, schedule.id)

    # =========================================================================
    # Cancellation
    # =========================================================================

    @classmethod
    async def cancel_schedule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        schedule_id: uuid.UUID,
        payload: TestScheduleCancelRequest,
        user_id: uuid.UUID,
    ) -> TestScheduleResponse:
        """Cancels a scheduled test slot with reason enforcement and resource release."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch Schedule
        sched_stmt = (
            select(TestSchedule)
            .where(TestSchedule.id == schedule_id, TestSchedule.tenant_id == tenant_id)
            .options(
                selectinload(TestSchedule.test_record),
                selectinload(TestSchedule.history_entries),
            )
        )
        schedule = (await db.execute(sched_stmt)).scalars().first()
        if not schedule:
            raise NotFoundError(f"Schedule '{schedule_id}' not found.")

        if schedule.status == "CANCELLED":
            raise ConflictError("Schedule is already cancelled.")

        if schedule.status == "COMPLETED":
            raise ConflictError("Cannot cancel completed schedule.")

        # 2. Validate Reason
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            or_(ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)),
            ReasonCatalogue.is_active.is_(True),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise ValidationError(
                f"Invalid or inactive cancellation reason ID: '{payload.reason_id}'."
            )

        # 3. Release Equipment Reservation
        res_stmt = select(EquipmentReservation).where(
            EquipmentReservation.test_schedule_id == schedule.id,
            EquipmentReservation.status == "ACTIVE",
        )
        for res in (await db.execute(res_stmt)).scalars().all():
            res.status = "CANCELLED"

        # 4. Release Technician Assignment
        assign_stmt = select(TestAssignment).where(
            TestAssignment.test_schedule_id == schedule.id,
            TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
        )
        for assign in (await db.execute(assign_stmt)).scalars().all():
            assign.status = "CANCELLED"

        # 5. Update Schedule Status
        schedule.status = "CANCELLED"
        schedule.is_active = False

        # 6. Add History Entry
        history_entry = TestScheduleHistory(
            tenant_id=tenant_id,
            test_schedule_id=schedule.id,
            test_record_id=schedule.test_record_id,
            change_type="CANCEL",
            previous_scheduled_date=schedule.scheduled_date,
            previous_start_time=schedule.start_time,
            new_scheduled_date=schedule.scheduled_date,
            new_start_time=schedule.start_time,
            reschedule_reason_id=payload.reason_id,
            remarks=payload.remarks,
            changed_by_user_id=user_id,
        )
        db.add(history_entry)

        # 7. Update TestRecord Status
        if schedule.test_record:
            schedule.test_record.status = "CANCELLED"
            db.add(
                TestStatusHistory(
                    tenant_id=tenant_id,
                    test_record_id=schedule.test_record_id,
                    from_status="SCHEDULED",
                    to_status="CANCELLED",
                    changed_by_user_id=user_id,
                    reason=f"Schedule cancelled: {reason.title} - {payload.remarks}",
                )
            )

        # 8. Audit Log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_SCHEDULE",
                entity_id=schedule.id,
                action="CANCELLED",
                performed_by_user_id=user_id,
                after_state={
                    "reason_id": str(payload.reason_id),
                    "reason_name": reason.title,
                    "remarks": payload.remarks,
                },
            )
        )

        await db.commit()
        return await cls.get_schedule(db, tenant_id, schedule.id)

    # =========================================================================
    # Queries & Views
    # =========================================================================

    @classmethod
    async def get_schedule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        schedule_id: uuid.UUID,
    ) -> TestScheduleResponse:
        """Retrieves single schedule item with joined relations."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestSchedule)
            .where(TestSchedule.id == schedule_id, TestSchedule.tenant_id == tenant_id)
            .options(
                selectinload(TestSchedule.test_record).selectinload(TestRecord.samples),
            )
        )
        schedule = (await db.execute(stmt)).scalars().first()
        if not schedule:
            raise NotFoundError(f"Schedule '{schedule_id}' not found.")

        return await cls._build_schedule_response(db, schedule)

    @classmethod
    async def list_schedules(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        status: str | None = None,
        priority: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> TestScheduleListResponse:
        """Lists and filters schedules with total count."""
        await set_tenant_context(db, tenant_id)

        query = select(TestSchedule).where(TestSchedule.tenant_id == tenant_id)
        if section_id:
            query = query.where(TestSchedule.section_id == section_id)
        if technician_id:
            query = query.where(TestSchedule.assigned_technician_id == technician_id)
        if date_from:
            query = query.where(TestSchedule.scheduled_date >= date_from)
        if date_to:
            query = query.where(TestSchedule.scheduled_date <= date_to)
        if status:
            query = query.where(TestSchedule.status == status)
        if priority:
            query = query.where(TestSchedule.priority == priority)

        # Count total
        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        # Fetch page
        query = (
            query.order_by(TestSchedule.scheduled_date.asc(), TestSchedule.start_time.asc())
            .limit(limit)
            .offset(offset)
            .options(
                selectinload(TestSchedule.test_record).selectinload(TestRecord.samples),
            )
        )
        schedules = (await db.execute(query)).scalars().all()

        items = [await cls._build_schedule_response(db, s) for s in schedules]
        return TestScheduleListResponse(items=items, total=total)

    @classmethod
    async def get_calendar_feed(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        date_from: date,
        date_to: date,
        section_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        equipment_id: uuid.UUID | None = None,
    ) -> CalendarFeedResponse:
        """Generates calendar feed formatted for calendar views (Daily, Weekly, Section-wise, Equipment-wise)."""
        await set_tenant_context(db, tenant_id)

        query = (
            select(TestSchedule)
            .where(
                TestSchedule.tenant_id == tenant_id,
                TestSchedule.scheduled_date >= date_from,
                TestSchedule.scheduled_date <= date_to,
                TestSchedule.is_active.is_(True),
            )
            .options(
                selectinload(TestSchedule.test_record),
            )
        )
        if section_id:
            query = query.where(TestSchedule.section_id == section_id)
        if technician_id:
            query = query.where(TestSchedule.assigned_technician_id == technician_id)
        if equipment_id:
            query = query.where(TestSchedule.assigned_equipment_id == equipment_id)

        schedules = (await db.execute(query)).scalars().all()

        # Gather priority color mappings
        p_stmt = select(PriorityDefinition).where(
            or_(PriorityDefinition.tenant_id == tenant_id, PriorityDefinition.tenant_id.is_(None))
        )
        priorities = (await db.execute(p_stmt)).scalars().all()
        color_map = {p.code: p.color_code for p in priorities}

        events: list[CalendarEventItem] = []
        for s in schedules:
            t_rec = s.test_record
            t_name = "Laboratory Test"
            if t_rec and t_rec.lab_test_id:
                mt_name_stmt = (
                    select(MasterTest.name)
                    .join(
                        LaboratoryEnabledTest, LaboratoryEnabledTest.master_test_id == MasterTest.id
                    )
                    .where(LaboratoryEnabledTest.id == t_rec.lab_test_id)
                )
                t_name = (await db.execute(mt_name_stmt)).scalar() or "Laboratory Test"

            # Section Name
            sec_name = "Testing Section"
            if s.section_id:
                sec_res = (
                    await db.execute(
                        select(LaboratorySection.name).where(LaboratorySection.id == s.section_id)
                    )
                ).scalar()
                if sec_res:
                    sec_name = sec_res

            # Technician Name
            tech_name = None
            if s.assigned_technician_id:
                tech_user = (
                    (await db.execute(select(User).where(User.id == s.assigned_technician_id)))
                    .scalars()
                    .first()
                )
                if tech_user:
                    tech_name = (
                        f"{tech_user.first_name} {tech_user.last_name}".strip()
                        if hasattr(tech_user, "first_name") and tech_user.first_name
                        else tech_user.email
                    )

            # Equipment Name
            eq_name = None
            if s.assigned_equipment_id:
                eq_name = (
                    await db.execute(
                        select(Instrument.name).where(Instrument.id == s.assigned_equipment_id)
                    )
                ).scalar()

            start_iso = f"{s.scheduled_date.isoformat()}T{s.start_time}:00"
            end_iso = f"{s.scheduled_date.isoformat()}T{s.end_time}:00"

            events.append(
                CalendarEventItem(
                    id=str(s.id),
                    schedule_id=s.id,
                    test_record_id=s.test_record_id,
                    title=f"{t_rec.test_id_number}: {t_name}",
                    test_id_number=t_rec.test_id_number if t_rec else "",
                    section_id=s.section_id,
                    section_name=sec_name,
                    start=start_iso,
                    end=end_iso,
                    date=s.scheduled_date.isoformat(),
                    status=s.status,
                    priority=s.priority,
                    priority_color=color_map.get(s.priority, "#2563EB"),
                    technician_id=s.assigned_technician_id,
                    technician_name=tech_name,
                    equipment_id=s.assigned_equipment_id,
                    equipment_name=eq_name,
                )
            )

        return CalendarFeedResponse(
            events=events,
            date_from=date_from,
            date_to=date_to,
            total_events=len(events),
        )

    # =========================================================================
    # Helpers
    # =========================================================================

    @classmethod
    async def _build_schedule_response(
        cls, db: AsyncSession, schedule: TestSchedule
    ) -> TestScheduleResponse:
        """Constructs detailed TestScheduleResponse with human-readable joined names."""
        test_rec = schedule.test_record
        test_name = None
        if test_rec and test_rec.lab_test_id:
            mt_name_stmt = (
                select(MasterTest.name)
                .join(LaboratoryEnabledTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                .where(LaboratoryEnabledTest.id == test_rec.lab_test_id)
            )
            test_name = (await db.execute(mt_name_stmt)).scalar()

        sample_number = None
        if test_rec and test_rec.samples:
            sample_number = ", ".join([str(s.specimen_sub_index) for s in test_rec.samples])

        # Section name
        section_name = None
        if schedule.section_id:
            section_name = (
                await db.execute(
                    select(LaboratorySection.name).where(
                        LaboratorySection.id == schedule.section_id
                    )
                )
            ).scalar()

        # Technician name
        technician_name = None
        if schedule.assigned_technician_id:
            tech = (
                (await db.execute(select(User).where(User.id == schedule.assigned_technician_id)))
                .scalars()
                .first()
            )
            if tech:
                technician_name = (
                    f"{tech.first_name} {tech.last_name}".strip()
                    if hasattr(tech, "first_name") and tech.first_name
                    else tech.email
                )

        # Reviewer name
        reviewer_name = None
        if schedule.assigned_reviewer_id:
            rev_user = (
                (await db.execute(select(User).where(User.id == schedule.assigned_reviewer_id)))
                .scalars()
                .first()
            )
            if rev_user:
                reviewer_name = (
                    f"{rev_user.first_name} {rev_user.last_name}".strip()
                    if hasattr(rev_user, "first_name") and rev_user.first_name
                    else rev_user.email
                )

        # Equipment name
        equipment_name = None
        if schedule.assigned_equipment_id:
            equipment_name = (
                await db.execute(
                    select(Instrument.name).where(Instrument.id == schedule.assigned_equipment_id)
                )
            ).scalar()

        return TestScheduleResponse(
            id=schedule.id,
            tenant_id=schedule.tenant_id,
            test_record_id=schedule.test_record_id,
            test_id_number=test_rec.test_id_number if test_rec else "",
            test_name=test_name,
            sample_number=sample_number,
            section_id=schedule.section_id,
            section_name=section_name,
            scheduled_date=schedule.scheduled_date,
            start_time=schedule.start_time,
            end_time=schedule.end_time,
            expected_duration_minutes=schedule.expected_duration_minutes,
            priority=schedule.priority,
            status=schedule.status,
            requested_completion_date=schedule.requested_completion_date,
            planned_completion_date=schedule.planned_completion_date,
            actual_completion_date=schedule.actual_completion_date,
            assigned_technician_id=schedule.assigned_technician_id,
            assigned_technician_name=technician_name,
            assigned_reviewer_id=schedule.assigned_reviewer_id,
            assigned_reviewer_name=reviewer_name,
            assigned_equipment_id=schedule.assigned_equipment_id,
            assigned_equipment_name=equipment_name,
            schedule_remarks=schedule.schedule_remarks,
            is_active=schedule.is_active,
            created_at=schedule.created_at,
            updated_at=schedule.updated_at,
        )

    @classmethod
    async def _get_initial_workflow_state(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str = "TEST_SCHEDULE",
    ) -> str:
        """Retrieves the configured initial state from database definitions."""
        stmt = (
            select(WorkflowStateDefinition)
            .where(
                WorkflowStateDefinition.workflow_code == workflow_code,
                or_(
                    WorkflowStateDefinition.tenant_id == tenant_id,
                    WorkflowStateDefinition.tenant_id.is_(None),
                ),
            )
            .order_by(WorkflowStateDefinition.display_order.asc())
            .limit(1)
        )
        res = (await db.execute(stmt)).scalars().first()
        return (
            res.state_code
            if res
            else ("SCHEDULED" if workflow_code == "TEST_SCHEDULE" else "CREATED")
        )

    @classmethod
    async def _validate_workflow_transition(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str,
        from_state: str,
        to_state: str,
    ) -> WorkflowTransition | None:
        """Validates that a transition between states is explicitly configured in DB."""
        stmt = select(WorkflowTransition).where(
            WorkflowTransition.workflow_code == workflow_code,
            WorkflowTransition.from_state_code == from_state,
            WorkflowTransition.to_state_code == to_state,
            or_(
                WorkflowTransition.tenant_id == tenant_id,
                WorkflowTransition.tenant_id.is_(None),
            ),
        )
        transition = (await db.execute(stmt)).scalars().first()
        if not transition:
            raise ValidationError(
                f"Invalid workflow transition from '{from_state}' to '{to_state}' for workflow '{workflow_code}'."
            )
        return transition
