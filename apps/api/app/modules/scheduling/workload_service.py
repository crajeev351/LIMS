"""Domain Service for Module 6 Part L6.5: Workload Calculation & Section Allocation.

Zero hardcoding:
- Workload thresholds (low/high bands) dynamically sourced from SchedulingSettings.
- Section mapping dynamically determined from test catalogue & UserSectionAssignment.
- Reasons validated against ReasonCatalogue.
- Audit history immutably persisted in SchedulingAuditLog.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.equipment.models import Instrument
from app.modules.scheduling.models import (
    LaboratoryHoliday,
    ReasonCatalogue,
    SchedulingAuditLog,
    SchedulingSettings,
    TechnicianAvailability,
    TechnicianCompetency,
    TechnicianUnavailability,
    TestAssignment,
    TestRecord,
    TestSchedule,
)
from app.modules.scheduling.workload_schemas import (
    ApplyRebalanceRequest,
    ApplyRebalanceResponse,
    ReassignTechnicianRequest,
    ReassignTechnicianResponse,
    RebalanceSuggestionItem,
    SectionDashboardMetricsResponse,
    TechnicianWorkloadItem,
    TechnicianWorkloadListResponse,
    WorkloadRebalanceResponse,
)
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserSectionAssignment,
    UserTenantMembership,
)

__test__ = False


class WorkloadService:
    """Service handling section KPIs, technician workload calculation, and rebalancing."""

    # =========================================================================
    # Technician Workload Calculation
    # =========================================================================

    @classmethod
    async def get_technician_workloads(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID | None = None,
        target_date: date | None = None,
    ) -> TechnicianWorkloadListResponse:
        """Calculates workload metrics and dynamic load bands for section or facility technicians."""
        await set_tenant_context(db, tenant_id)
        eval_date = target_date or date.today()

        # 1. Fetch dynamic settings
        settings_stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant_id)
        settings = (await db.execute(settings_stmt)).scalars().first()
        low_threshold = settings.workload_band_low_threshold if settings else 3
        high_threshold = settings.workload_band_high_threshold if settings else 7

        # 2. Query target technicians
        tech_query = (
            select(User, EmployeeProfile, LaboratorySection)
            .join(UserTenantMembership, User.id == UserTenantMembership.user_id)
            .outerjoin(EmployeeProfile, UserTenantMembership.id == EmployeeProfile.membership_id)
            .outerjoin(
                UserSectionAssignment,
                UserTenantMembership.id == UserSectionAssignment.membership_id,
            )
            .outerjoin(
                LaboratorySection,
                UserSectionAssignment.section_id == LaboratorySection.id,
            )
            .where(
                UserTenantMembership.tenant_id == tenant_id,
                UserTenantMembership.status == "ACTIVE",
                User.is_active.is_(True),
            )
        )
        if section_id:
            tech_query = tech_query.where(
                or_(
                    UserSectionAssignment.section_id == section_id,
                    User.id.in_(
                        select(TestSchedule.assigned_technician_id).where(
                            TestSchedule.tenant_id == tenant_id,
                            TestSchedule.section_id == section_id,
                            TestSchedule.scheduled_date == eval_date,
                            TestSchedule.assigned_technician_id.is_not(None),
                        )
                    ),
                )
            )

        results = (await db.execute(tech_query)).all()

        # Deduplicate technicians
        seen_techs: dict[
            uuid.UUID, tuple[User, EmployeeProfile | None, LaboratorySection | None]
        ] = {}
        for user, profile, sec in results:
            if user.id not in seen_techs:
                seen_techs[user.id] = (user, profile, sec)

        items: list[TechnicianWorkloadItem] = []
        for tech_id, (user, profile, sec) in seen_techs.items():
            name = profile.full_name.strip() if profile and profile.full_name else user.email

            # Query assigned schedules on eval_date
            sched_stmt = (
                select(TestSchedule)
                .where(
                    TestSchedule.tenant_id == tenant_id,
                    TestSchedule.assigned_technician_id == tech_id,
                    TestSchedule.scheduled_date == eval_date,
                    TestSchedule.status.notin_(["CANCELLED"]),
                )
                .options(selectinload(TestSchedule.test_record))
            )
            schedules = (await db.execute(sched_stmt)).scalars().all()

            assigned_count = len(schedules)
            total_minutes = sum(s.expected_duration_minutes for s in schedules)
            active_ids = [
                s.test_record.test_id_number
                for s in schedules
                if s.test_record and s.test_record.test_id_number
            ]

            # Dynamic workload band evaluation
            if assigned_count < low_threshold:
                workload_band = "LOW"
            elif assigned_count <= high_threshold:
                workload_band = "NORMAL"
            else:
                workload_band = "HIGH"

            # Check unavailability / leave on eval_date
            unavail_reasons: list[str] = []
            is_avail = True

            day_start = datetime.combine(eval_date, time.min, tzinfo=UTC)
            day_end = datetime.combine(eval_date, time.max, tzinfo=UTC)

            unavail_stmt = select(TechnicianUnavailability).where(
                TechnicianUnavailability.tenant_id == tenant_id,
                TechnicianUnavailability.user_id == tech_id,
                TechnicianUnavailability.start_time <= day_end,
                TechnicianUnavailability.end_time >= day_start,
            )
            unavails = (await db.execute(unavail_stmt)).scalars().all()
            for u in unavails:
                is_avail = False
                unavail_reasons.append(f"{u.unavailability_type}: {u.reason or 'Scheduled leave'}")

            # Check lab holiday
            hol_stmt = select(LaboratoryHoliday).where(
                LaboratoryHoliday.tenant_id == tenant_id,
                LaboratoryHoliday.holiday_date == eval_date,
            )
            holidays = (await db.execute(hol_stmt)).scalars().all()
            for h in holidays:
                is_avail = False
                unavail_reasons.append(f"Laboratory Holiday: {h.holiday_name}")

            # Sync / Update TechnicianAvailability cache row
            avail_cache_stmt = select(TechnicianAvailability).where(
                TechnicianAvailability.tenant_id == tenant_id,
                TechnicianAvailability.user_id == tech_id,
            )
            avail_cache = (await db.execute(avail_cache_stmt)).scalars().first()
            if avail_cache:
                avail_cache.current_active_assignments_count = assigned_count
                avail_cache.current_workload_band = workload_band
                avail_cache.is_available_for_dispatch = is_avail
            elif sec:
                new_cache = TechnicianAvailability(
                    tenant_id=tenant_id,
                    user_id=tech_id,
                    section_id=sec.id,
                    is_available_for_dispatch=is_avail,
                    current_active_assignments_count=assigned_count,
                    current_workload_band=workload_band,
                )
                db.add(new_cache)

            items.append(
                TechnicianWorkloadItem(
                    technician_id=tech_id,
                    technician_name=name,
                    technician_email=user.email,
                    section_id=sec.id if sec else None,
                    section_name=sec.name if sec else None,
                    assigned_tests_count=assigned_count,
                    total_estimated_minutes=total_minutes,
                    workload_band=workload_band,
                    is_available=is_avail,
                    unavailability_reasons=unavail_reasons,
                    active_test_ids=active_ids,
                )
            )

        overloaded_count = sum(1 for item in items if item.workload_band == "HIGH")
        return TechnicianWorkloadListResponse(
            target_date=eval_date,
            section_id=section_id,
            items=items,
            total_technicians=len(items),
            overloaded_count=overloaded_count,
        )

    # =========================================================================
    # Section Dashboard Metrics
    # =========================================================================

    @classmethod
    async def get_section_dashboard(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
        is_admin: bool = False,
        target_date: date | None = None,
    ) -> SectionDashboardMetricsResponse:
        """Computes comprehensive real-time dashboard metrics for a laboratory section."""
        await set_tenant_context(db, tenant_id)
        eval_date = target_date or date.today()

        # 1. Verify section existence
        sec = await db.get(LaboratorySection, section_id)
        if not sec or sec.tenant_id != tenant_id:
            raise NotFoundError(f"Laboratory section '{section_id}' not found.")

        # 2. Section Manager Authorization Check
        if user_id and not is_admin:
            admin_stmt = select(UserTenantMembership.is_initial_admin).where(
                UserTenantMembership.user_id == user_id,
                UserTenantMembership.tenant_id == tenant_id,
            )
            user_is_admin = (await db.execute(admin_stmt)).scalar() or False
            if not user_is_admin:
                auth_stmt = (
                    select(UserSectionAssignment)
                    .join(
                        UserTenantMembership,
                        UserSectionAssignment.membership_id == UserTenantMembership.id,
                    )
                    .where(
                        UserTenantMembership.user_id == user_id,
                        UserTenantMembership.tenant_id == tenant_id,
                        UserSectionAssignment.section_id == section_id,
                    )
                )
                has_access = (await db.execute(auth_stmt)).scalars().first()
                if not has_access:
                    raise ForbiddenError(f"User is not authorized to access section '{sec.name}'.")

        # 3. Scheduled Today
        sched_today_stmt = select(func.count(TestSchedule.id)).where(
            TestSchedule.tenant_id == tenant_id,
            TestSchedule.section_id == section_id,
            TestSchedule.scheduled_date == eval_date,
            TestSchedule.status != "CANCELLED",
        )
        sched_today_count = (await db.execute(sched_today_stmt)).scalar() or 0

        # 4. Pending Tests in Section (CREATED or SCHEDULED, not yet in progress)
        pending_stmt = select(func.count(TestRecord.id)).where(
            TestRecord.tenant_id == tenant_id,
            TestRecord.section_id == section_id,
            TestRecord.status.in_(["CREATED", "SCHEDULED"]),
        )
        pending_count = (await db.execute(pending_stmt)).scalar() or 0

        # 5. In-Progress Tests
        in_progress_stmt = select(func.count(TestRecord.id)).where(
            TestRecord.tenant_id == tenant_id,
            TestRecord.section_id == section_id,
            TestRecord.status == "IN_PROGRESS",
        )
        in_progress_count = (await db.execute(in_progress_stmt)).scalar() or 0

        # 6. Completed Tests
        completed_stmt = select(func.count(TestRecord.id)).where(
            TestRecord.tenant_id == tenant_id,
            TestRecord.section_id == section_id,
            TestRecord.status == "COMPLETED",
        )
        completed_count = (await db.execute(completed_stmt)).scalar() or 0

        # 7. Delayed Tests (planned completion date passed and not terminal)
        delayed_stmt = select(func.count(TestSchedule.id)).where(
            TestSchedule.tenant_id == tenant_id,
            TestSchedule.section_id == section_id,
            TestSchedule.planned_completion_date < eval_date,
            TestSchedule.status.notin_(["COMPLETED", "CANCELLED"]),
        )
        delayed_count = (await db.execute(delayed_stmt)).scalar() or 0

        # 8. On-Hold Tests
        on_hold_stmt = select(func.count(TestRecord.id)).where(
            TestRecord.tenant_id == tenant_id,
            TestRecord.section_id == section_id,
            TestRecord.status == "ON_HOLD",
        )
        on_hold_count = (await db.execute(on_hold_stmt)).scalar() or 0

        # 9. Available Technicians in Section
        tech_workloads = await cls.get_technician_workloads(
            db, tenant_id, section_id=section_id, target_date=eval_date
        )
        total_techs = tech_workloads.total_technicians
        available_techs = sum(1 for t in tech_workloads.items if t.is_available)

        # 10. Equipment Availability in Section
        eq_total_stmt = select(func.count(Instrument.id)).where(
            Instrument.tenant_id == tenant_id,
            Instrument.section_id == section_id,
            Instrument.is_active.is_(True),
        )
        eq_total = (await db.execute(eq_total_stmt)).scalar() or 0

        eq_avail_stmt = select(func.count(Instrument.id)).where(
            Instrument.tenant_id == tenant_id,
            Instrument.section_id == section_id,
            Instrument.is_active.is_(True),
            Instrument.status == "AVAILABLE",
            Instrument.current_calibration_due >= eval_date,
        )
        eq_avail = (await db.execute(eq_avail_stmt)).scalar() or 0

        # 11. Upcoming Schedules (next 7 days)
        upcoming_stmt = select(func.count(TestSchedule.id)).where(
            TestSchedule.tenant_id == tenant_id,
            TestSchedule.section_id == section_id,
            TestSchedule.scheduled_date > eval_date,
            TestSchedule.scheduled_date <= eval_date + timedelta(days=7),
            TestSchedule.status != "CANCELLED",
        )
        upcoming_count = (await db.execute(upcoming_stmt)).scalar() or 0

        return SectionDashboardMetricsResponse(
            section_id=sec.id,
            section_name=sec.name,
            target_date=eval_date,
            scheduled_today_count=sched_today_count,
            pending_tests_count=pending_count,
            in_progress_tests_count=in_progress_count,
            completed_tests_count=completed_count,
            delayed_tests_count=delayed_count,
            on_hold_tests_count=on_hold_count,
            available_technicians_count=available_techs,
            total_technicians_count=total_techs,
            equipment_total_count=eq_total,
            equipment_available_count=eq_avail,
            upcoming_schedules_count=upcoming_count,
        )

    # =========================================================================
    # Workload Rebalance Suggestions
    # =========================================================================

    @classmethod
    async def get_rebalance_suggestions(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
        is_admin: bool = False,
        target_date: date | None = None,
    ) -> WorkloadRebalanceResponse:
        """Identifies overloaded technicians and generates rebalance recommendations to available section peers."""
        await set_tenant_context(db, tenant_id)
        eval_date = target_date or date.today()

        sec = await db.get(LaboratorySection, section_id)
        if not sec or sec.tenant_id != tenant_id:
            raise NotFoundError(f"Laboratory section '{section_id}' not found.")

        # Section Manager Authorization Check
        if user_id and not is_admin:
            admin_stmt = select(UserTenantMembership.is_initial_admin).where(
                UserTenantMembership.user_id == user_id,
                UserTenantMembership.tenant_id == tenant_id,
            )
            user_is_admin = (await db.execute(admin_stmt)).scalar() or False
            if not user_is_admin:
                auth_stmt = (
                    select(UserSectionAssignment)
                    .join(
                        UserTenantMembership,
                        UserSectionAssignment.membership_id == UserTenantMembership.id,
                    )
                    .where(
                        UserTenantMembership.user_id == user_id,
                        UserTenantMembership.tenant_id == tenant_id,
                        UserSectionAssignment.section_id == section_id,
                    )
                )
                has_access = (await db.execute(auth_stmt)).scalars().first()
                if not has_access:
                    raise ForbiddenError(f"User is not authorized to access section '{sec.name}'.")

        # 1. Fetch settings for competency enforcement check
        settings_stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant_id)
        settings = (await db.execute(settings_stmt)).scalars().first()
        enforce_comp = settings.enforce_technician_competencies if settings else False

        # 2. Get technician workloads
        workloads = await cls.get_technician_workloads(
            db, tenant_id, section_id=section_id, target_date=eval_date
        )

        overloaded = [t for t in workloads.items if t.workload_band == "HIGH"]
        underloaded = [t for t in workloads.items if t.workload_band == "LOW" and t.is_available]

        suggestions: list[RebalanceSuggestionItem] = []
        if not overloaded or not underloaded:
            return WorkloadRebalanceResponse(
                section_id=sec.id,
                section_name=sec.name,
                target_date=eval_date,
                total_suggestions=0,
                suggestions=[],
            )

        # For each overloaded technician, check their movable test schedules
        for src in overloaded:
            sched_stmt = (
                select(TestSchedule)
                .where(
                    TestSchedule.tenant_id == tenant_id,
                    TestSchedule.assigned_technician_id == src.technician_id,
                    TestSchedule.scheduled_date == eval_date,
                    TestSchedule.status.in_(["SCHEDULED", "RESCHEDULED"]),
                )
                .options(selectinload(TestSchedule.test_record))
                .order_by(TestSchedule.start_time.asc())
            )
            schedules = (await db.execute(sched_stmt)).scalars().all()

            for cand in schedules:
                if not cand.test_record:
                    continue

                # Find candidate target technician without conflict
                for tgt in underloaded:
                    # Time conflict check
                    conflict_stmt = (
                        select(TestAssignment)
                        .join(TestSchedule, TestAssignment.test_schedule_id == TestSchedule.id)
                        .where(
                            TestAssignment.tenant_id == tenant_id,
                            TestAssignment.technician_id == tgt.technician_id,
                            TestSchedule.scheduled_date == eval_date,
                            TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
                            TestSchedule.start_time < cand.end_time,
                            TestSchedule.end_time > cand.start_time,
                        )
                    )
                    has_time_conflict = (await db.execute(conflict_stmt)).scalars().first()
                    if has_time_conflict:
                        continue

                    # Competency check if enforced
                    if enforce_comp:
                        # Get master test id
                        t_rec = cand.test_record
                        mt_id = None
                        if t_rec.lab_test_id:
                            mt_stmt = select(LaboratoryEnabledTest.master_test_id).where(
                                LaboratoryEnabledTest.id == t_rec.lab_test_id
                            )
                            mt_id = (await db.execute(mt_stmt)).scalar()

                        comp_stmt = select(TechnicianCompetency).where(
                            TechnicianCompetency.tenant_id == tenant_id,
                            TechnicianCompetency.user_id == tgt.technician_id,
                            TechnicianCompetency.is_active.is_(True),
                            or_(
                                TechnicianCompetency.master_test_id == mt_id,
                                TechnicianCompetency.master_test_id.is_(None),
                            ),
                        )
                        competent = (await db.execute(comp_stmt)).scalars().first()
                        if not competent:
                            continue

                    # Test name lookup
                    test_name = "Laboratory Test"
                    if cand.test_record.lab_test_id:
                        name_stmt = (
                            select(MasterTest.name)
                            .join(
                                LaboratoryEnabledTest,
                                LaboratoryEnabledTest.master_test_id == MasterTest.id,
                            )
                            .where(LaboratoryEnabledTest.id == cand.test_record.lab_test_id)
                        )
                        test_name = (await db.execute(name_stmt)).scalar() or test_name

                    suggestions.append(
                        RebalanceSuggestionItem(
                            source_technician_id=src.technician_id,
                            source_technician_name=src.technician_name,
                            source_workload_band=src.workload_band,
                            target_technician_id=tgt.technician_id,
                            target_technician_name=tgt.technician_name,
                            target_workload_band=tgt.workload_band,
                            test_schedule_id=cand.id,
                            test_record_id=cand.test_record_id,
                            test_id_number=cand.test_record.test_id_number,
                            test_name=test_name,
                            estimated_duration_minutes=cand.expected_duration_minutes,
                            scheduled_date=cand.scheduled_date,
                            start_time=cand.start_time,
                            end_time=cand.end_time,
                            recommendation_reason=(
                                f"Rebalance workload: source '{src.technician_name}' has "
                                f"{src.assigned_tests_count} assigned tests (HIGH load); "
                                f"target '{tgt.technician_name}' has {tgt.assigned_tests_count} tests (LOW load)."
                            ),
                        )
                    )
                    break

        return WorkloadRebalanceResponse(
            section_id=sec.id,
            section_name=sec.name,
            target_date=eval_date,
            total_suggestions=len(suggestions),
            suggestions=suggestions,
        )

    # =========================================================================
    # Technician Reassignment Execution
    # =========================================================================

    @classmethod
    async def reassign_technician(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: ReassignTechnicianRequest,
        user_id: uuid.UUID,
    ) -> ReassignTechnicianResponse:
        """Executes an authorized technician reassignment with reason audit trail."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch Schedule
        sched_stmt = (
            select(TestSchedule)
            .where(
                TestSchedule.id == payload.test_schedule_id,
                TestSchedule.tenant_id == tenant_id,
            )
            .options(selectinload(TestSchedule.test_record))
        )
        schedule = (await db.execute(sched_stmt)).scalars().first()
        if not schedule:
            raise NotFoundError(f"Schedule '{payload.test_schedule_id}' not found.")

        if schedule.status in ("COMPLETED", "CANCELLED"):
            raise ConflictError(
                f"Cannot reassign technician for test in terminal '{schedule.status}' status."
            )

        # 2. Validate Target Technician
        target_tech = await db.get(User, payload.new_technician_id)
        if not target_tech:
            raise NotFoundError(f"Technician '{payload.new_technician_id}' not found.")

        target_profile = (
            (
                await db.execute(
                    select(EmployeeProfile)
                    .join(
                        UserTenantMembership,
                        EmployeeProfile.membership_id == UserTenantMembership.id,
                    )
                    .where(
                        UserTenantMembership.user_id == payload.new_technician_id,
                        UserTenantMembership.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        target_name = (
            target_profile.full_name.strip()
            if target_profile and target_profile.full_name
            else target_tech.email
        )

        # 3. Validate Reason
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            or_(ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)),
            ReasonCatalogue.is_active.is_(True),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise ValidationError(
                f"Invalid or inactive reassignment reason ID: '{payload.reason_id}'."
            )

        # 4. Check Overlapping Conflicts for Target Technician
        conflict_stmt = (
            select(TestAssignment)
            .join(TestSchedule, TestAssignment.test_schedule_id == TestSchedule.id)
            .where(
                TestAssignment.tenant_id == tenant_id,
                TestAssignment.technician_id == payload.new_technician_id,
                TestSchedule.scheduled_date == schedule.scheduled_date,
                TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
                TestSchedule.start_time < schedule.end_time,
                TestSchedule.end_time > schedule.start_time,
                TestAssignment.test_schedule_id != schedule.id,
            )
        )
        conflict = (await db.execute(conflict_stmt)).scalars().first()
        if conflict:
            raise ConflictError(
                f"Technician '{target_name}' has an overlapping test assignment during slot {schedule.start_time}-{schedule.end_time}."
            )

        prev_tech_id = schedule.assigned_technician_id
        prev_name = None
        if prev_tech_id:
            p_user = await db.get(User, prev_tech_id)
            prev_name = p_user.email if p_user else None

        # 5. Update Schedule
        schedule.assigned_technician_id = payload.new_technician_id

        # 6. Update Previous Assignments to REASSIGNED
        prev_assign_stmt = select(TestAssignment).where(
            TestAssignment.test_schedule_id == schedule.id,
            TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
        )
        for prev_a in (await db.execute(prev_assign_stmt)).scalars().all():
            prev_a.status = "REASSIGNED"

        # 7. Create New Assignment
        now_dt = datetime.now(UTC)
        new_assign = TestAssignment(
            tenant_id=tenant_id,
            test_record_id=schedule.test_record_id,
            test_schedule_id=schedule.id,
            technician_id=payload.new_technician_id,
            section_id=schedule.section_id,
            assigned_by_user_id=user_id,
            assigned_at=now_dt,
            status="ASSIGNED",
            instructions=payload.remarks,
        )
        db.add(new_assign)

        # 8. Audit Log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_SCHEDULE",
                entity_id=schedule.id,
                action="REASSIGNED",
                performed_by_user_id=user_id,
                before_state={"technician_id": str(prev_tech_id) if prev_tech_id else None},
                after_state={
                    "technician_id": str(payload.new_technician_id),
                    "reason_id": str(payload.reason_id),
                    "reason_name": reason.title,
                    "remarks": payload.remarks,
                },
            )
        )

        await db.commit()

        test_id_str = schedule.test_record.test_id_number if schedule.test_record else "N/A"
        return ReassignTechnicianResponse(
            test_schedule_id=schedule.id,
            test_record_id=schedule.test_record_id,
            test_id_number=test_id_str,
            previous_technician_id=prev_tech_id,
            previous_technician_name=prev_name,
            new_technician_id=payload.new_technician_id,
            new_technician_name=target_name,
            reassigned_at=now_dt,
            remarks=payload.remarks,
        )

    # =========================================================================
    # Batch Workload Rebalance Application
    # =========================================================================

    @classmethod
    async def apply_rebalance(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        payload: ApplyRebalanceRequest,
        user_id: uuid.UUID,
    ) -> ApplyRebalanceResponse:
        """Applies batch rebalance suggestions across section technicians."""
        await set_tenant_context(db, tenant_id)

        # Find or create active REASSIGNMENT reason from catalogue
        default_reason_stmt = (
            select(ReasonCatalogue)
            .where(
                or_(ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)),
                ReasonCatalogue.category == "REASSIGNMENT",
                ReasonCatalogue.is_active.is_(True),
            )
            .order_by(ReasonCatalogue.created_at.asc())
        )
        default_reason = (await db.execute(default_reason_stmt)).scalars().first()

        reassigned_count = 0
        for item in payload.assignments:
            reason_id = item.reason_id or (default_reason.id if default_reason else None)
            if not reason_id:
                any_reason_stmt = select(ReasonCatalogue).where(
                    or_(
                        ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)
                    ),
                    ReasonCatalogue.is_active.is_(True),
                )
                any_reason = (await db.execute(any_reason_stmt)).scalars().first()
                if any_reason:
                    reason_id = any_reason.id

            if not reason_id:
                sys_reason = ReasonCatalogue(
                    tenant_id=tenant_id,
                    code="REBAL_AUTO",
                    title="Automated Workload Rebalance",
                    category="REASSIGNMENT",
                    is_active=True,
                    requires_explanation=False,
                )
                db.add(sys_reason)
                await db.flush()
                reason_id = sys_reason.id

            reassign_req = ReassignTechnicianRequest(
                test_schedule_id=item.test_schedule_id,
                new_technician_id=item.new_technician_id,
                reason_id=reason_id,
                remarks=item.remarks or "Automated Section Workload Rebalance",
            )
            await cls.reassign_technician(
                db=db,
                tenant_id=tenant_id,
                payload=reassign_req,
                user_id=user_id,
            )
            reassigned_count += 1

        return ApplyRebalanceResponse(
            reassigned_count=reassigned_count,
            message=f"Successfully rebalanced {reassigned_count} test assignments.",
        )
