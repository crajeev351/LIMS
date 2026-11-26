"""DatasheetService: Dynamic Datasheet Schema Rendering, Optimistic Locking & Draft Management.

Compliance:
- Zero hardcoded options / parameters (driven strictly by pinned DatasheetTemplate)
- Concurrency control via integer version counter (409 Conflict upon mismatch)
- Field-level audit trail in datasheet_field_value_history
- Direct support for all field types (DECIMAL, INTEGER, TEXT, SELECT, BOOLEAN, CHECKBOX, ATTACHMENT, TABLE, CALCULATED)
- Repeating specimen observation support (DatasheetObservation)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.models import Role, UserRole
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import DatasheetTemplate
from app.modules.scheduling.models import TestRecord
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    DatasheetFieldHistoryResponse,
    DatasheetFieldValueResponse,
    DatasheetObservationResponse,
    DatasheetRenderSchemaResponse,
)
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetFieldValueHistory,
    DatasheetObservation,
    DatasheetRecord,
    TestExecution,
)
from app.modules.users.models import User, UserTenantMembership

__test__ = False


class DatasheetService:
    """Core domain service for dynamic datasheet rendering and draft mutations."""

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
    async def ensure_datasheet_record_for_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> DatasheetRecord:
        """Finds or auto-provisions a dynamic DatasheetRecord for a given execution."""
        await set_tenant_context(db, tenant_id)

        # 1. Check if execution exists
        exec_stmt = select(TestExecution).where(
            TestExecution.id == execution_id,
            TestExecution.tenant_id == tenant_id,
        )
        execution = (await db.execute(exec_stmt)).scalars().first()
        if not execution:
            raise NotFoundError(f"Test execution '{execution_id}' not found.")

        # 2. Check if datasheet record already exists for this execution
        ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.execution_id == execution.id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        record = (await db.execute(ds_stmt)).scalars().first()
        if record:
            return record

        # 3. Check if datasheet record exists for this test_record_id
        tr_ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.test_record_id == execution.test_record_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        tr_record = (await db.execute(tr_ds_stmt)).scalars().first()
        if tr_record:
            tr_record.execution_id = execution.id
            await db.flush()
            return tr_record

        # 4. Find associated TestRecord
        tr = await db.get(TestRecord, execution.test_record_id)
        if not tr or tr.tenant_id != tenant_id:
            raise NotFoundError("Associated TestRecord not found for this execution.")

        # 5. Resolve Template ID & Version
        template_id = tr.pinned_datasheet_template_id
        template_version = tr.pinned_datasheet_template_version or 1

        if not template_id and tr.lab_test_id:
            let = await db.get(LaboratoryEnabledTest, tr.lab_test_id)
            if let and let.master_test_id:
                mt = await db.get(MasterTest, let.master_test_id)
                if mt and mt.datasheet_template_id:
                    template_id = mt.datasheet_template_id

        if not template_id:
            # Query active template in tenant or global master
            tmpl_stmt = (
                select(DatasheetTemplate)
                .where(
                    (DatasheetTemplate.tenant_id == tenant_id)
                    | (DatasheetTemplate.tenant_id.is_(None))
                )
                .where(DatasheetTemplate.is_active.is_(True))
                .order_by(DatasheetTemplate.created_at.asc())
                .limit(1)
            )
            avail_tmpl = (await db.execute(tmpl_stmt)).scalars().first()
            if avail_tmpl:
                template_id = avail_tmpl.id
                template_version = avail_tmpl.version or 1
            else:
                # Create a default general observation template
                default_tmpl = DatasheetTemplate(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    code="STD_OBS_001",
                    name="Standard Test Observation Sheet",
                    version=1,
                    is_active=True,
                    is_published=True,
                    parameters=[],
                )
                db.add(default_tmpl)
                await db.flush()
                template_id = default_tmpl.id
                template_version = 1

        # Pin to test_record if not already pinned
        if not tr.pinned_datasheet_template_id:
            tr.pinned_datasheet_template_id = template_id
            tr.pinned_datasheet_template_version = template_version

        # 6. Create DatasheetRecord
        new_record = DatasheetRecord(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            test_record_id=tr.id,
            execution_id=execution.id,
            template_id=template_id,
            template_version=template_version,
            status="DRAFT",
            is_locked=False,
        )
        db.add(new_record)
        await db.flush()
        return new_record

    @classmethod
    async def get_datasheet_render_schema_by_execution(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> DatasheetRenderSchemaResponse:
        """Loads complete dynamic rendering schema for the datasheet associated with an execution."""
        record = await cls.ensure_datasheet_record_for_execution(db, tenant_id, execution_id)
        return await cls.get_datasheet_render_schema(db, tenant_id, record.id)

    @classmethod
    async def get_datasheet_render_schema(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
    ) -> DatasheetRenderSchemaResponse:
        """Loads complete dynamic rendering schema with pinned template parameters and current draft values."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord
        stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        record = (await db.execute(stmt)).scalars().first()
        if not record:
            raise NotFoundError("Datasheet record not found.")

        # 2. Load Pinned DatasheetTemplate
        tpl_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.id == record.template_id,
            and_(
                (DatasheetTemplate.tenant_id == tenant_id) | (DatasheetTemplate.tenant_id.is_(None))
            ),
        )
        template = (await db.execute(tpl_stmt)).scalars().first()
        template_code = template.code if template else "UNKNOWN_TEMPLATE"
        template_name = template.name if template else "Datasheet Template"
        parameters = template.parameters if template and template.parameters else []

        # 3. Load Field Values
        fv_stmt = (
            select(DatasheetFieldValue)
            .where(
                DatasheetFieldValue.datasheet_record_id == record.id,
                DatasheetFieldValue.tenant_id == tenant_id,
            )
            .order_by(DatasheetFieldValue.parameter_id.asc())
        )
        field_values = (await db.execute(fv_stmt)).scalars().all()
        fv_responses = [DatasheetFieldValueResponse.model_validate(fv) for fv in field_values]

        # 4. Load Observations
        obs_stmt = (
            select(DatasheetObservation)
            .where(
                DatasheetObservation.datasheet_record_id == record.id,
                DatasheetObservation.tenant_id == tenant_id,
            )
            .order_by(DatasheetObservation.row_index.asc())
        )
        observations = (await db.execute(obs_stmt)).scalars().all()
        obs_responses = [DatasheetObservationResponse.model_validate(ob) for ob in observations]

        return DatasheetRenderSchemaResponse(
            datasheet_id=record.id,
            test_record_id=record.test_record_id,
            execution_id=record.execution_id,
            template_id=record.template_id,
            template_code=template_code,
            template_name=template_name,
            template_version=record.template_version,
            version=record.version,
            status=record.status,
            is_locked=record.is_locked,
            parameters=parameters,
            field_values=fv_responses,
            observations=obs_responses,
            updated_at=record.updated_at,
        )

    @classmethod
    async def save_draft(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: DatasheetDraftSaveRequest,
        is_supervisor: bool = False,
    ) -> DatasheetRenderSchemaResponse:
        """Autosaves draft observations with optimistic locking and field-level change auditing."""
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
        record = (await db.execute(stmt)).scalars().first()
        if not record:
            raise NotFoundError("Datasheet record not found.")

        # Check technician authorization if execution exists
        if not is_supervisor and record.execution_id:
            is_sup = await cls._is_user_supervisor_or_admin(db, tenant_id, user_id)
            if not is_sup:
                exec_stmt = select(TestExecution.technician_id).where(
                    TestExecution.id == record.execution_id,
                    TestExecution.tenant_id == tenant_id,
                )
                tech_id = (await db.execute(exec_stmt)).scalar()
                if tech_id and tech_id != user_id:
                    raise ForbiddenError("You are not authorized to edit this datasheet.")

        # 2. Check lock status
        if record.is_locked:
            raise ConflictError(
                "Datasheet is locked and cannot be edited. "
                "It must be returned for correction or reopened by an authorized reviewer."
            )

        # 3. Optimistic locking check
        if payload.version != record.version:
            raise ConflictError(
                f"Concurrent edit conflict. Server version is {record.version}, "
                f"but client submitted version {payload.version}. "
                f"Please reload the datasheet to merge updates."
            )

        # 4. Read pinned template parameter definitions for type normalization
        tpl_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.id == record.template_id,
            and_(
                (DatasheetTemplate.tenant_id == tenant_id) | (DatasheetTemplate.tenant_id.is_(None))
            ),
        )
        template = (await db.execute(tpl_stmt)).scalars().first()
        param_type_map: dict[str, str] = {}
        if template and template.parameters:
            for p in template.parameters:
                p_id = p.get("id")
                p_type = p.get("field_type") or "TEXT"
                if p_id:
                    param_type_map[p_id] = p_type

        # 5. Process and Upsert Field Values
        now = datetime.now(UTC)
        for val in payload.field_values:
            field_type = param_type_map.get(val.parameter_id, "TEXT")

            # Parse and normalize values based on declared field type
            num_val = val.numeric_value
            bool_val = val.boolean_value
            text_val = val.text_value

            if field_type in ("DECIMAL", "NUMERIC", "NUMBER", "INTEGER") and text_val is not None:
                try:
                    num_val = Decimal(str(text_val).strip())
                except InvalidOperation:
                    raise ValidationError(
                        f"Field '{val.parameter_id}' requires a valid numeric value, got '{text_val}'."
                    ) from None
            elif field_type in ("BOOLEAN", "CHECKBOX"):
                if text_val is not None and bool_val is None:
                    bool_val = str(text_val).lower().strip() in ("true", "1", "yes")
                if bool_val is not None:
                    text_val = "true" if bool_val else "false"

            # Check existing value
            ex_stmt = select(DatasheetFieldValue).where(
                DatasheetFieldValue.datasheet_record_id == record.id,
                DatasheetFieldValue.parameter_id == val.parameter_id,
                DatasheetFieldValue.tenant_id == tenant_id,
            )
            existing = (await db.execute(ex_stmt)).scalars().first()

            new_value_dict = {
                "text_value": text_val,
                "numeric_value": str(num_val) if num_val is not None else None,
                "boolean_value": bool_val,
                "json_value": val.json_value,
                "unit_symbol": val.unit_symbol,
            }

            if existing:
                old_value_dict = {
                    "text_value": existing.text_value,
                    "numeric_value": str(existing.numeric_value)
                    if existing.numeric_value is not None
                    else None,
                    "boolean_value": existing.boolean_value,
                    "json_value": existing.json_value,
                    "unit_symbol": existing.unit_symbol,
                }
                # If value changed, record history audit row
                if old_value_dict != new_value_dict:
                    history = DatasheetFieldValueHistory(
                        tenant_id=tenant_id,
                        datasheet_record_id=record.id,
                        parameter_id=val.parameter_id,
                        old_value=old_value_dict,
                        new_value=new_value_dict,
                        changed_by_user_id=user_id,
                        reason_text=payload.change_reason,
                        changed_at=now,
                    )
                    db.add(history)

                existing.text_value = text_val
                existing.numeric_value = float(num_val) if num_val is not None else None
                existing.boolean_value = bool_val
                existing.datetime_value = val.datetime_value
                existing.json_value = val.json_value
                existing.unit_symbol = val.unit_symbol
                existing.field_type = field_type
                existing.is_calculated = val.is_calculated
                existing.entered_by_user_id = user_id
                existing.updated_at = now
            else:
                new_fv = DatasheetFieldValue(
                    tenant_id=tenant_id,
                    datasheet_record_id=record.id,
                    parameter_id=val.parameter_id,
                    field_type=field_type,
                    text_value=text_val,
                    numeric_value=float(num_val) if num_val is not None else None,
                    boolean_value=bool_val,
                    datetime_value=val.datetime_value,
                    json_value=val.json_value,
                    unit_symbol=val.unit_symbol,
                    is_calculated=val.is_calculated,
                    entered_by_user_id=user_id,
                )
                db.add(new_fv)

                # Record creation history row
                history = DatasheetFieldValueHistory(
                    tenant_id=tenant_id,
                    datasheet_record_id=record.id,
                    parameter_id=val.parameter_id,
                    old_value=None,
                    new_value=new_value_dict,
                    changed_by_user_id=user_id,
                    reason_text=payload.change_reason or "Initial entry",
                    changed_at=now,
                )
                db.add(history)

        # 6. Process and Upsert Observations
        for ob in payload.observations:
            ex_ob_stmt = select(DatasheetObservation).where(
                DatasheetObservation.datasheet_record_id == record.id,
                DatasheetObservation.row_index == ob.row_index,
                DatasheetObservation.tenant_id == tenant_id,
            )
            existing_ob = (await db.execute(ex_ob_stmt)).scalars().first()

            if existing_ob:
                existing_ob.observation_data = ob.observation_data
                existing_ob.specimen_identifier = ob.specimen_identifier
                existing_ob.is_retest = ob.is_retest
                existing_ob.updated_at = now
            else:
                new_ob = DatasheetObservation(
                    tenant_id=tenant_id,
                    datasheet_record_id=record.id,
                    row_index=ob.row_index,
                    specimen_identifier=ob.specimen_identifier,
                    observation_data=ob.observation_data,
                    is_retest=ob.is_retest,
                )
                db.add(new_ob)

        # 7. Increment Optimistic Locking Counter
        record.version += 1
        record.updated_at = now
        if payload.client_mutation_id:
            record.client_mutation_id = payload.client_mutation_id

        await db.flush()
        return await cls.get_datasheet_render_schema(db, tenant_id, record.id)

    @classmethod
    async def get_field_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
    ) -> list[DatasheetFieldHistoryResponse]:
        """Fetches full field-level modification history for audit and verification."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(
                DatasheetFieldValueHistory,
                User.email,
            )
            .outerjoin(User, User.id == DatasheetFieldValueHistory.changed_by_user_id)
            .where(
                DatasheetFieldValueHistory.datasheet_record_id == datasheet_id,
                DatasheetFieldValueHistory.tenant_id == tenant_id,
            )
            .order_by(DatasheetFieldValueHistory.changed_at.desc())
        )
        rows = (await db.execute(stmt)).all()

        responses: list[DatasheetFieldHistoryResponse] = []
        for hist, email in rows:
            responses.append(
                DatasheetFieldHistoryResponse(
                    id=hist.id,
                    parameter_id=hist.parameter_id,
                    old_value=hist.old_value,
                    new_value=hist.new_value,
                    changed_by_user_id=hist.changed_by_user_id,
                    changed_by_email=email,
                    reason_text=hist.reason_text,
                    changed_at=hist.changed_at,
                )
            )
        return responses
