"""SubmissionService: Datasheet Submission, Immutable Revision Archiving, Module 8 Review Queue & Retests.

Compliance:
- Immutable version snapshot persistence (DatasheetRecordVersion) adhering to ISO/IEC 17025
- Concurrency & lock enforcement (locks on submit, unlocks on return/reopen)
- Lifecycle synchronization across Datasheet, TestExecution, and TestRecord
- Full audit history tracking in DatasheetSubmissionHistory
- Retest initiation for non-conformance management
"""

from __future__ import annotations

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
from app.modules.access_control.models import Role, UserRole
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationRecord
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
from app.modules.testing_execution.submission_schemas import (
    DatasheetRecordVersionResponse,
    DatasheetReopenRequest,
    DatasheetReturnRequest,
    DatasheetSubmitRequest,
    RetestInitiationRequest,
    RetestInitiationResponse,
    ReviewQueueItemResponse,
    ReviewQueueResponse,
)
from app.modules.users.models import User, UserTenantMembership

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
        """Determines if the user holds supervisor, quality manager, or administrative privileges."""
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
            return False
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
            if any(
                term in combined
                for term in ["ADMIN", "MANAGER", "SUPERVISOR", "HEAD", "DIRECTOR", "LEAD"]
            ):
                return True
        return False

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

        # 2. Execute full pre-submission validation inline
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

        # Validate reason
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.reason_id,
            and_((ReasonCatalogue.tenant_id == tenant_id) | (ReasonCatalogue.tenant_id.is_(None))),
        )
        reason = (await db.execute(reason_stmt)).scalars().first()
        if not reason:
            raise NotFoundError("Reason catalogue code not found.")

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
            reason_id=payload.reason_id,
            remarks=payload.remarks,
        )
        db.add(history)

        # Synchronize TestRecord
        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if test_record:
            test_record.status = "RETURNED_FOR_CORRECTION"

        await db.flush()
        return {
            "datasheet_id": datasheet.id,
            "status": datasheet.status,
            "current_version_number": datasheet.current_version_number,
            "version": datasheet.version,
            "is_locked": datasheet.is_locked,
            "returned_at": now,
        }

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

        await db.flush()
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
    ) -> ReviewQueueResponse:
        """Module 8 integration: Lists datasheets awaiting technical review."""
        await set_tenant_context(db, tenant_id)

        target_status = status_filter or "SUBMITTED"
        conditions = [
            DatasheetRecord.tenant_id == tenant_id,
            DatasheetRecord.status == target_status,
        ]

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
                TestRecord.test_id_number,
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
            query.order_by(DatasheetRecord.submitted_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await db.execute(query)).all()

        items: list[ReviewQueueItemResponse] = []
        for ds, test_num, tpl_name, user_email in rows:
            items.append(
                ReviewQueueItemResponse(
                    datasheet_id=ds.id,
                    test_record_id=ds.test_record_id,
                    test_id_number=test_num,
                    template_name=tpl_name,
                    version_number=ds.current_version_number,
                    status=ds.status,
                    submitted_by_user_id=ds.submitted_by_user_id or uuid.UUID(int=0),
                    submitted_by_email=user_email,
                    submitted_at=ds.submitted_at or ds.created_at,
                    requires_supervisor_approval=False,
                )
            )

        return ReviewQueueResponse(
            items=items,
            total_count=total_count,
            page=page,
            page_size=page_size,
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
