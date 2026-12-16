"""ExecutionService: Technician Workbench, Execution Lifecycle State Machine & Sample Verification Engine.

Compliance:
- NABL ISO/IEC 17025 sample verification checklist enforcement
- Dynamic configuration & zero hardcoded options
- Tenant RLS isolation
- Pinned configuration version enforcement
- Append-only event ledger logging
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.models import Role, UserRole
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.equipment.calibration_service import CalibrationService
from app.modules.equipment.models import Instrument
from app.modules.inward.models import InwardEntry, Sample
from app.modules.scheduling.models import (
    JobCard,
    JobCardItem,
    ReasonCatalogue,
    TestRecord,
    TestRecordSample,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.models import (
    DatasheetRecord,
    ExecutionSettings,
    TestEquipmentUsage,
    TestExecution,
    TestExecutionEvent,
)
from app.modules.testing_execution.schemas import (
    ExecutionCompletePayload,
    ExecutionIssuePayload,
    ExecutionPausePayload,
    ExecutionResumePayload,
    ExecutionStartPayload,
    JobCardExecutionContextResponse,
    TechnicianDashboardSummary,
    TestExecutionEventResponse,
    TestExecutionResponse,
)
from app.modules.users.models import LaboratorySection, User, UserTenantMembership

__test__ = False


class ExecutionService:
    """Core domain service for Module 7 testing execution and technician operations."""

    @classmethod
    async def get_execution_settings(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> ExecutionSettings:
        """Retrieves tenant-specific testing execution settings or returns sensible dynamic defaults."""
        await set_tenant_context(db, tenant_id)
        stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tenant_id)
        settings = (await db.execute(stmt)).scalars().first()
        if not settings:
            # Fallback dynamic defaults conforming to seed structure
            settings = ExecutionSettings(
                tenant_id=tenant_id,
                required_sample_verification_checks=[
                    "IDENTITY",
                    "CONDITION",
                    "CONTAINER",
                    "SEAL",
                    "QUANTITY",
                ],
                allow_technician_pause=True,
                max_pause_duration_hours=12,
                equipment_calibration_enforcement="BLOCK",
                max_attachment_size_mb=15,
                allowed_attachment_mimes=["image/jpeg", "image/png", "application/pdf"],
                offline_sync_max_batch_size=25,
                offline_cache_ttl_hours=48,
                idempotency_ttl_seconds=3600,
            )
            db.add(settings)
            await db.flush()
        return settings

    @classmethod
    async def sync_job_card_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID | None,
    ) -> None:
        """Synchronize parent JobCard status with execution completion across all items."""
        if not job_card_id:
            return
        total_items = (
            await db.execute(
                select(func.count(JobCardItem.id)).where(
                    JobCardItem.job_card_id == job_card_id,
                    JobCardItem.tenant_id == tenant_id,
                )
            )
        ).scalar() or 0
        completed_items = (
            await db.execute(
                select(func.count(func.distinct(TestExecution.test_record_id))).where(
                    TestExecution.job_card_id == job_card_id,
                    TestExecution.tenant_id == tenant_id,
                    TestExecution.status == "COMPLETED",
                )
            )
        ).scalar() or 0
        incomplete_execs = (
            await db.execute(
                select(func.count(TestExecution.id)).where(
                    TestExecution.job_card_id == job_card_id,
                    TestExecution.tenant_id == tenant_id,
                    TestExecution.status != "COMPLETED",
                )
            )
        ).scalar() or 0

        if total_items > 0 and completed_items >= total_items and incomplete_execs == 0:
            await db.execute(
                update(JobCard)
                .where(
                    JobCard.id == job_card_id,
                    JobCard.tenant_id == tenant_id,
                    JobCard.status != "CANCELLED",
                )
                .values(status="COMPLETED")
            )
        elif incomplete_execs > 0:
            await db.execute(
                update(JobCard)
                .where(
                    JobCard.id == job_card_id,
                    JobCard.tenant_id == tenant_id,
                    JobCard.status == "COMPLETED",
                )
                .values(status="IN_PROGRESS")
            )

    @classmethod
    async def get_technician_dashboard(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        is_supervisor: bool = False,
    ) -> TechnicianDashboardSummary:
        """Personalized workbench dashboard for technician test assignments and executions."""
        await set_tenant_context(db, tenant_id)
        if not is_supervisor:
            is_supervisor = await cls.is_user_supervisor_or_admin(db, tenant_id, user_id)
        today = date.today()

        # 1. Job cards query
        jc_base = select(JobCard).where(JobCard.tenant_id == tenant_id)
        if not is_supervisor:
            jc_base = jc_base.where(JobCard.technician_id == user_id)

        # Assigned count (active job cards)
        assigned_stmt = select(func.count(JobCard.id)).where(
            JobCard.tenant_id == tenant_id,
            JobCard.status.in_(["ASSIGNED", "ACKNOWLEDGED", "IN_PROGRESS"]),
        )
        if not is_supervisor:
            assigned_stmt = assigned_stmt.where(JobCard.technician_id == user_id)
        assigned_count = (await db.execute(assigned_stmt)).scalar() or 0

        # Overdue count (scheduled_date < today and not COMPLETED or CANCELLED)
        overdue_stmt = select(func.count(JobCard.id)).where(
            JobCard.tenant_id == tenant_id,
            JobCard.scheduled_date < today,
            JobCard.status.notin_(["COMPLETED", "CANCELLED"]),
        )
        if not is_supervisor:
            overdue_stmt = overdue_stmt.where(JobCard.technician_id == user_id)
        overdue_count = (await db.execute(overdue_stmt)).scalar() or 0

        # 2. Executions query
        exec_base = select(TestExecution).where(TestExecution.tenant_id == tenant_id)
        if not is_supervisor:
            exec_base = exec_base.where(TestExecution.technician_id == user_id)

        # In-progress count
        in_progress_stmt = select(func.count(TestExecution.id)).where(
            TestExecution.tenant_id == tenant_id,
            TestExecution.status.in_(["IN_PROGRESS", "PAUSED", "ON_HOLD"]),
        )
        if not is_supervisor:
            in_progress_stmt = in_progress_stmt.where(TestExecution.technician_id == user_id)
        in_progress_count = (await db.execute(in_progress_stmt)).scalar() or 0

        # Submitted count (DatasheetRecord in SUBMITTED state awaiting review)
        submitted_stmt = select(func.count(DatasheetRecord.id)).where(
            DatasheetRecord.tenant_id == tenant_id,
            DatasheetRecord.status == "SUBMITTED",
        )
        if not is_supervisor:
            submitted_stmt = submitted_stmt.where(DatasheetRecord.submitted_by_user_id == user_id)
        submitted_count = (await db.execute(submitted_stmt)).scalar() or 0

        # Draft datasheets count (all active un-finalized drafts in work)
        ds_draft_stmt = select(func.count(DatasheetRecord.id)).where(
            DatasheetRecord.tenant_id == tenant_id,
            DatasheetRecord.status.in_(
                [
                    "NOT_STARTED",
                    "DRAFT",
                    "IN_PROGRESS",
                    "VALIDATION_FAILED",
                    "READY_TO_SUBMIT",
                    "REOPENED",
                    "RETURNED_FOR_CORRECTION",
                ]
            ),
        )
        if not is_supervisor:
            ds_draft_stmt = ds_draft_stmt.where(
                (DatasheetRecord.submitted_by_user_id == user_id)
                | (
                    DatasheetRecord.execution_id.in_(
                        select(TestExecution.id).where(
                            TestExecution.technician_id == user_id,
                            TestExecution.tenant_id == tenant_id,
                        )
                    )
                )
            )
        draft_datasheets_count = (await db.execute(ds_draft_stmt)).scalar() or 0

        # Active executions list
        active_stmt = (
            exec_base.where(
                TestExecution.status.in_(["IN_PROGRESS", "PAUSED", "ON_HOLD", "ASSIGNED"])
            )
            .order_by(TestExecution.updated_at.desc())
            .limit(20)
            .options(selectinload(TestExecution.events))
        )
        active_execs = (await db.execute(active_stmt)).scalars().all()
        active_exec_responses = [TestExecutionResponse.model_validate(ex) for ex in active_execs]

        # Batch enrich active executions & assigned job cards with datasheet status, return remarks & formula info
        from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
        from app.modules.inward.models import Sample
        from app.modules.scheduling.models import JobCardItem, TestRecord, TestRecordSample
        from app.modules.testing_execution.datasheet_service import DatasheetService
        from app.modules.testing_execution.models import DatasheetSubmissionHistory

        assigned_cards_stmt = (
            jc_base.where(JobCard.status.in_(["ASSIGNED", "ACKNOWLEDGED", "IN_PROGRESS"]))
            .order_by(JobCard.scheduled_date.asc())
            .limit(20)
        )
        assigned_cards = (await db.execute(assigned_cards_stmt)).scalars().all()

        exec_ids = [ex.id for ex in active_execs]
        ds_by_exec: dict[uuid.UUID, DatasheetRecord] = {}
        ret_by_ds: dict[uuid.UUID, str] = {}
        if exec_ids:
            ds_rows = (
                (
                    await db.execute(
                        select(DatasheetRecord).where(
                            DatasheetRecord.execution_id.in_(exec_ids),
                            DatasheetRecord.tenant_id == tenant_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            for d in ds_rows:
                ds_by_exec[d.execution_id] = d
            ret_ds_ids = [d.id for d in ds_rows if d.status == "RETURNED_FOR_CORRECTION"]
            if ret_ds_ids:
                ret_rows = (
                    await db.execute(
                        select(
                            DatasheetSubmissionHistory.datasheet_record_id,
                            DatasheetSubmissionHistory.remarks,
                        )
                        .where(
                            DatasheetSubmissionHistory.datasheet_record_id.in_(ret_ds_ids),
                            DatasheetSubmissionHistory.action.in_(
                                ["RETURN_FOR_CORRECTION", "REOPEN"]
                            ),
                        )
                        .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
                    )
                ).all()
                for d_id, rem in ret_rows:
                    if d_id not in ret_by_ds and rem:
                        ret_by_ds[d_id] = rem

        jc_ids_all = list({ex.job_card_id for ex in active_execs} | {c.id for c in assigned_cards})
        jc_num_by_id: dict[uuid.UUID, str] = {}
        jc_items_by_jc: dict[uuid.UUID, list[JobCardItem]] = {}
        tr_ids_all: set[uuid.UUID] = {ex.test_record_id for ex in active_execs}
        if jc_ids_all:
            jc_rows_meta = (
                await db.execute(
                    select(JobCard.id, JobCard.job_card_number).where(JobCard.id.in_(jc_ids_all))
                )
            ).all()
            for jid, jnum in jc_rows_meta:
                jc_num_by_id[jid] = jnum
            jci_rows = (
                (
                    await db.execute(
                        select(JobCardItem)
                        .where(JobCardItem.job_card_id.in_(jc_ids_all))
                        .order_by(JobCardItem.line_number.asc())
                    )
                )
                .scalars()
                .all()
            )
            for ji in jci_rows:
                jc_items_by_jc.setdefault(ji.job_card_id, []).append(ji)
                tr_ids_all.add(ji.test_record_id)

        tr_by_id: dict[uuid.UUID, TestRecord] = {}
        test_name_by_lt: dict[uuid.UUID, str] = {}
        sample_by_tr: dict[uuid.UUID, str] = {}
        if tr_ids_all:
            tr_rows = (
                (await db.execute(select(TestRecord).where(TestRecord.id.in_(list(tr_ids_all)))))
                .scalars()
                .all()
            )
            tr_by_id = {t.id: t for t in tr_rows}
            lt_ids = list({t.lab_test_id for t in tr_rows if t.lab_test_id})
            if lt_ids:
                mt_rows = (
                    await db.execute(
                        select(LaboratoryEnabledTest.id, MasterTest.name)
                        .join(MasterTest, MasterTest.id == LaboratoryEnabledTest.master_test_id)
                        .where(LaboratoryEnabledTest.id.in_(lt_ids))
                    )
                ).all()
                for lt_id, nm in mt_rows:
                    test_name_by_lt[lt_id] = nm
            s_rows = (
                await db.execute(
                    select(TestRecordSample.test_record_id, Sample.sample_number)
                    .join(Sample, Sample.id == TestRecordSample.sample_id)
                    .where(TestRecordSample.test_record_id.in_(list(tr_ids_all)))
                )
            ).all()
            for tr_id, s_num in s_rows:
                if tr_id not in sample_by_tr:
                    sample_by_tr[tr_id] = s_num

        for ex_resp in active_exec_responses:
            tr_obj = tr_by_id.get(ex_resp.test_record_id)
            ds_obj = ds_by_exec.get(ex_resp.id)
            ex_resp.job_card_number = jc_num_by_id.get(ex_resp.job_card_id)
            ex_resp.test_id_number = tr_obj.test_id_number if tr_obj else None
            ex_resp.test_name = test_name_by_lt.get(tr_obj.lab_test_id) if tr_obj else None
            ex_resp.sample_reference = sample_by_tr.get(ex_resp.test_record_id)
            ex_resp.datasheet_id = ds_obj.id if ds_obj else None
            ex_resp.datasheet_status = ds_obj.status if ds_obj else None
            ex_resp.return_remarks = ret_by_ds.get(ds_obj.id) if ds_obj else None
            if tr_obj:
                f_m, f_v, _ = await DatasheetService.resolve_effective_formula_for_test_record(
                    db=db,
                    tenant_id=tenant_id,
                    test_record=tr_obj,
                    sync_if_unlocked=False,
                    datasheet_locked=ds_obj.is_locked if ds_obj else False,
                )
                ex_resp.formula_name = f_m.name if f_m else None
                ex_resp.formula_expression = f_v.expression if f_v else None

        assigned_card_dicts = [
            {
                "id": str(c.id),
                "job_card_number": c.job_card_number,
                "scheduled_date": c.scheduled_date.isoformat(),
                "status": c.status,
                "section_id": str(c.section_id),
                "technician_id": str(c.technician_id) if c.technician_id else None,
                "test_names": [
                    test_name_by_lt.get(tr_by_id[ji.test_record_id].lab_test_id)
                    or ji.test_id_number
                    for ji in jc_items_by_jc.get(c.id, [])
                    if ji.test_record_id in tr_by_id
                ],
                "sample_references": [
                    sample_by_tr.get(ji.test_record_id) or ""
                    for ji in jc_items_by_jc.get(c.id, [])
                    if sample_by_tr.get(ji.test_record_id)
                ],
                "items_count": len(jc_items_by_jc.get(c.id, [])),
            }
            for c in assigned_cards
        ]

        return TechnicianDashboardSummary(
            assigned_count=assigned_count,
            in_progress_count=in_progress_count,
            draft_datasheets_count=draft_datasheets_count,
            submitted_count=submitted_count,
            overdue_count=overdue_count,
            active_executions=active_exec_responses,
            assigned_job_cards=assigned_card_dicts,
        )

    @classmethod
    async def is_user_supervisor_or_admin(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Determines if the user holds supervisor, quality manager, or administrative privileges."""
        await set_tenant_context(db, tenant_id)
        privileged_terms = ("ADMIN", "MANAGER", "MGR", "SUPERVISOR", "HEAD", "DIRECTOR", "LEAD")

        membership = (
            (
                await db.execute(
                    select(UserTenantMembership).where(
                        UserTenantMembership.user_id == user_id,
                        UserTenantMembership.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        if membership:
            if membership.is_initial_admin:
                return True

            role_stmt = (
                select(Role.code, Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(
                    UserRole.membership_id == membership.id,
                    UserRole.tenant_id == tenant_id,
                )
            )
            roles = (await db.execute(role_stmt)).fetchall()
            for r_code, r_name in roles:
                combined = f"{r_code or ''} {r_name or ''}".upper()
                if any(term in combined for term in privileged_terms):
                    return True
            return False

        # Fallback for legacy LabUser administrator / manager identities
        from app.modules.laboratories.models import LabUser

        lab_user = (
            (
                await db.execute(
                    select(LabUser).where(
                        LabUser.id == user_id,
                        LabUser.tenant_id == tenant_id,
                        LabUser.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .first()
        )
        if not lab_user:
            return False
        if lab_user.is_initial_admin:
            return True
        lu_role = (lab_user.role or "").upper()
        return any(term in lu_role for term in privileged_terms)

    @classmethod
    async def _ensure_assigned_or_supervisor(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        assigned_technician_id: uuid.UUID | None,
        is_supervisor: bool,
        forbidden_message: str,
    ) -> bool:
        """Verifies user is assigned technician or holds admin/supervisor privileges."""
        if is_supervisor or assigned_technician_id is None or assigned_technician_id == user_id:
            return is_supervisor
        if await cls.is_user_supervisor_or_admin(db, tenant_id, user_id):
            return True
        raise ForbiddenError(forbidden_message)

    @classmethod
    async def get_job_card_execution_context(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID,
        user_id: uuid.UUID,
        is_supervisor: bool = False,
    ) -> JobCardExecutionContextResponse:
        """Loads complete scoped execution context for a job card ensuring technician authorization."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(JobCard)
            .where(JobCard.id == job_card_id, JobCard.tenant_id == tenant_id)
            .options(selectinload(JobCard.items))
        )
        card = (await db.execute(stmt)).scalars().first()
        if not card:
            raise NotFoundError("Job Card not found.")

        # Scoped access check: technician must be assigned to card unless supervisor
        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            card.technician_id,
            is_supervisor,
            "You are not assigned to this Job Card.",
        )

        # Section name
        section_name = "Unknown Section"
        sec_res = await db.execute(
            select(LaboratorySection.name).where(
                LaboratorySection.id == card.section_id,
                LaboratorySection.tenant_id == tenant_id,
            )
        )
        s_row = sec_res.fetchone()
        if s_row:
            section_name = s_row[0]

        # Technician name
        technician_name = None
        if card.technician_id:
            user_res = await db.execute(select(User.email).where(User.id == card.technician_id))
            u_row = user_res.fetchone()
            if u_row:
                technician_name = u_row[0]

        # Execution settings
        settings = await cls.get_execution_settings(db, tenant_id)

        # Prepare test items
        test_items: list[dict[str, Any]] = []
        for item in card.items:
            tr = (
                (
                    await db.execute(
                        select(TestRecord).where(
                            TestRecord.id == item.test_record_id,
                            TestRecord.tenant_id == tenant_id,
                        )
                    )
                )
                .scalars()
                .first()
            )
            if not tr:
                continue

            # Load active execution for this test record
            exec_stmt = (
                select(TestExecution)
                .where(
                    TestExecution.test_record_id == tr.id,
                    TestExecution.tenant_id == tenant_id,
                )
                .options(selectinload(TestExecution.events))
            )
            exec_obj = (await db.execute(exec_stmt)).scalars().first()

            # Query test details
            test_name = "Test"
            test_code = "TEST"
            let_stmt = (
                select(MasterTest.name, MasterTest.code)
                .join(LaboratoryEnabledTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                .where(LaboratoryEnabledTest.id == tr.lab_test_id)
            )
            let_row = (await db.execute(let_stmt)).fetchone()
            if let_row:
                test_name, test_code = let_row[0], let_row[1]

            # Sample/specimen number resolution
            specimen_num = "N/A"
            sample_id_val = item.sample_id
            if sample_id_val:
                s_row = (
                    await db.execute(select(Sample.sample_number).where(Sample.id == sample_id_val))
                ).fetchone()
                if s_row and s_row[0]:
                    specimen_num = s_row[0]
            else:
                trs_row = (
                    await db.execute(
                        select(TestRecordSample.sample_id).where(
                            TestRecordSample.test_record_id == tr.id
                        )
                    )
                ).fetchone()
                if trs_row and trs_row[0]:
                    sample_id_val = trs_row[0]
                    s_row = (
                        await db.execute(
                            select(Sample.sample_number).where(Sample.id == sample_id_val)
                        )
                    ).fetchone()
                    if s_row and s_row[0]:
                        specimen_num = s_row[0]

            test_items.append(
                {
                    "test_record_id": str(tr.id),
                    "test_id_number": tr.test_id_number,
                    "test_name": test_name,
                    "test_code": test_code,
                    "specimen_number": specimen_num,
                    "sample_id": str(sample_id_val) if sample_id_val else None,
                    "status": tr.status,
                    "item_status": item.status,
                    "pinned_catalogue_version": tr.pinned_catalogue_version,
                    "pinned_method_id": str(tr.pinned_method_id) if tr.pinned_method_id else None,
                    "pinned_method_revision": tr.pinned_method_revision,
                    "pinned_standard_id": str(tr.pinned_standard_id)
                    if tr.pinned_standard_id
                    else None,
                    "pinned_standard_revision": tr.pinned_standard_revision,
                    "pinned_formula_id": str(tr.pinned_formula_id)
                    if tr.pinned_formula_id
                    else None,
                    "pinned_datasheet_template_id": str(tr.pinned_datasheet_template_id)
                    if tr.pinned_datasheet_template_id
                    else None,
                    "template_id": str(tr.pinned_datasheet_template_id)
                    if tr.pinned_datasheet_template_id
                    else None,
                    "pinned_datasheet_template_version": tr.pinned_datasheet_template_version,
                    "template_version": tr.pinned_datasheet_template_version,
                    "execution": (
                        TestExecutionResponse.model_validate(exec_obj).model_dump(mode="json")
                        if exec_obj
                        else None
                    ),
                }
            )

        sample_checks = settings.required_sample_verification_checks or []
        return JobCardExecutionContextResponse(
            job_card_id=card.id,
            job_card_number=card.job_card_number,
            scheduled_date=card.scheduled_date,
            status=card.status,
            section_id=card.section_id,
            section_name=section_name,
            technician_id=card.technician_id,
            technician_name=technician_name,
            required_sample_checks=sample_checks,
            required_verification_checks=sample_checks,
            allow_technician_pause=settings.allow_technician_pause,
            max_pause_duration_hours=settings.max_pause_duration_hours,
            test_items=test_items,
            items=test_items,
        )

    @classmethod
    async def start_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExecutionStartPayload,
        is_supervisor: bool = False,
    ) -> TestExecutionResponse:
        """Starts a test execution with mandatory sample verification checklist & equipment calibration validation."""
        await set_tenant_context(db, tenant_id)

        # 1. Verify Job Card
        card = (
            await db.execute(
                select(JobCard).where(
                    JobCard.id == payload.job_card_id,
                    JobCard.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not card:
            raise NotFoundError("Job Card not found.")

        # Check authorization
        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            card.technician_id,
            is_supervisor,
            "You are not assigned to this Job Card.",
        )

        # 2. Verify Test Record
        tr = (
            await db.execute(
                select(TestRecord).where(
                    TestRecord.id == payload.test_record_id,
                    TestRecord.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not tr:
            raise NotFoundError("Test Record not found.")

        # 3. Sample Verification Checklist Validation
        settings = await cls.get_execution_settings(db, tenant_id)
        required_checks = set(settings.required_sample_verification_checks or [])
        submitted_checks = {c.check_code: c.passed for c in payload.verification.checks}

        # Check missing mandatory checks
        missing = required_checks - set(submitted_checks.keys())
        if missing:
            raise ValidationError(
                f"Missing mandatory sample verification checks: {', '.join(sorted(missing))}"
            )

        failed_checks = [code for code, passed in submitted_checks.items() if not passed]
        sample_mismatch = bool(failed_checks) or not payload.verification.overall_passed

        # If any check failed and not supervisor, block testing per ISO 17025 sample integrity requirement
        if sample_mismatch and not is_supervisor:
            raise ValidationError(
                f"Physical sample verification failed on checks: {', '.join(failed_checks)}. "
                f"Testing cannot start until sample discrepancies are resolved by a supervisor."
            )

        # 4. Equipment calibration restriction engine check
        if payload.equipment_ids:
            for eq_id in payload.equipment_ids:
                readiness = await CalibrationService.check_instrument_readiness(
                    db, tenant_id, eq_id
                )
                if (
                    not readiness.is_usable_for_testing
                    and settings.equipment_calibration_enforcement == "BLOCK"
                ):
                    reasons_str = (
                        "; ".join(readiness.blocking_reasons)
                        if readiness.blocking_reasons
                        else "Calibration expired or uncalibrated"
                    )
                    raise ValidationError(
                        f"Cannot use instrument '{eq_id}': {reasons_str}. "
                        f"Calibration compliance enforced by laboratory policy."
                    )

        # 5. Find or Create TestExecution
        now = datetime.now(UTC)
        exec_stmt = select(TestExecution).where(
            TestExecution.test_record_id == tr.id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()

        if not execution:
            execution = TestExecution(
                tenant_id=tenant_id,
                test_record_id=tr.id,
                job_card_id=card.id,
                technician_id=user_id,
                status="IN_PROGRESS",
                started_at=now,
                sample_verified=True,
                sample_verification_details=payload.verification.model_dump(mode="json"),
                sample_verification_mismatch=sample_mismatch,
                remarks=payload.remarks,
            )
            db.add(execution)
            await db.flush()

            # Record append-only START event
            event = TestExecutionEvent(
                tenant_id=tenant_id,
                execution_id=execution.id,
                event_type="START",
                from_status="ASSIGNED",
                to_status="IN_PROGRESS",
                triggered_by_user_id=user_id,
                event_timestamp=now,
                remarks=payload.remarks,
            )
            db.add(event)
        else:
            if execution.status == "COMPLETED":
                raise ConflictError("Test execution has already been completed.")
            if execution.status == "IN_PROGRESS":
                return await cls.get_execution(db, tenant_id, execution.id)

            from_st = execution.status
            execution.status = "IN_PROGRESS"
            execution.sample_verified = True
            execution.sample_verification_details = payload.verification.model_dump(mode="json")
            execution.sample_verification_mismatch = sample_mismatch
            if not execution.started_at:
                execution.started_at = now

            event = TestExecutionEvent(
                tenant_id=tenant_id,
                execution_id=execution.id,
                event_type="START",
                from_status=from_st,
                to_status="IN_PROGRESS",
                triggered_by_user_id=user_id,
                event_timestamp=now,
                remarks=payload.remarks,
            )
            db.add(event)

        if tr.inward_entry_id:
            await db.execute(
                update(InwardEntry)
                .where(
                    InwardEntry.id == tr.inward_entry_id,
                    InwardEntry.tenant_id == tenant_id,
                )
                .values(is_downstream_locked=True)
            )

        # 6. Record Equipment Usages
        if payload.equipment_ids:
            for eq_id in payload.equipment_ids:
                # Capture calibration snapshot
                inst = (
                    await db.execute(
                        select(Instrument).where(
                            Instrument.id == eq_id, Instrument.tenant_id == tenant_id
                        )
                    )
                ).scalar_one_or_none()
                usage = TestEquipmentUsage(
                    tenant_id=tenant_id,
                    execution_id=execution.id,
                    equipment_id=eq_id,
                    calibration_status_at_time=inst.calibration_status if inst else "UNKNOWN",
                    recorded_by_user_id=user_id,
                    notes=f"Instrument assigned at execution start: {inst.instrument_id if inst else ''}",
                )
                db.add(usage)

        # 7. Auto-provision DatasheetRecord in DRAFT state
        await DatasheetService.ensure_datasheet_record_for_execution(
            db=db,
            tenant_id=tenant_id,
            execution_id=execution.id,
        )

        # 8. Synchronize Status with JobCard and TestRecord
        if card.status in ("ASSIGNED", "ACKNOWLEDGED"):
            card.status = "IN_PROGRESS"

        if tr.status in ("SCHEDULED", "ASSIGNED"):
            tr.status = "IN_PROGRESS"

        await db.flush()
        return await cls.get_execution(db, tenant_id, execution.id)

    @classmethod
    async def pause_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExecutionPausePayload,
        is_supervisor: bool = False,
    ) -> TestExecutionResponse:
        """Pauses an in-progress test run with mandatory reason audit."""
        await set_tenant_context(db, tenant_id)

        execution = (
            await db.execute(
                select(TestExecution).where(
                    TestExecution.id == execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not execution:
            raise NotFoundError("Test execution not found.")

        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            execution.technician_id,
            is_supervisor,
            "You are not authorized to pause this execution.",
        )

        if execution.status != "IN_PROGRESS":
            raise ConflictError(f"Cannot pause test execution in '{execution.status}' state.")

        # Check tenant policy
        settings = await cls.get_execution_settings(db, tenant_id)
        if not settings.allow_technician_pause and not is_supervisor:
            raise ValidationError(
                "Technician-initiated pausing is disabled by laboratory settings."
            )

        # Validate reason from reason_catalogue
        reason = (
            await db.execute(
                select(ReasonCatalogue).where(
                    ReasonCatalogue.id == payload.reason_id,
                    ReasonCatalogue.category.in_(["HOLD", "PAUSE"]),
                    ReasonCatalogue.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if not reason:
            raise ValidationError("Invalid or inactive pause reason selected.")

        now = datetime.now(UTC)
        execution.status = "PAUSED"
        execution.paused_at = now
        execution.hold_reason_id = payload.reason_id
        if payload.remarks:
            execution.remarks = payload.remarks

        event = TestExecutionEvent(
            tenant_id=tenant_id,
            execution_id=execution.id,
            event_type="PAUSE",
            from_status="IN_PROGRESS",
            to_status="PAUSED",
            triggered_by_user_id=user_id,
            event_timestamp=now,
            reason_id=payload.reason_id,
            remarks=payload.remarks,
        )
        db.add(event)
        await db.flush()
        return await cls.get_execution(db, tenant_id, execution.id)

    @classmethod
    async def resume_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExecutionResumePayload,
        is_supervisor: bool = False,
    ) -> TestExecutionResponse:
        """Resumes a paused test run and accumulates total pause duration."""
        await set_tenant_context(db, tenant_id)

        execution = (
            await db.execute(
                select(TestExecution).where(
                    TestExecution.id == execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not execution:
            raise NotFoundError("Test execution not found.")

        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            execution.technician_id,
            is_supervisor,
            "You are not authorized to resume this execution.",
        )

        if execution.status != "PAUSED":
            raise ConflictError(f"Cannot resume test execution in '{execution.status}' state.")

        now = datetime.now(UTC)
        if execution.paused_at:
            delta_mins = int((now - execution.paused_at).total_seconds() / 60)
            execution.total_pause_duration_minutes += max(0, delta_mins)

        execution.status = "IN_PROGRESS"
        execution.resumed_at = now
        execution.paused_at = None
        execution.hold_reason_id = None
        if payload.remarks:
            execution.remarks = payload.remarks

        event = TestExecutionEvent(
            tenant_id=tenant_id,
            execution_id=execution.id,
            event_type="RESUME",
            from_status="PAUSED",
            to_status="IN_PROGRESS",
            triggered_by_user_id=user_id,
            event_timestamp=now,
            remarks=payload.remarks,
        )
        db.add(event)
        await db.flush()
        return await cls.get_execution(db, tenant_id, execution.id)

    @classmethod
    async def complete_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExecutionCompletePayload,
        is_supervisor: bool = False,
    ) -> TestExecutionResponse:
        """Marks a test run completed and prepares datasheet for final submission."""
        await set_tenant_context(db, tenant_id)

        execution = (
            await db.execute(
                select(TestExecution).where(
                    TestExecution.id == execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not execution:
            raise NotFoundError("Test execution not found.")

        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            execution.technician_id,
            is_supervisor,
            "You are not authorized to complete this execution.",
        )

        if execution.status not in ("IN_PROGRESS", "DATASHEET_DRAFT"):
            raise ConflictError(f"Cannot complete execution in '{execution.status}' state.")

        now = datetime.now(UTC)
        from_st = execution.status
        execution.status = "COMPLETED"
        execution.completed_at = now
        if payload.remarks:
            execution.remarks = payload.remarks

        event = TestExecutionEvent(
            tenant_id=tenant_id,
            execution_id=execution.id,
            event_type="COMPLETE",
            from_status=from_st,
            to_status="COMPLETED",
            triggered_by_user_id=user_id,
            event_timestamp=now,
            remarks=payload.remarks,
        )
        db.add(event)
        await db.flush()

        await cls.sync_job_card_status(db, tenant_id, execution.job_card_id)
        await db.flush()
        return await cls.get_execution(db, tenant_id, execution.id)

    @classmethod
    async def raise_issue(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExecutionIssuePayload,
        is_supervisor: bool = False,
    ) -> TestExecutionResponse:
        """Puts a test run on hold due to an equipment, environmental, or specimen impediment."""
        await set_tenant_context(db, tenant_id)

        execution = (
            await db.execute(
                select(TestExecution).where(
                    TestExecution.id == execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not execution:
            raise NotFoundError("Test execution not found.")

        is_supervisor = await cls._ensure_assigned_or_supervisor(
            db,
            tenant_id,
            user_id,
            execution.technician_id,
            is_supervisor,
            "You are not authorized to update this execution.",
        )

        # Validate reason exists
        reason = (
            await db.execute(
                select(ReasonCatalogue).where(
                    ReasonCatalogue.id == payload.reason_id,
                    ReasonCatalogue.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if not reason:
            raise ValidationError("Invalid or inactive reason selected.")

        now = datetime.now(UTC)
        from_st = execution.status
        execution.status = "ON_HOLD"
        execution.hold_reason_id = payload.reason_id
        execution.remarks = payload.remarks

        event = TestExecutionEvent(
            tenant_id=tenant_id,
            execution_id=execution.id,
            event_type="ISSUE_RAISED",
            from_status=from_st,
            to_status="ON_HOLD",
            triggered_by_user_id=user_id,
            event_timestamp=now,
            reason_id=payload.reason_id,
            remarks=payload.remarks,
        )
        db.add(event)
        await db.flush()
        return await cls.get_execution(db, tenant_id, execution.id)

    @classmethod
    async def get_execution(
        cls, db: AsyncSession, tenant_id: uuid.UUID, execution_id: uuid.UUID
    ) -> TestExecutionResponse:
        """Fetches full test execution record including audit events."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestExecution)
            .where(TestExecution.id == execution_id, TestExecution.tenant_id == tenant_id)
            .options(selectinload(TestExecution.events))
        )
        execution = (await db.execute(stmt)).scalars().first()
        if not execution:
            raise NotFoundError("Test execution not found.")

        return TestExecutionResponse.model_validate(execution)

    @classmethod
    async def get_execution_events(
        cls, db: AsyncSession, tenant_id: uuid.UUID, execution_id: uuid.UUID
    ) -> list[TestExecutionEventResponse]:
        """Fetches append-only lifecycle event trail for an execution."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestExecutionEvent)
            .where(
                TestExecutionEvent.execution_id == execution_id,
                TestExecutionEvent.tenant_id == tenant_id,
            )
            .order_by(TestExecutionEvent.event_timestamp.asc())
        )
        events = (await db.execute(stmt)).scalars().all()
        return [TestExecutionEventResponse.model_validate(ev) for ev in events]

    @classmethod
    async def get_user_role(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> str | None:
        """Determines the user's primary laboratory role for Module 8 stage-based access control.

        Returns one of: 'technical_manager', 'quality_manager', 'section_head', 'lab_admin', 'technician', or None
        """
        await set_tenant_context(db, tenant_id)

        membership = (
            (
                await db.execute(
                    select(UserTenantMembership).where(
                        UserTenantMembership.user_id == user_id,
                        UserTenantMembership.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )

        if not membership:
            # Check legacy LabUser
            from app.modules.laboratories.models import LabUser

            lab_user = (
                (
                    await db.execute(
                        select(LabUser).where(
                            LabUser.id == user_id,
                            LabUser.tenant_id == tenant_id,
                            LabUser.is_active.is_(True),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if lab_user:
                if lab_user.is_initial_admin:
                    return "lab_admin"
                lu_role = (lab_user.role or "").upper()
                if "QUALITY" in lu_role and "MANAGER" in lu_role:
                    return "quality_manager"
                if "TECHNICAL" in lu_role and ("MANAGER" in lu_role or "MGR" in lu_role):
                    return "technical_manager"
                if "SECTION" in lu_role and "HEAD" in lu_role:
                    return "section_head"
                if "ADMIN" in lu_role or "DIRECTOR" in lu_role:
                    return "lab_admin"
                return "technician"
            return None

        if membership.is_initial_admin:
            return "lab_admin"

        role_stmt = (
            select(Role.code, Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.membership_id == membership.id,
                UserRole.tenant_id == tenant_id,
            )
        )
        roles = (await db.execute(role_stmt)).fetchall()

        # Priority order: quality_manager > technical_manager > section_head > lab_admin > technician
        has_quality_manager = False
        has_technical_manager = False
        has_section_head = False
        has_lab_admin = False

        for r_code, r_name in roles:
            combined = f"{r_code or ''} {r_name or ''}".upper()

            # Explicit LAB_ADMIN takes precedence over secondary roles so admin always has full access
            if (
                (r_code or "").upper() == "LAB_ADMIN"
                or "LAB_ADMIN" in combined
                or "LAB ADMIN" in combined
            ):
                has_lab_admin = True
            # Quality Manager check
            elif "QUALITY" in combined and ("MANAGER" in combined or "MGR" in combined):
                has_quality_manager = True
            # Technical Manager check
            elif "TECHNICAL" in combined and ("MANAGER" in combined or "MGR" in combined):
                has_technical_manager = True
            # Section Head check
            elif "SECTION" in combined and "HEAD" in combined:
                has_section_head = True
            # Director / Lead check
            elif "ADMIN" in combined or "DIRECTOR" in combined or "LEAD" in combined:
                has_lab_admin = True

        if has_lab_admin:
            return "lab_admin"
        if has_quality_manager:
            return "quality_manager"
        if has_technical_manager:
            return "technical_manager"
        if has_section_head:
            return "section_head"

        # Check if user has section assignment (technician role)
        from app.modules.users.models import UserSectionAssignment

        usa = (
            await db.execute(
                select(UserSectionAssignment).where(
                    UserSectionAssignment.membership_id == membership.id,
                    UserSectionAssignment.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if usa:
            return "technician"

        return "technician"
