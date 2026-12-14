"""SubmissionService: Datasheet Submission, Immutable Revision Archiving, Module 8 Review Queue & Retests.

Compliance:
- Immutable version snapshot persistence (DatasheetRecordVersion) adhering to ISO/IEC 17025
- Concurrency & lock enforcement (locks on submit, unlocks on return/reopen)
- Lifecycle synchronization across Datasheet, TestExecution, and TestRecord
- Full audit history tracking in DatasheetSubmissionHistory
- Retest initiation for non-conformance management
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationRecord, FormulaApproval
from app.modules.scheduling.models import ReasonCatalogue, TestRecord
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetObservation,
    DatasheetRecord,
    DatasheetRecordVersion,
    DatasheetSubmissionHistory,
    TestExecution,
    TestRetestRecord,
)
from app.modules.testing_execution.service import ExecutionService
from app.modules.testing_execution.submission_schemas import (
    DatasheetApproveRequest,
    DatasheetRecordVersionResponse,
    DatasheetReopenRequest,
    DatasheetReturnRequest,
    DatasheetSubmitRequest,
    FieldDiff,
    QualityVerificationRequest,
    QualityVerificationResponse,
    RetestInitiationRequest,
    RetestInitiationResponse,
    ReviewDatasheetDetailResponse,
    ReviewQueueItemResponse,
    ReviewQueueResponse,
    ReviewStage,
    TechnicalReviewDecision,
    TechnicalReviewDecisionRequest,
    TechnicalReviewDecisionResponse,
    TestReportApprovalResponse,
    VersionCalculationsDiff,
    VersionDiffResponse,
    VersionFieldValuesDiff,
    VersionObservationsDiff,
    VersionValidationDiff,
)
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

logger = logging.getLogger("app.testing_execution.submission")
__test__ = False


class SubmissionService:
    """Core domain service for submission, revision versioning, reviewer feedback and retest workflows."""

    @classmethod
    async def _is_user_supervisor_or_admin(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Determines if the user holds supervisor, quality/technical manager, or admin privileges."""
        from app.modules.testing_execution.service import ExecutionService

        return await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)

    @classmethod
    async def submit_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DatasheetSubmitRequest | None = None,
        is_supervisor: bool = False,
    ) -> DatasheetRecordVersionResponse:
        """Validates and locks datasheet, snapshots revision data, and enters Module 8 review queue."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord with row lock
        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        # Check technician authorization if execution exists
        if not is_supervisor and datasheet.execution_id:
            is_sup = await cls._is_user_supervisor_or_admin(db, tenant_id, user_id)
            if not is_sup:
                exec_stmt = select(TestExecution.technician_id).where(
                    TestExecution.id == datasheet.execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
                tech_id = (await db.execute(exec_stmt)).scalar()
                if tech_id and tech_id != user_id:
                    raise ForbiddenError("You are not authorized to submit this datasheet.")

        if datasheet.is_locked:
            raise ConflictError("Datasheet is already locked and submitted.")

        # 2. Optionally run AST formula calculation first, then execute pre-submission validation inline
        if payload and payload.auto_validate:
            await CalculationService.calculate_datasheet(
                db=db,
                tenant_id=tenant_id,
                datasheet_id=datasheet.id,
                user_id=user_id,
            )

        val_res = await CalculationService.validate_datasheet(
            db=db,
            tenant_id=tenant_id,
            datasheet_id=datasheet.id,
            user_id=user_id,
        )
        if not val_res.is_valid:
            error_details = "; ".join(e.message for e in val_res.blocking_errors)
            raise ValidationError(
                f"Datasheet has {len(val_res.blocking_errors)} blocking validation error(s): {error_details}"
            )

        now = datetime.now(UTC)
        prev_status = datasheet.status

        # 3. Gather Snapshots
        # Field values snapshot
        fvs_stmt = select(DatasheetFieldValue).where(
            DatasheetFieldValue.datasheet_record_id == datasheet.id,
            DatasheetFieldValue.tenant_id == tenant_id,
        )
        field_values = (await db.execute(fvs_stmt)).scalars().all()
        fv_snapshot = [
            {
                "parameter_id": fv.parameter_id,
                "text_value": fv.text_value,
                "numeric_value": float(fv.numeric_value) if fv.numeric_value is not None else None,
                "boolean_value": fv.boolean_value,
                "datetime_value": fv.datetime_value.isoformat() if fv.datetime_value else None,
                "json_value": fv.json_value,
                "unit_symbol": fv.unit_symbol,
                "is_calculated": fv.is_calculated,
                "is_out_of_range": fv.is_out_of_range,
                "out_of_range_reason": fv.out_of_range_reason,
            }
            for fv in field_values
        ]

        # Observations snapshot
        obs_stmt = select(DatasheetObservation).where(
            DatasheetObservation.datasheet_record_id == datasheet.id,
            DatasheetObservation.tenant_id == tenant_id,
        )
        observations = (await db.execute(obs_stmt)).scalars().all()
        obs_snapshot = [
            {
                "row_index": ob.row_index,
                "specimen_identifier": ob.specimen_identifier,
                "observation_data": ob.observation_data,
                "is_retest": ob.is_retest,
            }
            for ob in observations
        ]

        # Latest Calculation snapshot
        calc_stmt = (
            select(CalculationRecord)
            .where(
                CalculationRecord.datasheet_record_id == datasheet.id,
                CalculationRecord.tenant_id == tenant_id,
            )
            .order_by(CalculationRecord.calculated_at.desc())
        )
        latest_calc = (await db.execute(calc_stmt)).scalars().first()
        calc_snapshot = (
            {
                "calculation_record_id": str(latest_calc.id),
                "inputs": latest_calc.inputs,
                "outputs": latest_calc.outputs,
                "rounding_places": latest_calc.rounding_places,
                "status": latest_calc.status,
            }
            if latest_calc
            else None
        )

        # Validation snapshot
        val_snapshot = {
            "is_valid": val_res.is_valid,
            "blocking_errors": [e.model_dump() for e in val_res.blocking_errors],
            "warnings": [w.model_dump() for w in val_res.warnings],
            "out_of_range_action": val_res.out_of_range_action,
            "requires_supervisor_approval": val_res.requires_supervisor_approval,
        }

        # 4. Create Immutable DatasheetRecordVersion
        version_rec = DatasheetRecordVersion(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            version_number=datasheet.current_version_number,
            field_values_snapshot=fv_snapshot,
            observations_snapshot=obs_snapshot,
            calculations_snapshot=calc_snapshot,
            validation_snapshot=val_snapshot,
            submitted_by_user_id=user_id,
            submitted_at=now,
            submission_remarks=payload.remarks if payload else None,
        )
        db.add(version_rec)
        await db.flush()

        # 5. Update Datasheet Status & Lock
        datasheet.is_locked = True
        datasheet.status = "SUBMITTED"
        datasheet.submitted_at = now
        datasheet.submitted_by_user_id = user_id
        datasheet.version += 1
        datasheet.updated_at = now

        # 6. Append to Submission History
        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            datasheet_version_id=version_rec.id,
            action="SUBMIT",
            from_status=prev_status,
            to_status="SUBMITTED",
            action_by_user_id=user_id,
            action_timestamp=now,
            remarks=payload.remarks if payload else None,
        )
        db.add(history)

        # 7. Synchronize TestExecution & TestRecord
        exec_stmt = select(TestExecution).where(
            TestExecution.id == datasheet.execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if execution:
            execution.status = "COMPLETED"
            execution.completed_at = now

        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            test_record.status = "PENDING_REVIEW"

        await db.flush()
        if execution:
            await ExecutionService.sync_job_card_status(db, tenant_id, execution.job_card_id)

        # L8.12: Notify Technical Reviewer / Section Head of submitted datasheet
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="DATASHEET_SUBMITTED",
                title="Datasheet Submitted for Technical Review",
                message=f"Datasheet {str(datasheet.id)[:8].upper()} was submitted for technical review.",
                entity_type="DATASHEET",
                entity_id=datasheet.id,
                entity_reference=test_record.test_id_number
                if test_record
                else str(datasheet.id)[:8].upper(),
                action_url="/lab/notifications",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on submit_datasheet: %s", exc)

        return DatasheetRecordVersionResponse(
            id=version_rec.id,
            datasheet_record_id=datasheet.id,
            version_number=version_rec.version_number,
            field_values_snapshot=version_rec.field_values_snapshot,
            observations_snapshot=version_rec.observations_snapshot,
            calculations_snapshot=version_rec.calculations_snapshot,
            validation_snapshot=version_rec.validation_snapshot,
            submitted_by_user_id=version_rec.submitted_by_user_id,
            submitted_at=version_rec.submitted_at,
            submission_remarks=version_rec.submission_remarks,
        )

    @classmethod
    async def return_for_correction(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DatasheetReturnRequest,
        is_supervisor: bool = True,
    ) -> dict[str, Any]:
        """Reviewer returns submitted datasheet for correction, unlocking it and incrementing revision number."""
        await set_tenant_context(db, tenant_id)

        if not is_supervisor:
            raise ForbiddenError(
                "Only supervisors or authorized reviewers can return datasheets for correction."
            )

        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        if datasheet.status != "SUBMITTED":
            raise ConflictError(
                f"Datasheet cannot be returned in status '{datasheet.status}'. Must be 'SUBMITTED'."
            )

        # Validate reason (or pick default active RETURN_FOR_CORRECTION reason if omitted)
        if payload.reason_id is not None:
            reason_stmt = select(ReasonCatalogue).where(
                ReasonCatalogue.id == payload.reason_id,
                and_(
                    (ReasonCatalogue.tenant_id == tenant_id) | (ReasonCatalogue.tenant_id.is_(None))
                ),
            )
            reason = (await db.execute(reason_stmt)).scalars().first()
            if not reason:
                raise NotFoundError("Reason catalogue code not found.")
        else:
            reason_stmt = (
                select(ReasonCatalogue)
                .where(
                    ReasonCatalogue.category == "RETURN_FOR_CORRECTION",
                    and_(
                        (ReasonCatalogue.tenant_id == tenant_id)
                        | (ReasonCatalogue.tenant_id.is_(None))
                    ),
                )
                .order_by(ReasonCatalogue.created_at.asc())
            )
            reason = (await db.execute(reason_stmt)).scalars().first()
        resolved_reason_id = reason.id if reason else None

        now = datetime.now(UTC)
        prev_status = datasheet.status

        # Unlock and increment revision counter
        datasheet.is_locked = False
        datasheet.status = "RETURNED_FOR_CORRECTION"
        datasheet.current_version_number += 1
        datasheet.version += 1
        datasheet.updated_at = now

        # Append submission history
        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            action="RETURN_FOR_CORRECTION",
            from_status=prev_status,
            to_status="RETURNED_FOR_CORRECTION",
            action_by_user_id=user_id,
            action_timestamp=now,
            reason_id=resolved_reason_id,
            remarks=payload.remarks,
        )
        db.add(history)

        # Synchronize TestRecord and TestExecution so technician immediately sees returned work
        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            test_record.status = "RETURNED_FOR_CORRECTION"

        if datasheet.execution_id:
            exec_stmt = select(TestExecution).where(
                TestExecution.id == datasheet.execution_id,
                TestExecution.tenant_id == tenant_id,
            )
            execution = (await db.execute(exec_stmt)).scalars().first()
            if execution:
                execution.status = "IN_PROGRESS"
                execution.completed_at = None

        await db.flush()
        if datasheet.execution_id:
            exec_jc = (
                await db.execute(
                    select(TestExecution.job_card_id).where(
                        TestExecution.id == datasheet.execution_id,
                        TestExecution.tenant_id == tenant_id,
                    )
                )
            ).scalar()
            await ExecutionService.sync_job_card_status(db, tenant_id, exec_jc)

        # L8.12: Notify Technician when datasheet is returned for correction
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            target_ids = (
                [datasheet.submitted_by_user_id] if datasheet.submitted_by_user_id else None
            )
            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="DATASHEET_RETURNED",
                title="Datasheet Returned for Correction",
                message=f"Datasheet {str(datasheet.id)[:8].upper()} was returned: {payload.remarks}",
                entity_type="DATASHEET",
                entity_id=datasheet.id,
                entity_reference=test_record.test_id_number
                if test_record
                else str(datasheet.id)[:8].upper(),
                recipient_user_ids=target_ids,
                action_url="/lab/notifications",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on return_for_correction: %s", exc)

        return {
            "datasheet_id": datasheet.id,
            "status": datasheet.status,
            "current_version_number": datasheet.current_version_number,
            "version": datasheet.version,
            "is_locked": datasheet.is_locked,
            "returned_at": now,
        }

    @classmethod
    async def approve_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DatasheetApproveRequest | None = None,
        is_supervisor: bool = True,
    ) -> dict[str, Any]:
        """Technical Manager / Quality Manager / Admin approves datasheet and moves it to Ready-for-Report."""
        await set_tenant_context(db, tenant_id)

        if not is_supervisor:
            raise ForbiddenError(
                "Only Technical Managers, Quality Managers, Section Heads, or Lab Admins can approve datasheets."
            )

        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        if datasheet.status != "SUBMITTED":
            raise ConflictError(
                f"Datasheet cannot be approved in status '{datasheet.status}'. Must be 'SUBMITTED'."
            )

        now = datetime.now(UTC)
        prev_status = datasheet.status

        datasheet.is_locked = True
        datasheet.status = "APPROVED"
        datasheet.approved_at = now
        datasheet.approved_by_user_id = user_id
        datasheet.updated_at = now

        remarks_text = (
            payload.remarks
            if payload and payload.remarks
            else "Approved by Technical Manager for Report Generation"
        )
        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            action="APPROVE",
            from_status=prev_status,
            to_status="APPROVED",
            action_by_user_id=user_id,
            action_timestamp=now,
            remarks=remarks_text,
        )
        db.add(history)

        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            prev_tr_status = test_record.status
            test_record.status = "COMPLETED"
            from app.modules.scheduling.models import TestStatusHistory

            db.add(
                TestStatusHistory(
                    tenant_id=tenant_id,
                    test_record_id=test_record.id,
                    from_status=prev_tr_status,
                    to_status="COMPLETED",
                    changed_by_user_id=user_id,
                    reason=remarks_text,
                )
            )

        if datasheet.execution_id:
            exec_stmt = select(TestExecution).where(
                TestExecution.id == datasheet.execution_id,
                TestExecution.tenant_id == tenant_id,
            )
            execution = (await db.execute(exec_stmt)).scalars().first()
            if execution:
                execution.status = "COMPLETED"
                if not execution.completed_at:
                    execution.completed_at = now

        await db.flush()
        if datasheet.execution_id:
            exec_jc = (
                await db.execute(
                    select(TestExecution.job_card_id).where(
                        TestExecution.id == datasheet.execution_id,
                        TestExecution.tenant_id == tenant_id,
                    )
                )
            ).scalar()
            await ExecutionService.sync_job_card_status(db, tenant_id, exec_jc)
        try:
            from app.modules.billing.invoice_service import InvoiceService

            tr_inward_id = (
                await db.execute(
                    select(TestRecord.inward_entry_id).where(
                        TestRecord.id == datasheet.test_record_id,
                        TestRecord.tenant_id == tenant_id,
                    )
                )
            ).scalar()
            if tr_inward_id:
                async with db.begin_nested():
                    await InvoiceService.auto_assemble_for_trigger(
                        db,
                        tenant_id,
                        user_id,
                        trigger_stage="ON_TEST_COMPLETED",
                        inward_entry_id=tr_inward_id,
                    )
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Non-fatal automated billing trigger error: %s", exc
            )

        # L8.12: Notify Quality Manager when datasheet is approved in technical review
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="TECHNICAL_REVIEW_APPROVED",
                title="Technical Review Approved — Pending Quality Verification",
                message=f"Datasheet {str(datasheet.id)[:8].upper()} passed technical review.",
                entity_type="DATASHEET",
                entity_id=datasheet.id,
                entity_reference=test_record.test_id_number
                if test_record
                else str(datasheet.id)[:8].upper(),
                action_url="/lab/notifications",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on approve_datasheet: %s", exc)

        return {
            "datasheet_id": datasheet.id,
            "status": datasheet.status,
            "test_record_id": datasheet.test_record_id,
            "approved_at": now,
            "approved_by_user_id": user_id,
        }

    @classmethod
    async def technical_review_decision(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: TechnicalReviewDecisionRequest,
        is_supervisor: bool = True,
    ) -> TechnicalReviewDecisionResponse:
        """Technical Reviewer decision on submitted datasheet: APPROVE, RETURN_FOR_CORRECTION, or REQUEST_CLARIFICATION.

        Enforces segregation of duties: reviewer cannot be the original submitter.
        """
        await set_tenant_context(db, tenant_id)

        if not is_supervisor:
            raise ForbiddenError(
                "Only Technical Managers, Section Heads, or Lab Administrators can perform technical review decisions."
            )

        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        # Must be in SUBMITTED status for technical review
        if datasheet.status != "SUBMITTED":
            raise ConflictError(
                f"Datasheet cannot be reviewed in status '{datasheet.status}'. Must be 'SUBMITTED'."
            )

        # Segregation of duties: reviewer cannot be the submitter (bypassed only for Lab Admin)
        from app.modules.access_control.dependencies import is_tenant_lab_admin

        is_lab_admin = await is_tenant_lab_admin(db, tenant_id, user_id)
        if (
            not is_lab_admin
            and datasheet.submitted_by_user_id
            and datasheet.submitted_by_user_id == user_id
        ):
            raise ForbiddenError(
                "Segregation of duties violation: You cannot review a datasheet you submitted."
            )

        now = datetime.now(UTC)
        prev_status = datasheet.status

        # Resolve reason if provided or required
        resolved_reason_id = payload.reason_id
        if payload.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION:
            if resolved_reason_id is None:
                # Pick default active RETURN_FOR_CORRECTION reason
                reason_stmt = (
                    select(ReasonCatalogue)
                    .where(
                        ReasonCatalogue.category == "RETURN_FOR_CORRECTION",
                        and_(
                            (ReasonCatalogue.tenant_id == tenant_id)
                            | (ReasonCatalogue.tenant_id.is_(None))
                        ),
                    )
                    .order_by(ReasonCatalogue.created_at.asc())
                )
                reason = (await db.execute(reason_stmt)).scalars().first()
                resolved_reason_id = reason.id if reason else None
            else:
                # Validate provided reason
                reason_stmt = select(ReasonCatalogue).where(
                    ReasonCatalogue.id == resolved_reason_id,
                    and_(
                        (ReasonCatalogue.tenant_id == tenant_id)
                        | (ReasonCatalogue.tenant_id.is_(None))
                    ),
                )
                reason = (await db.execute(reason_stmt)).scalars().first()
                if not reason:
                    raise NotFoundError("Reason catalogue code not found.")

        if payload.decision == TechnicalReviewDecision.APPROVE:
            # Approve: lock and move to APPROVED (ready for Quality Verification)
            datasheet.is_locked = True
            datasheet.status = "APPROVED"
            datasheet.approved_at = now
            datasheet.approved_by_user_id = user_id
            datasheet.updated_at = now

            remarks_text = (
                payload.remarks
                if payload and payload.remarks
                else "Approved by Technical Reviewer for Quality Verification"
            )
            history_action = "TECHNICAL_REVIEW_APPROVE"

        elif payload.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION:
            # Return for correction: unlock, increment version, return to technician
            datasheet.is_locked = False
            datasheet.status = "RETURNED_FOR_CORRECTION"
            datasheet.current_version_number += 1
            datasheet.version += 1
            datasheet.updated_at = now

            remarks_text = payload.remarks or "Returned for correction by Technical Reviewer"
            history_action = "TECHNICAL_REVIEW_RETURN"

        elif payload.decision == TechnicalReviewDecision.REQUEST_CLARIFICATION:
            # Request clarification: keep locked but mark status for clarification
            datasheet.status = "CLARIFICATION_REQUESTED"
            datasheet.updated_at = now

            remarks_text = payload.remarks or "Clarification requested by Technical Reviewer"
            history_action = "TECHNICAL_REVIEW_CLARIFICATION"

        else:
            raise ValidationError(f"Unknown technical review decision: {payload.decision}")

        # Append submission history
        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            action=history_action,
            from_status=prev_status,
            to_status=datasheet.status,
            action_by_user_id=user_id,
            action_timestamp=now,
            reason_id=resolved_reason_id,
            remarks=remarks_text,
        )
        db.add(history)

        # Synchronize TestRecord and TestExecution
        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            if payload.decision == TechnicalReviewDecision.APPROVE:
                test_record.status = "COMPLETED"
            elif payload.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION:
                test_record.status = "RETURNED_FOR_CORRECTION"
            elif payload.decision == TechnicalReviewDecision.REQUEST_CLARIFICATION:
                test_record.status = "CLARIFICATION_REQUESTED"

        if datasheet.execution_id:
            exec_stmt = select(TestExecution).where(
                TestExecution.id == datasheet.execution_id,
                TestExecution.tenant_id == tenant_id,
            )
            execution = (await db.execute(exec_stmt)).scalars().first()
            if execution:
                if payload.decision == TechnicalReviewDecision.APPROVE:
                    execution.status = "COMPLETED"
                    if not execution.completed_at:
                        execution.completed_at = now
                elif payload.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION:
                    execution.status = "IN_PROGRESS"
                    execution.completed_at = None
                # For CLARIFICATION_REQUESTED, execution stays as-is (completed but awaiting clarification)

        await db.flush()
        if datasheet.execution_id:
            exec_jc = (
                await db.execute(
                    select(TestExecution.job_card_id).where(
                        TestExecution.id == datasheet.execution_id,
                        TestExecution.tenant_id == tenant_id,
                    )
                )
            ).scalar()
            await ExecutionService.sync_job_card_status(db, tenant_id, exec_jc)
        if payload.decision == TechnicalReviewDecision.APPROVE:
            try:
                from app.modules.billing.invoice_service import InvoiceService

                tr_inward_id = (
                    await db.execute(
                        select(TestRecord.inward_entry_id).where(
                            TestRecord.id == datasheet.test_record_id,
                            TestRecord.tenant_id == tenant_id,
                        )
                    )
                ).scalar()
                if tr_inward_id:
                    async with db.begin_nested():
                        await InvoiceService.auto_assemble_for_trigger(
                            db,
                            tenant_id,
                            user_id,
                            trigger_stage="ON_TEST_COMPLETED",
                            inward_entry_id=tr_inward_id,
                        )
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "Non-fatal automated billing trigger error: %s", exc
                )

        # L8.12: Notify Quality Manager or Technician after technical review decision
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            if payload.decision == TechnicalReviewDecision.APPROVE:
                await NotificationEscalationService.dispatch_event_notification(
                    db=db,
                    tenant_id=tenant_id,
                    event_code="TECHNICAL_REVIEW_APPROVED",
                    title="Technical Review Approved — Pending Quality Verification",
                    message=f"Datasheet {str(datasheet.id)[:8].upper()} passed technical review.",
                    entity_type="DATASHEET",
                    entity_id=datasheet.id,
                    entity_reference=test_record.test_id_number
                    if test_record
                    else str(datasheet.id)[:8].upper(),
                    action_url="/lab/notifications",
                )
            elif payload.decision == TechnicalReviewDecision.RETURN_FOR_CORRECTION:
                target_ids = (
                    [datasheet.submitted_by_user_id] if datasheet.submitted_by_user_id else None
                )
                await NotificationEscalationService.dispatch_event_notification(
                    db=db,
                    tenant_id=tenant_id,
                    event_code="DATASHEET_RETURNED",
                    title="Datasheet Returned by Technical Reviewer",
                    message=f"Datasheet {str(datasheet.id)[:8].upper()} returned: {remarks_text}",
                    entity_type="DATASHEET",
                    entity_id=datasheet.id,
                    entity_reference=test_record.test_id_number
                    if test_record
                    else str(datasheet.id)[:8].upper(),
                    recipient_user_ids=target_ids,
                    action_url="/lab/notifications",
                )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on technical_review_decision: %s", exc)

        return TechnicalReviewDecisionResponse(
            datasheet_id=datasheet.id,
            decision=payload.decision,
            status=datasheet.status,
            version=datasheet.current_version_number,
            is_locked=datasheet.is_locked,
            action_by_user_id=user_id,
            action_timestamp=now,
            remarks=payload.remarks,
        )

    @classmethod
    async def reopen_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DatasheetReopenRequest,
        is_supervisor: bool = True,
    ) -> dict[str, Any]:
        """Supervisor reopens approved or submitted datasheet for amendment."""
        await set_tenant_context(db, tenant_id)

        if not is_supervisor:
            raise ForbiddenError("Only supervisors or authorized reviewers can reopen datasheets.")

        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        if datasheet.status not in ("APPROVED", "SUBMITTED"):
            raise ConflictError(f"Datasheet in status '{datasheet.status}' cannot be reopened.")

        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            and_((ReasonCatalogue.tenant_id == tenant_id) | (ReasonCatalogue.tenant_id.is_(None))),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise NotFoundError("Reason catalogue code not found.")

        now = datetime.now(UTC)
        prev_status = datasheet.status

        datasheet.is_locked = False
        datasheet.status = "REOPENED"
        datasheet.current_version_number += 1
        datasheet.version += 1
        datasheet.updated_at = now

        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            action="REOPEN",
            from_status=prev_status,
            to_status="REOPENED",
            action_by_user_id=user_id,
            action_timestamp=now,
            reason_id=payload.reason_id,
            remarks=payload.remarks,
        )
        db.add(history)

        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            test_record.status = "REOPENED"

        if datasheet.execution_id:
            exec_stmt = select(TestExecution).where(
                TestExecution.id == datasheet.execution_id,
                TestExecution.tenant_id == tenant_id,
            )
            execution = (await db.execute(exec_stmt)).scalars().first()
            if execution:
                execution.status = "IN_PROGRESS"
                execution.completed_at = None

        await db.flush()
        if datasheet.execution_id:
            exec_jc = (
                await db.execute(
                    select(TestExecution.job_card_id).where(
                        TestExecution.id == datasheet.execution_id,
                        TestExecution.tenant_id == tenant_id,
                    )
                )
            ).scalar()
            await ExecutionService.sync_job_card_status(db, tenant_id, exec_jc)

        return {
            "datasheet_id": datasheet.id,
            "status": datasheet.status,
            "current_version_number": datasheet.current_version_number,
            "version": datasheet.version,
            "is_locked": datasheet.is_locked,
            "reopened_at": now,
        }

    @classmethod
    async def get_review_queue(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        section_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        stage: str | None = None,
    ) -> ReviewQueueResponse:
        """Module 8 & Technical Manager Queue: Lists datasheets for review, returned items, or approved items ready for report.

        Stage filtering:
        - TECHNICAL_REVIEW: shows datasheets with status SUBMITTED (awaiting technical review)
        - QUALITY_VERIFICATION: shows datasheets with status APPROVED (awaiting quality verification)
        """
        await set_tenant_context(db, tenant_id)

        # Determine status filter based on stage if provided
        if stage:
            stage_upper = stage.strip().upper()
            if stage_upper == "TECHNICAL_REVIEW":
                norm_filter = "SUBMITTED"
            elif stage_upper == "QUALITY_VERIFICATION":
                norm_filter = "APPROVED"
            else:
                norm_filter = (status_filter or "SUBMITTED").strip().upper()
        else:
            norm_filter = (status_filter or "SUBMITTED").strip().upper()

        conditions = [DatasheetRecord.tenant_id == tenant_id]
        if norm_filter == "ALL":
            conditions.append(
                DatasheetRecord.status.in_(
                    ["SUBMITTED", "RETURNED_FOR_CORRECTION", "APPROVED", "QUALITY_VERIFIED"]
                )
            )
        else:
            conditions.append(DatasheetRecord.status == norm_filter)

        # Count total
        count_stmt = (
            select(func.count(DatasheetRecord.id))
            .join(TestRecord, TestRecord.id == DatasheetRecord.test_record_id)
            .where(and_(*conditions))
        )
        if section_id:
            count_stmt = count_stmt.where(TestRecord.section_id == section_id)
        total_count = (await db.execute(count_stmt)).scalar() or 0

        # Query items
        query = (
            select(
                DatasheetRecord,
                TestRecord,
                DatasheetTemplate.name.label("template_name"),
                User.email.label("submitted_by_email"),
            )
            .join(TestRecord, TestRecord.id == DatasheetRecord.test_record_id)
            .join(DatasheetTemplate, DatasheetTemplate.id == DatasheetRecord.template_id)
            .outerjoin(User, User.id == DatasheetRecord.submitted_by_user_id)
            .where(and_(*conditions))
        )
        if section_id:
            query = query.where(TestRecord.section_id == section_id)

        query = (
            query.order_by(DatasheetRecord.updated_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await db.execute(query)).all()

        # Batch enrich test names, samples, customers, field values, and calculation results
        ds_ids = [ds.id for ds, _, _, _ in rows]
        tr_ids = [tr.id for _, tr, _, _ in rows]

        from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
        from app.modules.customers.models import Customer
        from app.modules.inward.models import InwardEntry, Sample
        from app.modules.scheduling.models import TestRecordSample
        from app.modules.testing_execution.datasheet_service import DatasheetService
        from app.modules.testing_execution.models import TestResultRecord

        test_meta_by_lab_test: dict[uuid.UUID, tuple[str, str]] = {}
        lab_test_ids = list({tr.lab_test_id for _, tr, _, _ in rows if tr.lab_test_id})
        if lab_test_ids:
            mt_rows = (
                await db.execute(
                    select(LaboratoryEnabledTest.id, MasterTest.code, MasterTest.name)
                    .join(MasterTest, MasterTest.id == LaboratoryEnabledTest.master_test_id)
                    .where(LaboratoryEnabledTest.id.in_(lab_test_ids))
                )
            ).all()
            for lt_id, mt_code, mt_name in mt_rows:
                test_meta_by_lab_test[lt_id] = (mt_code, mt_name)

        sample_by_tr: dict[uuid.UUID, str] = {}
        if tr_ids:
            s_rows = (
                await db.execute(
                    select(TestRecordSample.test_record_id, Sample.sample_number)
                    .join(Sample, Sample.id == TestRecordSample.sample_id)
                    .where(TestRecordSample.test_record_id.in_(tr_ids))
                )
            ).all()
            for tr_id, s_num in s_rows:
                if tr_id not in sample_by_tr:
                    sample_by_tr[tr_id] = s_num

        inward_ids = list({tr.inward_entry_id for _, tr, _, _ in rows if tr.inward_entry_id})
        cust_by_inward: dict[uuid.UUID, str] = {}
        if inward_ids:
            c_rows = (
                await db.execute(
                    select(InwardEntry.id, Customer.organization_name, Customer.name)
                    .join(Customer, Customer.id == InwardEntry.customer_id)
                    .where(InwardEntry.id.in_(inward_ids))
                )
            ).all()
            for inw_id, org_nm, disp_nm in c_rows:
                cust_by_inward[inw_id] = org_nm or disp_nm

        fvs_by_ds: dict[uuid.UUID, list[DatasheetFieldValue]] = {}
        obs_cnt_by_ds: dict[uuid.UUID, int] = {}
        res_by_tr: dict[uuid.UUID, TestResultRecord] = {}
        hist_by_ds: dict[uuid.UUID, list[DatasheetSubmissionHistory]] = {}

        if ds_ids:
            all_fvs = (
                (
                    await db.execute(
                        select(DatasheetFieldValue).where(
                            DatasheetFieldValue.datasheet_record_id.in_(ds_ids),
                            DatasheetFieldValue.tenant_id == tenant_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            for fv in all_fvs:
                fvs_by_ds.setdefault(fv.datasheet_record_id, []).append(fv)

            obs_rows = (
                await db.execute(
                    select(
                        DatasheetObservation.datasheet_record_id,
                        func.count(DatasheetObservation.id),
                    )
                    .where(
                        DatasheetObservation.datasheet_record_id.in_(ds_ids),
                        DatasheetObservation.tenant_id == tenant_id,
                    )
                    .group_by(DatasheetObservation.datasheet_record_id)
                )
            ).all()
            for ds_id, cnt in obs_rows:
                obs_cnt_by_ds[ds_id] = cnt

            hist_rows = (
                (
                    await db.execute(
                        select(DatasheetSubmissionHistory)
                        .where(
                            DatasheetSubmissionHistory.datasheet_record_id.in_(ds_ids),
                            DatasheetSubmissionHistory.tenant_id == tenant_id,
                        )
                        .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
                    )
                )
                .scalars()
                .all()
            )
            for h in hist_rows:
                hist_by_ds.setdefault(h.datasheet_record_id, []).append(h)

        if tr_ids:
            tr_res_rows = (
                (
                    await db.execute(
                        select(TestResultRecord)
                        .where(
                            TestResultRecord.test_record_id.in_(tr_ids),
                            TestResultRecord.tenant_id == tenant_id,
                        )
                        .order_by(TestResultRecord.created_at.desc())
                    )
                )
                .scalars()
                .all()
            )
            for rr in tr_res_rows:
                if rr.test_record_id not in res_by_tr:
                    res_by_tr[rr.test_record_id] = rr

        submitter_ids = list(
            {ds.submitted_by_user_id for ds, _, _, _ in rows if ds.submitted_by_user_id}
        )
        name_by_user: dict[uuid.UUID, str] = {}
        if submitter_ids:
            u_rows = (
                await db.execute(
                    select(UserTenantMembership.user_id, EmployeeProfile.full_name)
                    .join(EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id)
                    .where(
                        UserTenantMembership.user_id.in_(submitter_ids),
                        UserTenantMembership.tenant_id == tenant_id,
                    )
                )
            ).all()
            for u_id, full_name in u_rows:
                name_by_user[u_id] = full_name

        # Map TestRecord -> JobCard -> TestReport so UI can launch Report Generation cleanly
        from app.modules.reports.models import TestReport
        from app.modules.scheduling.models import JobCard, JobCardItem

        jc_by_tr: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
        report_by_jc: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
        if tr_ids:
            jc_rows = (
                await db.execute(
                    select(JobCardItem.test_record_id, JobCard.id, JobCard.job_card_number)
                    .join(JobCard, JobCard.id == JobCardItem.job_card_id)
                    .where(
                        JobCardItem.test_record_id.in_(tr_ids),
                        JobCardItem.tenant_id == tenant_id,
                    )
                )
            ).all()
            for tr_id, jc_id, jc_num in jc_rows:
                if tr_id not in jc_by_tr:
                    jc_by_tr[tr_id] = (jc_id, jc_num)

            jc_ids = list({jc_id for jc_id, _ in jc_by_tr.values()})
            if jc_ids:
                rpt_rows = (
                    await db.execute(
                        select(TestReport.job_card_id, TestReport.id, TestReport.report_number)
                        .where(
                            TestReport.job_card_id.in_(jc_ids),
                            TestReport.tenant_id == tenant_id,
                        )
                        .order_by(TestReport.generated_at.desc().nullslast())
                    )
                ).all()
                for jc_id, rpt_id, rpt_num in rpt_rows:
                    if jc_id not in report_by_jc:
                        report_by_jc[jc_id] = (rpt_id, rpt_num)

        items: list[ReviewQueueItemResponse] = []
        for ds, tr, tpl_name, user_email in rows:
            t_code, t_name = test_meta_by_lab_test.get(tr.lab_test_id, (None, None))
            (
                f_master,
                f_ver,
                out_u,
            ) = await DatasheetService.resolve_effective_formula_for_test_record(
                db=db,
                tenant_id=tenant_id,
                test_record=tr,
                sync_if_unlocked=False,
                datasheet_locked=ds.is_locked,
            )
            fv_list = fvs_by_ds.get(ds.id, [])
            res_rec = res_by_tr.get(tr.id)
            calc_val_str: str | None = None
            if res_rec and (res_rec.formatted_result or res_rec.result_value is not None):
                calc_val_str = res_rec.formatted_result or str(res_rec.result_value)
            else:
                for fv in fv_list:
                    if fv.is_calculated and (fv.numeric_value is not None or fv.text_value):
                        calc_val_str = (
                            str(fv.numeric_value) if fv.numeric_value is not None else fv.text_value
                        )
                        break

            summary_list = [
                {
                    "parameter_id": fv.parameter_id,
                    "value": (
                        str(fv.numeric_value)
                        if fv.numeric_value is not None
                        else (
                            fv.text_value
                            if fv.text_value is not None
                            else (
                                "Yes"
                                if fv.boolean_value
                                else "No"
                                if fv.boolean_value is False
                                else ""
                            )
                        )
                    ),
                    "unit_symbol": fv.unit_symbol or "",
                    "is_calculated": fv.is_calculated,
                }
                for fv in fv_list
            ]

            ret_rem = None
            app_rem = None
            for h in hist_by_ds.get(ds.id, []):
                if not ret_rem and h.action == "RETURN_FOR_CORRECTION":
                    ret_rem = h.remarks
                if not app_rem and h.action == "APPROVE":
                    app_rem = h.remarks

            # Determine stage based on datasheet status
            stage_value = None
            if ds.status == "SUBMITTED":
                stage_value = ReviewStage.TECHNICAL_REVIEW
            elif ds.status == "APPROVED":
                stage_value = ReviewStage.QUALITY_VERIFICATION

            items.append(
                ReviewQueueItemResponse(
                    datasheet_id=ds.id,
                    test_record_id=ds.test_record_id,
                    test_id_number=tr.test_id_number,
                    template_name=tpl_name,
                    version_number=ds.current_version_number,
                    status=ds.status,
                    submitted_by_user_id=ds.submitted_by_user_id or uuid.UUID(int=0),
                    submitted_by_email=user_email,
                    submitted_at=ds.submitted_at or ds.created_at,
                    requires_supervisor_approval=False,
                    test_name=t_name,
                    test_code=t_code,
                    sample_reference=sample_by_tr.get(tr.id),
                    customer_name=cust_by_inward.get(tr.inward_entry_id)
                    if tr.inward_entry_id
                    else None,
                    technician_name=(
                        name_by_user.get(ds.submitted_by_user_id)
                        if ds.submitted_by_user_id
                        else None
                    )
                    or user_email,
                    formula_name=f_master.name if f_master else None,
                    formula_expression=f_ver.expression if f_ver else None,
                    calculated_result=calc_val_str,
                    calculated_unit=out_u or (res_rec.unit_symbol if res_rec else None),
                    field_values_summary=summary_list,
                    observations_count=obs_cnt_by_ds.get(ds.id, 0),
                    return_remarks=ret_rem,
                    approval_remarks=app_rem,
                    approved_at=ds.approved_at,
                    stage=stage_value,
                    job_card_id=jc_by_tr[tr.id][0] if tr.id in jc_by_tr else None,
                    job_card_number=jc_by_tr[tr.id][1] if tr.id in jc_by_tr else None,
                    existing_report_id=(
                        report_by_jc[jc_by_tr[tr.id][0]][0]
                        if tr.id in jc_by_tr and jc_by_tr[tr.id][0] in report_by_jc
                        else None
                    ),
                    existing_report_number=(
                        report_by_jc[jc_by_tr[tr.id][0]][1]
                        if tr.id in jc_by_tr and jc_by_tr[tr.id][0] in report_by_jc
                        else None
                    ),
                )
            )

        return ReviewQueueResponse(
            items=items,
            total_count=total_count,
            page=page,
            page_size=page_size,
        )

    @classmethod
    async def get_review_datasheet_detail(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
    ) -> ReviewDatasheetDetailResponse:
        """Loads complete inspection view of a datasheet for Technical Manager / Lab Admin."""
        from app.modules.testing_execution.datasheet_service import DatasheetService
        from app.modules.testing_execution.models import TestResultRecord
        from app.modules.testing_execution.submission_schemas import (
            DatasheetSubmissionHistoryResponse,
        )

        schema = await DatasheetService.get_datasheet_render_schema(db, tenant_id, datasheet_id)

        tr_res = (
            (
                await db.execute(
                    select(TestResultRecord)
                    .where(
                        TestResultRecord.test_record_id == schema.test_record_id,
                        TestResultRecord.tenant_id == tenant_id,
                    )
                    .order_by(TestResultRecord.created_at.desc())
                )
            )
            .scalars()
            .first()
        )

        calc_str: str | None = None
        if tr_res and (tr_res.formatted_result or tr_res.result_value is not None):
            calc_str = tr_res.formatted_result or str(tr_res.result_value)
        else:
            for fv in schema.field_values:
                if fv.is_calculated:
                    calc_str = (
                        str(fv.numeric_value) if fv.numeric_value is not None else fv.text_value
                    )
                    break

        hist_rows = (
            await db.execute(
                select(DatasheetSubmissionHistory, User.email, ReasonCatalogue.title)
                .outerjoin(User, User.id == DatasheetSubmissionHistory.action_by_user_id)
                .outerjoin(
                    ReasonCatalogue, ReasonCatalogue.id == DatasheetSubmissionHistory.reason_id
                )
                .where(
                    DatasheetSubmissionHistory.datasheet_record_id == datasheet_id,
                    DatasheetSubmissionHistory.tenant_id == tenant_id,
                )
                .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
            )
        ).all()

        hist_items = [
            DatasheetSubmissionHistoryResponse(
                id=h.id,
                action=h.action,
                from_status=h.from_status,
                to_status=h.to_status,
                action_by_user_id=h.action_by_user_id,
                action_by_email=u_email,
                action_timestamp=h.action_timestamp,
                reason_id=h.reason_id,
                reason_title=r_title,
                remarks=h.remarks,
            )
            for h, u_email, r_title in hist_rows
        ]

        return ReviewDatasheetDetailResponse(
            datasheet_id=schema.datasheet_id,
            test_record_id=schema.test_record_id,
            execution_id=schema.execution_id,
            test_id_number=schema.test_id_number or "-",
            test_name=schema.test_name,
            test_code=schema.test_code,
            sample_reference=schema.sample_reference,
            customer_name=schema.customer_name,
            status=schema.status,
            version=schema.version,
            is_locked=schema.is_locked,
            template_name=schema.template_name,
            formula_code=schema.formula_code,
            formula_name=schema.formula_name,
            formula_expression=schema.formula_expression,
            output_unit_symbol=schema.output_unit_symbol,
            calculated_result=calc_str,
            parameters=schema.parameters,
            field_values=[fv.model_dump() for fv in schema.field_values],
            observations=[ob.model_dump() for ob in schema.observations],
            submission_history=hist_items,
            submitted_at=schema.submitted_at,
            approved_at=schema.approved_at,
        )

    @classmethod
    async def get_datasheet_versions(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
    ) -> list[DatasheetRecordVersionResponse]:
        """Lists all immutable snapshots across versions for a datasheet."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(DatasheetRecordVersion)
            .where(
                DatasheetRecordVersion.datasheet_record_id == datasheet_id,
                DatasheetRecordVersion.tenant_id == tenant_id,
            )
            .order_by(DatasheetRecordVersion.version_number.desc())
        )
        versions = (await db.execute(stmt)).scalars().all()
        return [DatasheetRecordVersionResponse.model_validate(v) for v in versions]

    @classmethod
    async def get_version_snapshot(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        version_number: int,
    ) -> DatasheetRecordVersionResponse:
        """Retrieves exact historical revision snapshot."""
        await set_tenant_context(db, tenant_id)

        stmt = select(DatasheetRecordVersion).where(
            DatasheetRecordVersion.datasheet_record_id == datasheet_id,
            DatasheetRecordVersion.version_number == version_number,
            DatasheetRecordVersion.tenant_id == tenant_id,
        )
        version_rec = (await db.execute(stmt)).scalars().first()
        if not version_rec:
            raise NotFoundError(f"Version {version_number} not found for datasheet {datasheet_id}.")
        return DatasheetRecordVersionResponse.model_validate(version_rec)

    @classmethod
    async def compare_versions(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        version_a: int,
        version_b: int,
    ) -> VersionDiffResponse:
        """Compare two datasheet versions and return structured diff.

        Returns a comprehensive diff covering:
        - field_values_snapshot (parameter values, units, calculated flags)
        - observations_snapshot (specimen observations, tabular data)
        - calculations_snapshot (formula inputs, outputs, status)
        - validation_snapshot (validation errors, warnings, out-of-range status)

        Args:
            db: Database session
            tenant_id: Tenant ID for RLS isolation
            datasheet_id: Datasheet record ID
            version_a: First version number (older/baseline)
            version_b: Second version number (newer/comparison)

        Returns:
            VersionDiffResponse with structured field-level differences
        """
        await set_tenant_context(db, tenant_id)

        # Validate datasheet exists
        ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(ds_stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError(f"Datasheet {datasheet_id} not found.")

        # Load both versions
        v_a_stmt = select(DatasheetRecordVersion).where(
            DatasheetRecordVersion.datasheet_record_id == datasheet_id,
            DatasheetRecordVersion.version_number == version_a,
            DatasheetRecordVersion.tenant_id == tenant_id,
        )
        v_b_stmt = select(DatasheetRecordVersion).where(
            DatasheetRecordVersion.datasheet_record_id == datasheet_id,
            DatasheetRecordVersion.version_number == version_b,
            DatasheetRecordVersion.tenant_id == tenant_id,
        )

        version_a_rec = (await db.execute(v_a_stmt)).scalars().first()
        version_b_rec = (await db.execute(v_b_stmt)).scalars().first()

        if not version_a_rec:
            raise NotFoundError(f"Version {version_a} not found for datasheet {datasheet_id}.")
        if not version_b_rec:
            raise NotFoundError(f"Version {version_b} not found for datasheet {datasheet_id}.")

        # Perform diffs for each snapshot type
        field_values_diff = cls._diff_field_values(
            version_a_rec.field_values_snapshot, version_b_rec.field_values_snapshot
        )
        observations_diff = cls._diff_observations(
            version_a_rec.observations_snapshot, version_b_rec.observations_snapshot
        )
        calculations_diff = cls._diff_calculations(
            version_a_rec.calculations_snapshot, version_b_rec.calculations_snapshot
        )
        validation_diff = cls._diff_validation(
            version_a_rec.validation_snapshot, version_b_rec.validation_snapshot
        )

        # Build summary
        summary = {
            "total_changes": (
                len(field_values_diff.added)
                + len(field_values_diff.removed)
                + len(field_values_diff.modified)
                + len(observations_diff.added)
                + len(observations_diff.removed)
                + len(observations_diff.modified)
                + len(calculations_diff.added)
                + len(calculations_diff.removed)
                + len(calculations_diff.modified)
                + len(validation_diff.added)
                + len(validation_diff.removed)
                + len(validation_diff.modified)
            ),
            "field_values_changes": len(field_values_diff.added)
            + len(field_values_diff.removed)
            + len(field_values_diff.modified),
            "observations_changes": len(observations_diff.added)
            + len(observations_diff.removed)
            + len(observations_diff.modified),
            "calculations_changes": len(calculations_diff.added)
            + len(calculations_diff.removed)
            + len(calculations_diff.modified),
            "validation_changes": len(validation_diff.added)
            + len(validation_diff.removed)
            + len(validation_diff.modified),
        }

        return VersionDiffResponse(
            datasheet_id=datasheet_id,
            version_a=version_a,
            version_b=version_b,
            version_a_timestamp=version_a_rec.submitted_at,
            version_b_timestamp=version_b_rec.submitted_at,
            version_a_submitted_by=version_a_rec.submitted_by_user_id,
            version_b_submitted_by=version_b_rec.submitted_by_user_id,
            field_values_diff=field_values_diff,
            observations_diff=observations_diff,
            calculations_diff=calculations_diff,
            validation_diff=validation_diff,
            summary=summary,
        )

    @classmethod
    def _diff_field_values(
        cls,
        snapshot_a: list[dict[str, Any]],
        snapshot_b: list[dict[str, Any]],
    ) -> VersionFieldValuesDiff:
        """Diff two field_values_snapshot arrays."""
        # Index by parameter_id for comparison
        a_by_param = {item.get("parameter_id"): item for item in snapshot_a}
        b_by_param = {item.get("parameter_id"): item for item in snapshot_b}

        all_params = set(a_by_param.keys()) | set(b_by_param.keys())

        added: list[FieldDiff] = []
        removed: list[FieldDiff] = []
        modified: list[FieldDiff] = []

        for param_id in all_params:
            item_a = a_by_param.get(param_id)
            item_b = b_by_param.get(param_id)

            if item_a is None:
                # Added in version B
                added.append(
                    FieldDiff(
                        field_path=f"field_values.{param_id}",
                        field_name=f"Parameter {param_id}",
                        version_a_value=None,
                        version_b_value=item_b,
                        diff_type="ADDED",
                        severity="INFO",
                    )
                )
            elif item_b is None:
                # Removed in version B
                removed.append(
                    FieldDiff(
                        field_path=f"field_values.{param_id}",
                        field_name=f"Parameter {param_id}",
                        version_a_value=item_a,
                        version_b_value=None,
                        diff_type="REMOVED",
                        severity="WARNING",
                    )
                )
            else:
                # Compare individual fields within the parameter
                field_diffs = cls._diff_dict_items(
                    item_a,
                    item_b,
                    prefix=f"field_values.{param_id}",
                )
                for diff in field_diffs:
                    # Upgrade severity for critical fields
                    if diff.field_path.endswith(
                        (".numeric_value", ".is_out_of_range", ".out_of_range_reason")
                    ):
                        diff.severity = "CRITICAL"
                    elif diff.field_path.endswith((".unit_symbol", ".is_calculated")):
                        diff.severity = "WARNING"
                    modified.append(diff)

        return VersionFieldValuesDiff(added=added, removed=removed, modified=modified)

    @classmethod
    def _diff_observations(
        cls,
        snapshot_a: list[dict[str, Any]],
        snapshot_b: list[dict[str, Any]],
    ) -> VersionObservationsDiff:
        """Diff two observations_snapshot arrays by row_index."""
        a_by_row = {item.get("row_index"): item for item in snapshot_a}
        b_by_row = {item.get("row_index"): item for item in snapshot_b}

        all_rows = set(a_by_row.keys()) | set(b_by_row.keys())

        added: list[FieldDiff] = []
        removed: list[FieldDiff] = []
        modified: list[FieldDiff] = []

        for row_idx in all_rows:
            item_a = a_by_row.get(row_idx)
            item_b = b_by_row.get(row_idx)

            if item_a is None:
                added.append(
                    FieldDiff(
                        field_path=f"observations.{row_idx}",
                        field_name=f"Observation Row {row_idx}",
                        version_a_value=None,
                        version_b_value=item_b,
                        diff_type="ADDED",
                        severity="INFO",
                    )
                )
            elif item_b is None:
                removed.append(
                    FieldDiff(
                        field_path=f"observations.{row_idx}",
                        field_name=f"Observation Row {row_idx}",
                        version_a_value=item_a,
                        version_b_value=None,
                        diff_type="REMOVED",
                        severity="WARNING",
                    )
                )
            else:
                field_diffs = cls._diff_dict_items(
                    item_a,
                    item_b,
                    prefix=f"observations.{row_idx}",
                )
                for diff in field_diffs:
                    if diff.field_path.endswith(".observation_data"):
                        diff.severity = "CRITICAL"
                    elif diff.field_path.endswith(".specimen_identifier"):
                        diff.severity = "WARNING"
                    modified.append(diff)

        return VersionObservationsDiff(added=added, removed=removed, modified=modified)

    @classmethod
    def _diff_calculations(
        cls,
        snapshot_a: dict[str, Any] | None,
        snapshot_b: dict[str, Any] | None,
    ) -> VersionCalculationsDiff:
        """Diff two calculations_snapshot objects."""
        if snapshot_a is None and snapshot_b is None:
            return VersionCalculationsDiff()

        if snapshot_a is None:
            # All fields added in version B
            added = [
                FieldDiff(
                    field_path=f"calculations.{k}",
                    field_name=f"Calculation {k}",
                    version_a_value=None,
                    version_b_value=v,
                    diff_type="ADDED",
                    severity="CRITICAL" if k in ("inputs", "outputs", "status") else "INFO",
                )
                for k, v in (snapshot_b or {}).items()
            ]
            return VersionCalculationsDiff(added=added)

        if snapshot_b is None:
            # All fields removed in version B
            removed = [
                FieldDiff(
                    field_path=f"calculations.{k}",
                    field_name=f"Calculation {k}",
                    version_a_value=v,
                    version_b_value=None,
                    diff_type="REMOVED",
                    severity="CRITICAL" if k in ("inputs", "outputs", "status") else "WARNING",
                )
                for k, v in (snapshot_a or {}).items()
            ]
            return VersionCalculationsDiff(removed=removed)

        # Both exist, diff individual keys
        field_diffs = cls._diff_dict_items(snapshot_a, snapshot_b, prefix="calculations")
        for diff in field_diffs:
            if diff.field_path.endswith((".inputs", ".outputs", ".status")):
                diff.severity = "CRITICAL"
            elif diff.field_path.endswith(".rounding_places"):
                diff.severity = "WARNING"

        return VersionCalculationsDiff(
            added=[d for d in field_diffs if d.diff_type == "ADDED"],
            removed=[d for d in field_diffs if d.diff_type == "REMOVED"],
            modified=[d for d in field_diffs if d.diff_type == "MODIFIED"],
        )

    @classmethod
    def _diff_validation(
        cls,
        snapshot_a: dict[str, Any] | None,
        snapshot_b: dict[str, Any] | None,
    ) -> VersionValidationDiff:
        """Diff two validation_snapshot objects."""
        if snapshot_a is None and snapshot_b is None:
            return VersionValidationDiff()

        if snapshot_a is None:
            added = [
                FieldDiff(
                    field_path=f"validation.{k}",
                    field_name=f"Validation {k}",
                    version_a_value=None,
                    version_b_value=v,
                    diff_type="ADDED",
                    severity="CRITICAL" if k in ("is_valid", "blocking_errors") else "INFO",
                )
                for k, v in (snapshot_b or {}).items()
            ]
            return VersionValidationDiff(added=added)

        if snapshot_b is None:
            removed = [
                FieldDiff(
                    field_path=f"validation.{k}",
                    field_name=f"Validation {k}",
                    version_a_value=v,
                    version_b_value=None,
                    diff_type="REMOVED",
                    severity="CRITICAL" if k in ("is_valid", "blocking_errors") else "WARNING",
                )
                for k, v in (snapshot_a or {}).items()
            ]
            return VersionValidationDiff(removed=removed)

        field_diffs = cls._diff_dict_items(snapshot_a, snapshot_b, prefix="validation")
        for diff in field_diffs:
            if diff.field_path.endswith(
                (".is_valid", ".blocking_errors", ".warnings", ".out_of_range_action")
            ):
                diff.severity = "CRITICAL"
            elif diff.field_path.endswith(".requires_supervisor_approval"):
                diff.severity = "WARNING"

        return VersionValidationDiff(
            added=[d for d in field_diffs if d.diff_type == "ADDED"],
            removed=[d for d in field_diffs if d.diff_type == "REMOVED"],
            modified=[d for d in field_diffs if d.diff_type == "MODIFIED"],
        )

    @classmethod
    def _diff_dict_items(
        cls,
        dict_a: dict[str, Any],
        dict_b: dict[str, Any],
        prefix: str = "",
    ) -> list[FieldDiff]:
        """Recursively diff two dictionaries, returning list of FieldDiff."""
        diffs: list[FieldDiff] = []
        all_keys = set(dict_a.keys()) | set(dict_b.keys())

        for key in all_keys:
            path = f"{prefix}.{key}" if prefix else key
            val_a = dict_a.get(key)
            val_b = dict_b.get(key)

            if val_a is None:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=key,
                        version_a_value=None,
                        version_b_value=val_b,
                        diff_type="ADDED",
                        severity="INFO",
                    )
                )
            elif val_b is None:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=key,
                        version_a_value=val_a,
                        version_b_value=None,
                        diff_type="REMOVED",
                        severity="WARNING",
                    )
                )
            elif isinstance(val_a, dict) and isinstance(val_b, dict):
                # Recurse into nested dicts
                nested_diffs = cls._diff_dict_items(val_a, val_b, prefix=path)
                diffs.extend(nested_diffs)
            elif isinstance(val_a, list) and isinstance(val_b, list):
                # Diff lists by index
                list_diffs = cls._diff_lists(val_a, val_b, path)
                diffs.extend(list_diffs)
            elif val_a != val_b:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=key,
                        version_a_value=val_a,
                        version_b_value=val_b,
                        diff_type="MODIFIED",
                        severity="INFO",
                    )
                )

        return diffs

    @classmethod
    def _diff_lists(
        cls,
        list_a: list[Any],
        list_b: list[Any],
        prefix: str,
    ) -> list[FieldDiff]:
        """Diff two lists by index."""
        diffs: list[FieldDiff] = []
        max_len = max(len(list_a), len(list_b))

        for i in range(max_len):
            path = f"{prefix}[{i}]"
            val_a = list_a[i] if i < len(list_a) else None
            val_b = list_b[i] if i < len(list_b) else None

            if val_a is None:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=f"Index {i}",
                        version_a_value=None,
                        version_b_value=val_b,
                        diff_type="ADDED",
                        severity="INFO",
                    )
                )
            elif val_b is None:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=f"Index {i}",
                        version_a_value=val_a,
                        version_b_value=None,
                        diff_type="REMOVED",
                        severity="WARNING",
                    )
                )
            elif isinstance(val_a, dict) and isinstance(val_b, dict):
                nested_diffs = cls._diff_dict_items(val_a, val_b, prefix=path)
                diffs.extend(nested_diffs)
            elif val_a != val_b:
                diffs.append(
                    FieldDiff(
                        field_path=path,
                        field_name=f"Index {i}",
                        version_a_value=val_a,
                        version_b_value=val_b,
                        diff_type="MODIFIED",
                        severity="INFO",
                    )
                )

        return diffs

    @classmethod
    async def initiate_retest(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: RetestInitiationRequest,
    ) -> RetestInitiationResponse:
        """Initiates a full test retest or repeat observation linked to the original test record."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord and parent TestRecord
        stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        parent_test = (await db.execute(tr_stmt)).scalars().first()
        if not parent_test:
            raise NotFoundError("Parent test record not found.")

        # Validate reason
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            and_((ReasonCatalogue.tenant_id == tenant_id) | (ReasonCatalogue.tenant_id.is_(None))),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise NotFoundError("Reason catalogue code not found.")

        now = datetime.now(UTC)

        # Count existing retests for numbering suffix
        count_stmt = select(func.count(TestRetestRecord.id)).where(
            TestRetestRecord.original_test_record_id == parent_test.id,
            TestRetestRecord.tenant_id == tenant_id,
        )
        retest_count = (await db.execute(count_stmt)).scalar() or 0
        new_test_number = f"{parent_test.test_id_number}-R{retest_count + 1}"

        # 2. Create new TestRecord for the retest
        new_test = TestRecord(
            tenant_id=tenant_id,
            test_id_number=new_test_number,
            test_request_item_id=parent_test.test_request_item_id,
            inward_entry_id=parent_test.inward_entry_id,
            lab_test_id=parent_test.lab_test_id,
            section_id=parent_test.section_id,
            pinned_catalogue_version=parent_test.pinned_catalogue_version,
            pinned_method_id=parent_test.pinned_method_id,
            pinned_method_revision=parent_test.pinned_method_revision,
            pinned_standard_id=parent_test.pinned_standard_id,
            pinned_standard_revision=parent_test.pinned_standard_revision,
            pinned_formula_id=parent_test.pinned_formula_id,
            pinned_formula_version=parent_test.pinned_formula_version,
            pinned_datasheet_template_id=parent_test.pinned_datasheet_template_id,
            pinned_datasheet_template_version=parent_test.pinned_datasheet_template_version,
            status="ASSIGNED",
        )
        db.add(new_test)
        await db.flush()

        # 3. Create TestRetestRecord link
        retest_rec = TestRetestRecord(
            tenant_id=tenant_id,
            original_test_record_id=parent_test.id,
            replacement_test_record_id=new_test.id,
            retest_type=payload.retest_type,
            reason_id=payload.reason_id,
            justification=payload.justification,
            requested_by_user_id=user_id,
            status="PENDING_APPROVAL",
        )
        db.add(retest_rec)
        await db.flush()

        return RetestInitiationResponse(
            retest_record_id=retest_rec.id,
            original_test_record_id=parent_test.id,
            new_test_record_id=new_test.id,
            new_test_id_number=new_test.test_id_number,
            retest_type=payload.retest_type,
            status=retest_rec.status,
            initiated_at=now,
        )

    @classmethod
    async def verify_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: QualityVerificationRequest,
    ) -> QualityVerificationResponse:
        """Quality Manager verifies technical review outcome and approves datasheet for report generation.

        L8.3 Quality Manager Verification Workflow:
        - Validates datasheet is in APPROVED status (from technical review)
        - Enforces segregation of duties: verifier ≠ submitter ≠ technical reviewer
        - Creates FormulaApproval record with entity_type="TEST_REPORT"
        - Updates datasheet status to QUALITY_VERIFIED
        - Returns immutable snapshot for report generation

        Status Flow: SUBMITTED → APPROVED (technical review) → QUALITY_VERIFIED (quality manager)
        """

        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord with row lock for concurrency control
        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.id == datasheet_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        # 2. Check user is Quality Manager, Technical Manager, or Lab Admin
        from app.modules.access_control.dependencies import is_tenant_lab_admin

        user_role = await ExecutionService.get_user_role(db, tenant_id, user_id)
        is_lab_admin = user_role == "lab_admin" or await is_tenant_lab_admin(db, tenant_id, user_id)
        if (
            user_role not in ("quality_manager", "technical_manager", "lab_admin")
            and not is_lab_admin
        ):
            raise ForbiddenError(
                "Only Quality Managers, Technical Managers, or Lab Administrators can verify datasheets."
            )

        # 3. Segregation of duties: Verifier cannot be the original submitter (bypassed for Lab Admin)
        if (
            not is_lab_admin
            and datasheet.submitted_by_user_id
            and datasheet.submitted_by_user_id == user_id
        ):
            raise ForbiddenError(
                "Segregation of duties violation: You cannot verify a datasheet you submitted."
            )

        # 4. Validate status is APPROVED (must come from technical review)
        if datasheet.status != "APPROVED":
            raise ConflictError(
                f"Cannot be quality-verified in status '{datasheet.status}'. Must be 'APPROVED'."
            )

        # Get technical reviewer info from approval history
        tech_review_stmt = (
            select(DatasheetSubmissionHistory)
            .where(
                DatasheetSubmissionHistory.datasheet_record_id == datasheet_id,
                DatasheetSubmissionHistory.action == "TECHNICAL_REVIEW_APPROVE",
                DatasheetSubmissionHistory.tenant_id == tenant_id,
            )
            .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
            .limit(1)
        )
        tech_review_rec = (await db.execute(tech_review_stmt)).scalars().first()

        # Verifier cannot be the technical reviewer (bypassed for Lab Admin)
        if not is_lab_admin and tech_review_rec and tech_review_rec.action_by_user_id == user_id:
            raise ForbiddenError(
                "Segregation of duties violation: You cannot verify a datasheet you approved technically."
            )

        # 5. Get tenant_id for the datasheet (for RLS and FormulaApproval)
        # Already have from datasheet.tenant_id
        ds_tenant_id = datasheet.tenant_id

        now = datetime.now(UTC)

        # 6. Create FormulaApproval record with entity_type="TEST_REPORT"
        formula_approval = FormulaApproval(
            tenant_id=ds_tenant_id,
            entity_type="TEST_REPORT",
            datasheet_record_id=datasheet.id,
            stage="VERIFIED",
            action_by_user_id=user_id,
            remarks=payload.remarks,
        )
        db.add(formula_approval)
        await db.flush()

        # 7. Update datasheet status to QUALITY_VERIFIED
        prev_status = datasheet.status
        datasheet.status = "QUALITY_VERIFIED"
        datasheet.updated_at = now

        # 8. Append to submission history
        history = DatasheetSubmissionHistory(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            action="QUALITY_VERIFIED",
            from_status=prev_status,
            to_status="QUALITY_VERIFIED",
            action_by_user_id=user_id,
            action_timestamp=now,
            remarks=payload.remarks or "Verified by Quality Manager for test report generation",
        )
        db.add(history)

        await db.flush()

        # L8.12: Notify Report Manager on Quality Manager verification completion
        try:
            from app.modules.notifications.escalation_service import NotificationEscalationService

            await NotificationEscalationService.dispatch_event_notification(
                db=db,
                tenant_id=tenant_id,
                event_code="QUALITY_VERIFICATION_COMPLETED",
                title="Quality Verification Completed — Ready for Report Generation",
                message=f"Datasheet {str(datasheet.id)[:8].upper()} is QUALITY_VERIFIED.",
                entity_type="DATASHEET",
                entity_id=datasheet.id,
                entity_reference=str(datasheet.id)[:8].upper(),
                action_url="/lab/reports/release-queue",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Non-fatal notification error on verify_datasheet: %s", exc)

        return QualityVerificationResponse(
            datasheet_id=datasheet.id,
            status=datasheet.status,
            version=datasheet.current_version_number,
            is_locked=datasheet.is_locked,
            action_by_user_id=user_id,
            action_timestamp=now,
            entity_type="TEST_REPORT",
            remarks=payload.remarks,
        )

    @classmethod
    async def get_test_report_approval(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
    ) -> TestReportApprovalResponse:
        """Check if a datasheet has been quality-verified and is ready for test report generation."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord
        stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        # 2. Check for QUALITY_VERIFIED status and FormulaApproval with entity_type=TEST_REPORT
        fa_stmt = (
            select(FormulaApproval)
            .where(
                FormulaApproval.datasheet_record_id == datasheet_id,
                FormulaApproval.entity_type == "TEST_REPORT",
                FormulaApproval.tenant_id == tenant_id,
                FormulaApproval.stage == "VERIFIED",
            )
            .order_by(FormulaApproval.action_timestamp.desc())
            .limit(1)
        )
        fa_rec = (await db.execute(fa_stmt)).scalars().first()

        is_verified = datasheet.status == "QUALITY_VERIFIED" and fa_rec is not None

        return TestReportApprovalResponse(
            datasheet_id=datasheet.id,
            test_record_id=datasheet.test_record_id,
            status=datasheet.status,
            approved_at=fa_rec.action_timestamp if (is_verified and fa_rec) else None,
            approved_by_user_id=fa_rec.action_by_user_id if (is_verified and fa_rec) else None,
            test_report_ready=is_verified,
        )
