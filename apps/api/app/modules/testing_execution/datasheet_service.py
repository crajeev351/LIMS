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
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.infrastructure.db.rls import (
    get_current_tenant_setting,
    reset_super_admin_context,
    set_super_admin_context,
    set_tenant_context,
)
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest, MeasurementUnit
from app.modules.configuration.models import DatasheetTemplate, LaboratoryOperationalSettings
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.formulas.parser import extract_variables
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
    DatasheetSubmissionHistory,
    TestExecution,
)
from app.modules.users.models import User

__test__ = False


class DatasheetService:
    """Core domain service for dynamic datasheet rendering and draft mutations."""

    @classmethod
    async def resolve_effective_formula_for_test_record(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        test_record: TestRecord,
        template: DatasheetTemplate | None = None,
        sync_if_unlocked: bool = True,
        datasheet_locked: bool = False,
    ) -> tuple[CalculationFormula | None, FormulaVersion | None, str | None]:
        """Resolves formula & active version for a test record, syncing unlocked drafts if configured formula changed."""
        enabled_test = (
            await db.execute(
                select(LaboratoryEnabledTest).where(
                    LaboratoryEnabledTest.id == test_record.lab_test_id,
                    LaboratoryEnabledTest.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        master_test: MasterTest | None = None
        if enabled_test:
            master_test = (
                await db.execute(
                    select(MasterTest).where(MasterTest.id == enabled_test.master_test_id)
                )
            ).scalar_one_or_none()

        live_formula_id: uuid.UUID | None = None
        if master_test:
            settings_stmt = select(LaboratoryOperationalSettings.custom_settings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
            custom_settings = (await db.execute(settings_stmt)).scalar_one_or_none() or {}
            overrides = (
                custom_settings.get("test_formula_overrides", {})
                if isinstance(custom_settings, dict)
                else {}
            )
            override_val = (
                overrides.get(str(master_test.id)) if isinstance(overrides, dict) else None
            )
            if override_val:
                try:
                    live_formula_id = uuid.UUID(str(override_val))
                except (ValueError, TypeError):
                    live_formula_id = master_test.formula_id
            else:
                live_formula_id = master_test.formula_id

        if not live_formula_id and template and isinstance(template.calculation_bindings, dict):
            bound_fid = template.calculation_bindings.get("formula_id")
            if bound_fid:
                try:
                    live_formula_id = uuid.UUID(str(bound_fid))
                except (ValueError, TypeError):
                    pass

        effective_formula_id = test_record.pinned_formula_id
        effective_version_num = test_record.pinned_formula_version

        if (
            sync_if_unlocked
            and not datasheet_locked
            and test_record.status not in ("COMPLETED", "CANCELLED")
        ):
            if live_formula_id and (
                test_record.pinned_formula_id != live_formula_id
                or not test_record.pinned_formula_version
            ):
                effective_formula_id = live_formula_id
                test_record.pinned_formula_id = live_formula_id
                effective_version_num = None

        if not effective_formula_id:
            return None, None, None

        formula = (
            (
                await db.execute(
                    select(CalculationFormula).where(
                        CalculationFormula.id == effective_formula_id,
                        or_(
                            CalculationFormula.tenant_id == tenant_id,
                            CalculationFormula.tenant_id.is_(None),
                        ),
                    )
                )
            )
            .scalars()
            .first()
        )
        if not formula:
            return None, None, None

        formula_version: FormulaVersion | None = None
        if effective_version_num is not None:
            formula_version = (
                (
                    await db.execute(
                        select(FormulaVersion).where(
                            FormulaVersion.formula_id == formula.id,
                            FormulaVersion.version_number == effective_version_num,
                        )
                    )
                )
                .scalars()
                .first()
            )

        if formula_version is None and formula.current_version_id:
            formula_version = (
                (
                    await db.execute(
                        select(FormulaVersion).where(
                            FormulaVersion.id == formula.current_version_id
                        )
                    )
                )
                .scalars()
                .first()
            )

        if formula_version is None:
            formula_version = (
                (
                    await db.execute(
                        select(FormulaVersion)
                        .where(FormulaVersion.formula_id == formula.id)
                        .order_by(FormulaVersion.version_number.desc())
                    )
                )
                .scalars()
                .first()
            )

        if formula_version is None:
            if (
                sync_if_unlocked
                and not datasheet_locked
                and test_record.status not in ("COMPLETED", "CANCELLED")
            ):
                test_record.pinned_formula_id = None
                test_record.pinned_formula_version = None
            return None, None, None

        if (
            sync_if_unlocked
            and not datasheet_locked
            and formula_version is not None
            and test_record.pinned_formula_version != formula_version.version_number
            and test_record.status not in ("COMPLETED", "CANCELLED")
        ):
            test_record.pinned_formula_id = formula.id
            test_record.pinned_formula_version = formula_version.version_number

        output_unit_symbol: str | None = None
        unit_id = (
            formula_version.output_unit_id
            if formula_version and formula_version.output_unit_id
            else None
        ) or (master_test.default_unit_id if master_test else None)
        if unit_id:
            output_unit_symbol = (
                await db.execute(
                    select(MeasurementUnit.symbol).where(MeasurementUnit.id == unit_id)
                )
            ).scalar_one_or_none()

        return formula, formula_version, output_unit_symbol

    @staticmethod
    def _normalize_param(raw: dict[str, Any]) -> dict[str, Any]:
        """Normalizes template/formula parameter keys so both UI and AST engines see canonical fields."""
        param_id = str(raw.get("id") or raw.get("parameter_id") or "").strip()
        label = str(
            raw.get("label") or raw.get("name") or param_id.replace("_", " ").title()
        ).strip()
        raw_type = str(
            raw.get("field_type") or raw.get("type") or raw.get("data_type") or "TEXT"
        ).upper()
        norm_type = "DECIMAL" if raw_type in ("NUMERIC", "NUMBER", "FLOAT") else raw_type
        unit_sym = (
            raw.get("unit_symbol")
            if raw.get("unit_symbol") is not None
            else (raw.get("unit") or "")
        )
        is_req = bool(raw.get("is_required") if "is_required" in raw else raw.get("required", True))
        normalized = dict(raw)
        normalized.update(
            {
                "id": param_id,
                "parameter_id": param_id,
                "name": label,
                "label": label,
                "type": norm_type,
                "field_type": norm_type,
                "unit": unit_sym,
                "unit_symbol": unit_sym,
                "required": is_req,
                "is_required": is_req,
            }
        )
        return normalized

    @classmethod
    def build_effective_parameters(
        cls,
        template: DatasheetTemplate | None,
        formula: CalculationFormula | None,
        formula_version: FormulaVersion | None,
        output_unit_symbol: str | None = None,
    ) -> list[dict[str, Any]]:
        """Merges template fields with dynamic input/calculated fields derived from the linked formula."""
        params: list[dict[str, Any]] = []
        seen_lower: set[str] = set()

        is_auto_template = bool(template and (template.code or "").startswith("AUTO_DS_"))
        if template and template.parameters:
            for p in template.parameters:
                if not isinstance(p, dict):
                    continue
                if (formula_version is not None or is_auto_template) and p.get("source") in (
                    "FORMULA_INPUT",
                    "FORMULA_OUTPUT",
                ):
                    continue
                norm = cls._normalize_param(p)
                if norm["id"]:
                    params.append(norm)
                    seen_lower.add(norm["id"].lower())

        if formula_version is not None:
            declared = formula_version.input_parameters or []
            ip_meta: dict[str, dict[str, Any]] = {}
            ordered_vars: list[str] = []
            for p in declared:
                if not isinstance(p, dict):
                    continue
                vname = str(p.get("name") or p.get("parameter_id") or p.get("id") or "").strip()
                if vname and vname.lower() not in {v.lower() for v in ordered_vars}:
                    ordered_vars.append(vname)
                    ip_meta[vname.lower()] = p

            try:
                ast_vars = extract_variables(formula_version.expression)
            except Exception:
                ast_vars = []
            for vname in ast_vars:
                if vname.lower() not in {v.lower() for v in ordered_vars}:
                    ordered_vars.append(vname)

            for vname in ordered_vars:
                if vname.lower() in seen_lower:
                    continue
                meta = ip_meta.get(vname.lower(), {})
                raw_dt = str(
                    meta.get("data_type") or meta.get("field_type") or meta.get("type") or "DECIMAL"
                ).upper()
                dt = "DECIMAL" if raw_dt in ("NUMBER", "NUMERIC", "FLOAT", "DECIMAL") else raw_dt
                unit_s = meta.get("unit_symbol") or meta.get("unit") or ""
                label = str(
                    meta.get("label") or meta.get("description") or vname.replace("_", " ").title()
                )
                req = bool(meta.get("required", meta.get("is_required", True)))
                params.append(
                    cls._normalize_param(
                        {
                            "id": vname,
                            "parameter_id": vname,
                            "label": label,
                            "name": label,
                            "field_type": dt,
                            "type": dt,
                            "unit_symbol": unit_s,
                            "unit": unit_s,
                            "is_required": req,
                            "required": req,
                            "min_value": meta.get("min_value"),
                            "max_value": meta.get("max_value"),
                            "description": meta.get("description")
                            or f"Formula input variable ({vname})",
                            "source": "FORMULA_INPUT",
                        }
                    )
                )
                seen_lower.add(vname.lower())

            target_param_id = (formula.code if formula else "formula").lower()
            if target_param_id.lower() not in seen_lower:
                out_label = (
                    f"{formula.name} (Calculated Result)" if formula else "Calculated Result"
                )
                params.append(
                    cls._normalize_param(
                        {
                            "id": target_param_id,
                            "parameter_id": target_param_id,
                            "label": out_label,
                            "name": out_label,
                            "field_type": "CALCULATED",
                            "type": "CALCULATED",
                            "unit_symbol": output_unit_symbol or "",
                            "unit": output_unit_symbol or "",
                            "is_required": False,
                            "required": False,
                            "expression": formula_version.expression,
                            "rounding_places": formula_version.rounding_places,
                            "description": f"Formula output: {formula_version.expression}",
                            "source": "FORMULA_OUTPUT",
                        }
                    )
                )

        return params

    @classmethod
    async def _is_user_supervisor_or_admin(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Determines if the user holds supervisor, quality manager, or administrative privileges."""
        from app.modules.testing_execution.service import ExecutionService

        return await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)

    @classmethod
    async def ensure_template_for_master_test(
        cls,
        db: AsyncSession,
        master_test: MasterTest,
        formula_id: uuid.UUID | None,
    ) -> DatasheetTemplate | None:
        """Creates or updates an auto-linked DatasheetTemplate for a MasterTest's active formula."""
        if not formula_id:
            return None

        formula = (
            (
                await db.execute(
                    select(CalculationFormula).where(CalculationFormula.id == formula_id)
                )
            )
            .scalars()
            .first()
        )
        if not formula:
            return None

        fv: FormulaVersion | None = None
        if formula.current_version_id:
            fv = (
                (
                    await db.execute(
                        select(FormulaVersion).where(
                            FormulaVersion.id == formula.current_version_id
                        )
                    )
                )
                .scalars()
                .first()
            )
        if fv is None:
            fv = (
                (
                    await db.execute(
                        select(FormulaVersion)
                        .where(FormulaVersion.formula_id == formula.id)
                        .order_by(FormulaVersion.version_number.desc())
                        .limit(1)
                    )
                )
                .scalars()
                .first()
            )
        if fv is None:
            return None

        output_unit_symbol: str | None = None
        unit_id = fv.output_unit_id or master_test.default_unit_id
        if unit_id:
            output_unit_symbol = (
                await db.execute(
                    select(MeasurementUnit.symbol).where(MeasurementUnit.id == unit_id)
                )
            ).scalar_one_or_none()

        params = cls.build_effective_parameters(None, formula, fv, output_unit_symbol)
        auto_code = f"AUTO_DS_{master_test.code}"[:90]

        switched_to_super_admin = False
        prev_tenant: str | None = None
        if master_test.tenant_id is None:
            from sqlalchemy import text

            is_sa_row = (
                await db.execute(
                    text("SELECT NULLIF(current_setting('app.is_super_admin', true), '')")
                )
            ).scalar_one_or_none()
            if is_sa_row != "true":
                prev_tenant = await get_current_tenant_setting(db)
                await set_super_admin_context(db, True)
                switched_to_super_admin = True

        try:
            existing_stmt = select(DatasheetTemplate).where(
                DatasheetTemplate.code == auto_code,
                DatasheetTemplate.version == 1,
            )
            if master_test.tenant_id is None:
                existing_stmt = existing_stmt.where(DatasheetTemplate.tenant_id.is_(None))
            else:
                existing_stmt = existing_stmt.where(
                    DatasheetTemplate.tenant_id == master_test.tenant_id
                )

            tmpl = (await db.execute(existing_stmt)).scalars().first()
            if tmpl is None:
                tmpl = DatasheetTemplate(
                    id=uuid.uuid4(),
                    tenant_id=master_test.tenant_id,
                    master_test_id=master_test.id,
                    code=auto_code,
                    name=f"{master_test.name[:200]} Datasheet",
                    version=1,
                    is_active=True,
                    is_published=True,
                    parameters=params,
                    calculation_bindings={"formula_id": str(formula.id)},
                )
                db.add(tmpl)
                await db.flush()
            else:
                tmpl.master_test_id = master_test.id
                tmpl.name = f"{master_test.name[:200]} Datasheet"
                tmpl.is_active = True
                tmpl.is_published = True
                tmpl.parameters = params
                tmpl.calculation_bindings = {"formula_id": str(formula.id)}
                await db.flush()

            master_test.datasheet_template_id = tmpl.id
            await db.flush()
            return tmpl
        finally:
            if switched_to_super_admin:
                await reset_super_admin_context(db)
                if prev_tenant:
                    await set_tenant_context(db, prev_tenant)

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
        resolved_mt: MasterTest | None = None
        resolved_let: LaboratoryEnabledTest | None = None

        if tr.lab_test_id:
            resolved_let = await db.get(LaboratoryEnabledTest, tr.lab_test_id)
            if resolved_let and resolved_let.master_test_id:
                resolved_mt = await db.get(MasterTest, resolved_let.master_test_id)
                if not template_id and resolved_mt and resolved_mt.datasheet_template_id:
                    template_id = resolved_mt.datasheet_template_id

        if not template_id and resolved_mt:
            eff_fid = (
                tr.pinned_formula_id
                or (resolved_let.custom_formula_id if resolved_let else None)
                or resolved_mt.formula_id
            )
            if eff_fid:
                auto_tmpl = await cls.ensure_template_for_master_test(
                    db=db,
                    master_test=resolved_mt,
                    formula_id=eff_fid,
                )
                if auto_tmpl:
                    template_id = auto_tmpl.id
                    template_version = auto_tmpl.version or 1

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

        # 2. Load Pinned DatasheetTemplate + Associated TestRecord & Dynamic Formula
        tpl_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.id == record.template_id,
            and_(
                (DatasheetTemplate.tenant_id == tenant_id) | (DatasheetTemplate.tenant_id.is_(None))
            ),
        )
        template = (await db.execute(tpl_stmt)).scalars().first()
        template_code = template.code if template else "UNKNOWN_TEMPLATE"
        template_name = template.name if template else "Datasheet Template"

        test_record = (
            (
                await db.execute(
                    select(TestRecord).where(
                        TestRecord.id == record.test_record_id,
                        TestRecord.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )

        formula_master = None
        formula_version = None
        output_unit_symbol = None
        test_code = None
        test_name = None
        sample_reference = None
        customer_name = None

        if test_record is not None:
            (
                formula_master,
                formula_version,
                output_unit_symbol,
            ) = await cls.resolve_effective_formula_for_test_record(
                db=db,
                tenant_id=tenant_id,
                test_record=test_record,
                template=template,
                sync_if_unlocked=True,
                datasheet_locked=record.is_locked,
            )

            # Enrich Test / Sample / Customer labels for clear technician UI context
            from app.modules.customers.models import Customer
            from app.modules.inward.models import InwardEntry, Sample
            from app.modules.scheduling.models import TestRecordSample

            et = (
                await db.execute(
                    select(LaboratoryEnabledTest).where(
                        LaboratoryEnabledTest.id == test_record.lab_test_id
                    )
                )
            ).scalar_one_or_none()
            if et:
                mt = (
                    await db.execute(select(MasterTest).where(MasterTest.id == et.master_test_id))
                ).scalar_one_or_none()
                if mt:
                    test_code = mt.code
                    test_name = mt.name

            sample_ref_row = (
                await db.execute(
                    select(Sample.sample_number)
                    .join(TestRecordSample, TestRecordSample.sample_id == Sample.id)
                    .where(TestRecordSample.test_record_id == test_record.id)
                )
            ).first()
            if sample_ref_row:
                sample_reference = sample_ref_row[0]

            if test_record.inward_entry_id:
                cust_row = (
                    await db.execute(
                        select(Customer.organization_name, Customer.name)
                        .join(InwardEntry, InwardEntry.customer_id == Customer.id)
                        .where(InwardEntry.id == test_record.inward_entry_id)
                    )
                ).first()
                if cust_row:
                    customer_name = cust_row[0] or cust_row[1]

        parameters = cls.build_effective_parameters(
            template=template,
            formula=formula_master,
            formula_version=formula_version,
            output_unit_symbol=output_unit_symbol,
        )

        # Latest return remarks (if datasheet was returned for correction)
        return_remarks: str | None = None
        if record.status in ("RETURNED_FOR_CORRECTION", "REOPENED", "IN_PROGRESS"):
            last_ret = (
                await db.execute(
                    select(DatasheetSubmissionHistory.remarks)
                    .where(
                        DatasheetSubmissionHistory.datasheet_record_id == record.id,
                        DatasheetSubmissionHistory.tenant_id == tenant_id,
                        DatasheetSubmissionHistory.action.in_(["RETURN_FOR_CORRECTION", "REOPEN"]),
                    )
                    .order_by(DatasheetSubmissionHistory.action_timestamp.desc())
                )
            ).scalar_one_or_none()
            return_remarks = last_ret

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
            test_id_number=test_record.test_id_number if test_record else None,
            test_name=test_name,
            test_code=test_code,
            sample_reference=sample_reference,
            customer_name=customer_name,
            formula_id=formula_master.id if formula_master else None,
            formula_code=formula_master.code if formula_master else None,
            formula_name=formula_master.name if formula_master else None,
            formula_expression=formula_version.expression if formula_version else None,
            formula_version=formula_version.version_number if formula_version else None,
            output_unit_symbol=output_unit_symbol,
            return_remarks=return_remarks,
            submitted_at=record.submitted_at,
            approved_at=record.approved_at,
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

        # 4. Resolve effective parameter definitions (template + dynamic formula inputs)
        tpl_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.id == record.template_id,
            and_(
                (DatasheetTemplate.tenant_id == tenant_id) | (DatasheetTemplate.tenant_id.is_(None))
            ),
        )
        template = (await db.execute(tpl_stmt)).scalars().first()
        tr_row = (
            (
                await db.execute(
                    select(TestRecord).where(
                        TestRecord.id == record.test_record_id,
                        TestRecord.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        f_master, f_ver, out_u = (None, None, None)
        if tr_row is not None:
            f_master, f_ver, out_u = await cls.resolve_effective_formula_for_test_record(
                db=db,
                tenant_id=tenant_id,
                test_record=tr_row,
                template=template,
                sync_if_unlocked=True,
                datasheet_locked=record.is_locked,
            )
        effective_params = cls.build_effective_parameters(
            template=template,
            formula=f_master,
            formula_version=f_ver,
            output_unit_symbol=out_u,
        )
        param_type_map: dict[str, str] = {}
        for p in effective_params:
            p_type = p.get("field_type") or p.get("type") or "TEXT"
            for key in (p.get("id"), p.get("parameter_id")):
                if key:
                    param_type_map[str(key)] = str(p_type)
                    param_type_map[str(key).lower()] = str(p_type)

        # 5. Process and Upsert Field Values
        now = datetime.now(UTC)
        for val in payload.field_values:
            if not val.parameter_id or val.parameter_id.strip().lower() == "undefined":
                continue
            field_type = str(
                param_type_map.get(val.parameter_id)
                or param_type_map.get(val.parameter_id.lower())
                or ("DECIMAL" if val.numeric_value is not None else "TEXT")
            ).upper()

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
