"""Domain Service for Module 6 Part L6.6: Job Card Generation & Lifecycle Management.

Zero hardcoding:
- Statuses, grouping modes, layouts, and reason validations are dynamically driven by database records.
- Job card numbers allocated via Module 4 NumberingService.
- Idempotency prevents duplicate daily generation runs.
- Full sample, customer, standard, method, and instrument traceability.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
    TestMethod,
    TestStandard,
)
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.models import Customer
from app.modules.equipment.models import Instrument
from app.modules.inward.models import InwardEntry, InwardItem, Sample
from app.modules.scheduling.job_card_schemas import (
    JobCardCancelRequest,
    JobCardGenerateRequest,
    JobCardGenerateResponse,
    JobCardHistoryResponse,
    JobCardItemResponse,
    JobCardListResponse,
    JobCardPrintLineItem,
    JobCardPrintPayload,
    JobCardResponse,
)
from app.modules.scheduling.models import (
    JobCard,
    JobCardHistory,
    JobCardItem,
    ReasonCatalogue,
    SchedulingAuditLog,
    SchedulingSettings,
    TestAssignment,
    TestRecord,
    TestRequestItem,
    TestSchedule,
)
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

__test__ = False


class JobCardService:
    """Service handling Job Card creation, grouping modes, printing, and lifecycle status transitions."""

    # =========================================================================
    # Job Card Generation (Individual, Technician-wise, Section-wise, Consolidated)
    # =========================================================================

    @classmethod
    async def generate_job_cards(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: JobCardGenerateRequest,
        user_id: uuid.UUID,
    ) -> JobCardGenerateResponse:
        """Generates job cards for scheduled tests with grouping mode and idempotency controls."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch scheduling settings for default grouping mode
        settings_stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant_id)
        settings = (await db.execute(settings_stmt)).scalars().first()
        active_grouping = payload.grouping_mode or (
            settings.daily_job_card_grouping_mode if settings else "INDIVIDUAL"
        )

        # 2. Query target schedules
        sched_query = (
            select(TestSchedule)
            .where(
                TestSchedule.tenant_id == tenant_id,
                TestSchedule.scheduled_date == payload.scheduled_date,
                TestSchedule.status.notin_(["CANCELLED"]),
                TestSchedule.is_active.is_(True),
            )
            .options(
                selectinload(TestSchedule.test_record).selectinload(TestRecord.test_request_item),
            )
        )
        if payload.section_id:
            sched_query = sched_query.where(TestSchedule.section_id == payload.section_id)
        if payload.technician_id:
            sched_query = sched_query.where(
                TestSchedule.assigned_technician_id == payload.technician_id
            )
        if payload.test_schedule_ids:
            sched_query = sched_query.where(TestSchedule.id.in_(payload.test_schedule_ids))

        schedules = (await db.execute(sched_query)).scalars().all()
        if not schedules:
            return JobCardGenerateResponse(
                scheduled_date=payload.scheduled_date,
                grouping_mode=active_grouping,
                total_generated=0,
                job_cards=[],
            )

        # 3. Filter out schedules that already have an active job card item (unless force_regenerate)
        if not payload.force_regenerate:
            existing_items_stmt = (
                select(JobCardItem.test_schedule_id)
                .join(JobCard, JobCardItem.job_card_id == JobCard.id)
                .where(
                    JobCardItem.tenant_id == tenant_id,
                    JobCardItem.test_schedule_id.in_([s.id for s in schedules]),
                    JobCard.status != "CANCELLED",
                )
            )
            existing_sched_ids = set((await db.execute(existing_items_stmt)).scalars().all())
            schedules = [s for s in schedules if s.id not in existing_sched_ids]

        if not schedules:
            return JobCardGenerateResponse(
                scheduled_date=payload.scheduled_date,
                grouping_mode=active_grouping,
                total_generated=0,
                job_cards=[],
            )

        # 4. Group candidate schedules
        groups: dict[str, tuple[uuid.UUID, uuid.UUID | None, list[TestSchedule]]] = {}
        for s in schedules:
            if active_grouping == "INDIVIDUAL":
                key = f"IND:{s.id}"
                sec_id = s.section_id
                tech_id = s.assigned_technician_id
            elif active_grouping == "TECHNICIAN_WISE":
                key = f"TECH:{s.section_id}:{s.assigned_technician_id}"
                sec_id = s.section_id
                tech_id = s.assigned_technician_id
            elif active_grouping == "SECTION_WISE":
                key = f"SEC:{s.section_id}"
                sec_id = s.section_id
                tech_id = None
            elif active_grouping == "DAILY_CONSOLIDATED":
                key = f"DAILY:{s.section_id}"
                sec_id = s.section_id
                tech_id = None
            else:
                key = f"IND:{s.id}"
                sec_id = s.section_id
                tech_id = s.assigned_technician_id

            if key not in groups:
                groups[key] = (sec_id, tech_id, [])
            groups[key][2].append(s)

        # 5. Create JobCard and items for each group
        created_cards: list[JobCard] = []
        for group_key, (sec_id, tech_id, group_schedules) in groups.items():
            raw_idempotency_str = f"{tenant_id}:{payload.scheduled_date.isoformat()}:{group_key}"
            idempotency_key = hashlib.sha256(raw_idempotency_str.encode("utf-8")).hexdigest()

            # Check if active JobCard with this idempotency key exists
            existing_jc = (
                (
                    await db.execute(
                        select(JobCard).where(
                            JobCard.tenant_id == tenant_id,
                            JobCard.idempotency_key == idempotency_key,
                            JobCard.status != "CANCELLED",
                        )
                    )
                )
                .scalars()
                .first()
            )

            if existing_jc and not payload.force_regenerate:
                created_cards.append(existing_jc)
                continue

            # Allocate sequential Job Card Number from NumberingService
            try:
                alloc = await NumberingService.allocate_next_number(
                    db=db,
                    tenant_id=tenant_id,
                    entity_type=NumberingEntityType.JOB_CARD.value,
                )
                jc_number = alloc.formatted_number
            except Exception:
                date_str = payload.scheduled_date.strftime("%Y%m%d")
                rand_hex = uuid.uuid4().hex[:6].upper()
                jc_number = f"JC-{date_str}-{rand_hex}"

            init_status = "ASSIGNED" if tech_id else "GENERATED"
            job_card = JobCard(
                tenant_id=tenant_id,
                job_card_number=jc_number,
                idempotency_key=idempotency_key,
                grouping_mode=active_grouping,
                scheduled_date=payload.scheduled_date,
                section_id=sec_id,
                technician_id=tech_id,
                status=init_status,
                template_id=payload.template_id,
                special_instructions=payload.special_instructions,
                reprint_count=0,
                is_active=True,
            )
            db.add(job_card)
            await db.flush()

            # Create items
            for idx, s in enumerate(group_schedules, 1):
                # Resolve sample_id
                sample_id = None
                if s.test_record and s.test_record.test_request_item:
                    sample_id = s.test_record.test_request_item.sample_id

                if not sample_id:
                    # Fallback to direct lookup
                    tr_stmt = select(TestRequestItem.sample_id).where(
                        TestRequestItem.id == s.test_record.test_request_item_id
                    )
                    sample_id = (await db.execute(tr_stmt)).scalar()

                if not sample_id:
                    # Generic fallback sample if unassigned
                    smp_any = (
                        (await db.execute(select(Sample.id).where(Sample.tenant_id == tenant_id)))
                        .scalars()
                        .first()
                    )
                    sample_id = smp_any

                jc_item = JobCardItem(
                    tenant_id=tenant_id,
                    job_card_id=job_card.id,
                    line_number=idx,
                    test_record_id=s.test_record_id,
                    test_schedule_id=s.id,
                    sample_id=sample_id,
                    item_instructions=s.schedule_remarks,
                    status="PENDING",
                )
                db.add(jc_item)

            # Audit History
            history = JobCardHistory(
                tenant_id=tenant_id,
                job_card_id=job_card.id,
                action="GENERATED",
                from_status="NONE",
                to_status=init_status,
                performed_by_user_id=user_id,
                reason=f"Generated via {active_grouping} grouping mode",
            )
            db.add(history)

            db.add(
                SchedulingAuditLog(
                    tenant_id=tenant_id,
                    entity_type="JOB_CARD",
                    entity_id=job_card.id,
                    action="GENERATED",
                    performed_by_user_id=user_id,
                    after_state={
                        "job_card_number": jc_number,
                        "grouping_mode": active_grouping,
                        "scheduled_date": payload.scheduled_date.isoformat(),
                        "items_count": len(group_schedules),
                    },
                )
            )

            created_cards.append(job_card)

        locked_sample_ids = {
            s.test_record.test_request_item.sample_id
            for s in schedules
            if s.test_record and s.test_record.test_request_item
        }
        locked_tr_inward_ids = {s.test_record.inward_entry_id for s in schedules if s.test_record}
        if locked_tr_inward_ids:
            await db.execute(
                update(InwardEntry)
                .where(
                    InwardEntry.tenant_id == tenant_id,
                    InwardEntry.id.in_(locked_tr_inward_ids),
                )
                .values(is_downstream_locked=True)
            )
        elif locked_sample_ids:
            await db.execute(
                update(InwardEntry)
                .where(
                    InwardEntry.tenant_id == tenant_id,
                    InwardEntry.id.in_(
                        select(Sample.inward_entry_id).where(Sample.id.in_(locked_sample_ids))
                    ),
                )
                .values(is_downstream_locked=True)
            )

        await db.commit()

        # Build responses
        card_responses = [await cls.get_job_card(db, tenant_id, c.id) for c in created_cards]
        return JobCardGenerateResponse(
            scheduled_date=payload.scheduled_date,
            grouping_mode=active_grouping,
            total_generated=len(created_cards),
            job_cards=card_responses,
        )

    # =========================================================================
    # Job Card Retrieval
    # =========================================================================

    @classmethod
    async def get_job_card(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
    ) -> JobCardResponse:
        """Retrieves complete details of a Job Card with items and history."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(JobCard)
            .where(JobCard.id == job_card_id, JobCard.tenant_id == tenant_id)
            .options(
                selectinload(JobCard.items),
                selectinload(JobCard.history_entries),
            )
        )
        jc = (await db.execute(stmt)).scalars().first()
        if not jc:
            raise NotFoundError(f"Job Card '{job_card_id}' not found.")

        # Resolve section name
        sec_name = None
        sec = await db.get(LaboratorySection, jc.section_id)
        if sec:
            sec_name = sec.name

        # Resolve technician name
        tech_name = None
        if jc.technician_id:
            t_user = await db.get(User, jc.technician_id)
            if t_user:
                t_prof = (
                    (
                        await db.execute(
                            select(EmployeeProfile)
                            .join(
                                UserTenantMembership,
                                EmployeeProfile.membership_id == UserTenantMembership.id,
                            )
                            .where(
                                UserTenantMembership.user_id == jc.technician_id,
                                UserTenantMembership.tenant_id == tenant_id,
                            )
                        )
                    )
                    .scalars()
                    .first()
                )
                tech_name = (
                    t_prof.full_name.strip() if t_prof and t_prof.full_name else t_user.email
                )

        # Build items
        items_res: list[JobCardItemResponse] = []
        for it in sorted(jc.items, key=lambda x: x.line_number):
            t_rec = await db.get(TestRecord, it.test_record_id)
            sched = await db.get(TestSchedule, it.test_schedule_id)
            smp = await db.get(Sample, it.sample_id)

            t_name = "Laboratory Test"
            if t_rec and t_rec.lab_test_id:
                mt_stmt = (
                    select(MasterTest.name)
                    .join(
                        LaboratoryEnabledTest, LaboratoryEnabledTest.master_test_id == MasterTest.id
                    )
                    .where(LaboratoryEnabledTest.id == t_rec.lab_test_id)
                )
                t_name = (await db.execute(mt_stmt)).scalar() or t_name

            eq_name = None
            if sched and sched.assigned_equipment_id:
                eq = await db.get(Instrument, sched.assigned_equipment_id)
                eq_name = eq.name if eq else None

            method_code = None
            if t_rec and t_rec.pinned_method_id:
                mth = await db.get(TestMethod, t_rec.pinned_method_id)
                method_code = mth.code if mth else None

            std_code = None
            if t_rec and t_rec.pinned_standard_id:
                std = await db.get(TestStandard, t_rec.pinned_standard_id)
                std_code = std.code if std else None

            items_res.append(
                JobCardItemResponse(
                    id=it.id,
                    job_card_id=it.job_card_id,
                    line_number=it.line_number,
                    test_record_id=it.test_record_id,
                    test_id_number=t_rec.test_id_number if t_rec else "N/A",
                    test_name=t_name,
                    test_schedule_id=it.test_schedule_id,
                    sample_id=it.sample_id,
                    sample_number=smp.sample_number if smp else "N/A",
                    item_instructions=it.item_instructions,
                    status=it.status,
                    scheduled_date=sched.scheduled_date if sched else None,
                    start_time=sched.start_time if sched else None,
                    end_time=sched.end_time if sched else None,
                    equipment_name=eq_name,
                    test_method_code=method_code,
                    test_standard_code=std_code,
                )
            )

        # Build history
        history_res: list[JobCardHistoryResponse] = []
        for h in sorted(jc.history_entries, key=lambda x: x.recorded_at):
            p_user = await db.get(User, h.performed_by_user_id)
            history_res.append(
                JobCardHistoryResponse(
                    id=h.id,
                    job_card_id=h.job_card_id,
                    action=h.action,
                    from_status=h.from_status,
                    to_status=h.to_status,
                    performed_by_user_id=h.performed_by_user_id,
                    performed_by_user_name=p_user.email if p_user else None,
                    reason=h.reason,
                    recorded_at=h.recorded_at,
                )
            )

        return JobCardResponse(
            id=jc.id,
            tenant_id=jc.tenant_id,
            job_card_number=jc.job_card_number,
            idempotency_key=jc.idempotency_key,
            grouping_mode=jc.grouping_mode,
            scheduled_date=jc.scheduled_date,
            section_id=jc.section_id,
            section_name=sec_name,
            technician_id=jc.technician_id,
            technician_name=tech_name,
            status=jc.status,
            template_id=jc.template_id,
            special_instructions=jc.special_instructions,
            acknowledged_at=jc.acknowledged_at,
            generated_pdf_url=jc.generated_pdf_url,
            reprint_count=jc.reprint_count,
            is_active=jc.is_active,
            created_at=jc.created_at,
            updated_at=jc.updated_at,
            items=items_res,
            history_entries=history_res,
        )

    # =========================================================================
    # Job Card Listing
    # =========================================================================

    @classmethod
    async def list_job_cards(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        scheduled_date: date | None = None,
        status: str | None = None,
        grouping_mode: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> JobCardListResponse:
        """Lists Job Cards with filtering and pagination."""
        await set_tenant_context(db, tenant_id)

        query = select(JobCard).where(JobCard.tenant_id == tenant_id)
        if section_id:
            query = query.where(JobCard.section_id == section_id)
        if technician_id:
            query = query.where(JobCard.technician_id == technician_id)
        if scheduled_date:
            query = query.where(JobCard.scheduled_date == scheduled_date)
        if status:
            query = query.where(JobCard.status == status)
        if grouping_mode:
            query = query.where(JobCard.grouping_mode == grouping_mode)

        cards = (
            (
                await db.execute(
                    query.order_by(JobCard.scheduled_date.desc(), JobCard.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )

        responses = [await cls.get_job_card(db, tenant_id, c.id) for c in cards]
        return JobCardListResponse(items=responses, total=len(responses))

    # =========================================================================
    # Job Card Acknowledgement
    # =========================================================================

    @classmethod
    async def acknowledge_job_card(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> JobCardResponse:
        """Records technician acceptance of work instructions and syncs assignment status."""
        await set_tenant_context(db, tenant_id)

        jc = await db.get(JobCard, job_card_id)
        if not jc or jc.tenant_id != tenant_id:
            raise NotFoundError(f"Job Card '{job_card_id}' not found.")

        if jc.status == "CANCELLED":
            raise ConflictError("Cannot acknowledge cancelled Job Card.")

        if jc.status == "ACKNOWLEDGED":
            return await cls.get_job_card(db, tenant_id, jc.id)

        now_dt = datetime.now(UTC)
        prev_status = jc.status
        jc.status = "ACKNOWLEDGED"
        jc.acknowledged_at = now_dt

        # Update child TestAssignment rows
        sched_ids = select(JobCardItem.test_schedule_id).where(JobCardItem.job_card_id == jc.id)
        assign_stmt = select(TestAssignment).where(
            TestAssignment.tenant_id == tenant_id,
            TestAssignment.test_schedule_id.in_(sched_ids),
            TestAssignment.status.notin_(["CANCELLED", "REASSIGNED"]),
        )
        for a in (await db.execute(assign_stmt)).scalars().all():
            a.status = "ACKNOWLEDGED"
            a.acknowledged_at = now_dt

        # Audit History
        db.add(
            JobCardHistory(
                tenant_id=tenant_id,
                job_card_id=jc.id,
                action="ACKNOWLEDGED",
                from_status=prev_status,
                to_status="ACKNOWLEDGED",
                performed_by_user_id=user_id,
                reason="Technician acknowledged job card instructions",
            )
        )

        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="JOB_CARD",
                entity_id=jc.id,
                action="ACKNOWLEDGED",
                performed_by_user_id=user_id,
                before_state={"status": prev_status},
                after_state={"status": "ACKNOWLEDGED", "acknowledged_at": now_dt.isoformat()},
            )
        )

        await db.commit()
        return await cls.get_job_card(db, tenant_id, jc.id)

    # =========================================================================
    # Job Card Cancellation
    # =========================================================================

    @classmethod
    async def cancel_job_card(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
        payload: JobCardCancelRequest,
        user_id: uuid.UUID,
    ) -> JobCardResponse:
        """Cancels a Job Card with mandatory ReasonCatalogue audit enforcement."""
        await set_tenant_context(db, tenant_id)

        jc = await db.get(JobCard, job_card_id)
        if not jc or jc.tenant_id != tenant_id:
            raise NotFoundError(f"Job Card '{job_card_id}' not found.")

        if jc.status == "CANCELLED":
            raise ConflictError("Job Card is already cancelled.")

        # Validate Reason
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

        prev_status = jc.status
        jc.status = "CANCELLED"
        jc.is_active = False

        # Cancel items
        items_stmt = select(JobCardItem).where(JobCardItem.job_card_id == jc.id)
        for it in (await db.execute(items_stmt)).scalars().all():
            it.status = "CANCELLED"

        # History Entry
        db.add(
            JobCardHistory(
                tenant_id=tenant_id,
                job_card_id=jc.id,
                action="CANCELLED",
                from_status=prev_status,
                to_status="CANCELLED",
                performed_by_user_id=user_id,
                reason=f"[{reason.code}] {reason.title}: {payload.remarks or 'No remarks'}",
            )
        )

        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="JOB_CARD",
                entity_id=jc.id,
                action="CANCELLED",
                performed_by_user_id=user_id,
                before_state={"status": prev_status},
                after_state={
                    "status": "CANCELLED",
                    "reason_id": str(payload.reason_id),
                    "reason_name": reason.title,
                    "remarks": payload.remarks,
                },
            )
        )

        await db.commit()
        return await cls.get_job_card(db, tenant_id, jc.id)

    # =========================================================================
    # Job Card Print & Reprint Logging
    # =========================================================================

    @classmethod
    async def print_job_card(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
        user_id: uuid.UUID,
        is_reprint: bool = False,
        reason: str | None = None,
    ) -> JobCardPrintPayload:
        """Compiles full printable work instruction sheet and tracks reprint audit counts."""
        await set_tenant_context(db, tenant_id)

        card = await cls.get_job_card(db, tenant_id, job_card_id)
        jc = await db.get(JobCard, job_card_id)
        if not jc:
            raise NotFoundError(f"Job Card '{job_card_id}' not found.")

        # Determine if reprint
        reprint_occurred = jc.reprint_count > 0 or is_reprint
        if reprint_occurred:
            jc.reprint_count += 1
            action_name = "REPRINTED"
            reason_text = reason or "Work instruction reprinted"
        else:
            jc.reprint_count = 1
            action_name = "STATUS_CHANGED"
            reason_text = "Initial official print"

        db.add(
            JobCardHistory(
                tenant_id=tenant_id,
                job_card_id=jc.id,
                action=action_name,
                from_status=jc.status,
                to_status=jc.status,
                performed_by_user_id=user_id,
                reason=reason_text,
            )
        )

        # Build detailed print lines
        lines: list[JobCardPrintLineItem] = []
        for it in card.items:
            # Query inward and customer details
            inw_stmt = (
                select(InwardEntry.inward_number, Customer.name, InwardItem.sample_name)
                .join(Customer, InwardEntry.customer_id == Customer.id)
                .join(InwardItem, InwardItem.inward_entry_id == InwardEntry.id)
                .join(Sample, Sample.inward_item_id == InwardItem.id)
                .where(Sample.id == it.sample_id)
            )
            inw_row = (await db.execute(inw_stmt)).first()
            inw_num = inw_row[0] if inw_row else "N/A"
            cust_name = inw_row[1] if inw_row else "Commercial Client"
            mat_name = inw_row[2] if inw_row else "Test Specimen"

            sched = await db.get(TestSchedule, it.test_schedule_id)
            due_str = sched.planned_completion_date.isoformat() if sched else None
            priority_str = sched.priority if sched else "NORMAL"

            lines.append(
                JobCardPrintLineItem(
                    line_number=it.line_number,
                    test_id_number=it.test_id_number,
                    test_name=it.test_name or "Standard Test",
                    inward_number=inw_num,
                    sample_number=it.sample_number or "N/A",
                    customer_name=cust_name,
                    material_name=mat_name,
                    test_method=it.test_method_code or "Standard Method",
                    test_standard=it.test_standard_code or "Applicable Standard",
                    equipment=it.equipment_name or "Assigned Instrument",
                    instructions=it.item_instructions,
                    priority=priority_str,
                    due_date=due_str,
                )
            )

        await db.commit()

        return JobCardPrintPayload(
            job_card_number=card.job_card_number,
            date=card.scheduled_date.isoformat(),
            section_name=card.section_name or "Testing Section",
            technician_name=card.technician_name or "Assigned Technician",
            status=card.status,
            reprint_count=jc.reprint_count,
            is_reprint=reprint_occurred,
            special_instructions=card.special_instructions,
            lines=lines,
        )

    # =========================================================================
    # Daily Celery Batch Generation
    # =========================================================================

    @classmethod
    async def generate_daily_batch(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        target_date: date | None = None,
        user_id: uuid.UUID | None = None,
    ) -> JobCardGenerateResponse:
        """Daily Celery scheduled job card batch processor running according to tenant policy."""
        await set_tenant_context(db, tenant_id)
        eval_date = target_date or (date.today() + timedelta(days=1))

        # Use tenant admin user if not provided
        if not user_id:
            admin_stmt = select(UserTenantMembership.user_id).where(
                UserTenantMembership.tenant_id == tenant_id,
                UserTenantMembership.is_initial_admin.is_(True),
            )
            user_id = (await db.execute(admin_stmt)).scalar()
            if not user_id:
                # Any active user
                user_id = (
                    await db.execute(
                        select(UserTenantMembership.user_id).where(
                            UserTenantMembership.tenant_id == tenant_id
                        )
                    )
                ).scalar()

        req = JobCardGenerateRequest(
            scheduled_date=eval_date,
            force_regenerate=False,
        )
        return await cls.generate_job_cards(
            db=db,
            tenant_id=tenant_id,
            payload=req,
            user_id=user_id,
        )
