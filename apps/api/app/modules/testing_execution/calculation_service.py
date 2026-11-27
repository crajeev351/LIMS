"""CalculationService: Safe AST Formula Evaluation, Pre-Submission Validation & Out-of-Range Handling.

Compliance:
- Integration with Module 4 Safe AST Formula Evaluator
- Immutable CalculationRecord persistence adhering to ISO/IEC 17025
- Dynamic out-of-range action policies (WARN, CONFIRM, REQUIRE_REASON, MANDATORY_APPROVAL)
- Structured diagnostic error/warning tracking in TestValidationRecord
- Atomic result recording in TestResultRecord
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.evaluator import evaluate_formula
from app.modules.formulas.exceptions import FormulaEvaluationError, FormulaMissingVariableError
from app.modules.formulas.models import CalculationFormula, CalculationRecord, FormulaVersion
from app.modules.scheduling.models import TestRecord
from app.modules.testing_execution.calculation_schemas import (
    CalculatedParameterResult,
    CalculationTriggerRequest,
    DatasheetCalculationResponse,
    DatasheetValidationResponse,
    ValidationDiagnosticItem,
)
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetObservation,
    DatasheetRecord,
    TestResultRecord,
    TestValidationRecord,
    ValidationPolicy,
)

__test__ = False


class CalculationService:
    """Core domain service for deterministic mathematical evaluations and quality validations."""

    @staticmethod
    def _not_configured_calculation_response(
        datasheet_id: uuid.UUID,
        rounding_digits: int,
    ) -> DatasheetCalculationResponse:
        return DatasheetCalculationResponse(
            datasheet_id=datasheet_id,
            calculation_record_id=uuid.uuid4(),
            formula_id=None,
            formula_version_id=None,
            formula_version_number=1,
            status="NOT_CONFIGURED",
            inputs={},
            outputs={},
            results=[],
            rounding_places=rounding_digits,
            calculated_at=datetime.now(UTC),
            error_message="No mathematical formula is configured for this test method. Raw observations are recorded directly on the datasheet.",
        )

    @classmethod
    async def calculate_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CalculationTriggerRequest | None = None,
    ) -> DatasheetCalculationResponse:
        """Executes pinned calculation formula against current observation values and logs immutable audit trail."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord
        ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(ds_stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        if datasheet.is_locked:
            raise ConflictError("Datasheet is locked and cannot be recalculated.")

        # 2. Load associated TestRecord for pinned formula configuration
        tr_stmt = select(TestRecord).where(
            TestRecord.id == datasheet.test_record_id,
            TestRecord.tenant_id == tenant_id,
        )
        test_record = (await db.execute(tr_stmt)).scalars().first()
        if not test_record:
            raise NotFoundError("Associated TestRecord not found.")

        from app.modules.testing_execution.datasheet_service import DatasheetService

        (
            formula_master,
            resolved_fv,
            _,
        ) = await DatasheetService.resolve_effective_formula_for_test_record(
            db=db,
            tenant_id=tenant_id,
            test_record=test_record,
            sync_if_unlocked=True,
            datasheet_locked=datasheet.is_locked,
        )

        rounding_digits = (
            payload.rounding_places if payload and payload.rounding_places is not None else 4
        )
        if not test_record.pinned_formula_id or not test_record.pinned_formula_version:
            return cls._not_configured_calculation_response(datasheet.id, rounding_digits)

        # 3. Load Pinned FormulaVersion (prefer pinned version, else fall back on unlocked draft)
        fv_stmt = select(FormulaVersion).where(
            FormulaVersion.formula_id == test_record.pinned_formula_id,
            FormulaVersion.version_number == test_record.pinned_formula_version,
            and_((FormulaVersion.tenant_id == tenant_id) | (FormulaVersion.tenant_id.is_(None))),
        )
        formula_version = (await db.execute(fv_stmt)).scalars().first()
        if not formula_version and resolved_fv is not None and not datasheet.is_locked:
            formula_version = resolved_fv
            test_record.pinned_formula_version = resolved_fv.version_number
        if not formula_version:
            if not datasheet.is_locked:
                return cls._not_configured_calculation_response(datasheet.id, rounding_digits)
            raise NotFoundError(
                f"Pinned formula version {test_record.pinned_formula_version} not found."
            )

        # Load Formula Master
        if formula_master is None:
            formula_stmt = select(CalculationFormula).where(
                CalculationFormula.id == test_record.pinned_formula_id
            )
            formula_master = (await db.execute(formula_stmt)).scalars().first()
        formula_code = formula_master.code if formula_master else "FORMULA"

        # 4. Gather observation inputs from DatasheetFieldValue and DatasheetObservation
        val_stmt = select(DatasheetFieldValue).where(
            DatasheetFieldValue.datasheet_record_id == datasheet.id,
            DatasheetFieldValue.tenant_id == tenant_id,
        )
        field_values = (await db.execute(val_stmt)).scalars().all()
        inputs_dict: dict[str, Any] = {}
        for fv in field_values:
            if fv.numeric_value is not None:
                inputs_dict[fv.parameter_id] = fv.numeric_value
                inputs_dict[fv.parameter_id.lower()] = fv.numeric_value
            elif fv.text_value is not None:
                inputs_dict[fv.parameter_id] = fv.text_value
                inputs_dict[fv.parameter_id.lower()] = fv.text_value

        # Also aggregate sub-sample observation rows if present
        obs_stmt = select(DatasheetObservation).where(
            DatasheetObservation.datasheet_record_id == datasheet.id,
            DatasheetObservation.tenant_id == tenant_id,
        )
        observations = (await db.execute(obs_stmt)).scalars().all()
        for ob in observations:
            for k, v in ob.observation_data.items():
                if k not in inputs_dict:
                    inputs_dict[k] = v
                    inputs_dict[k.lower()] = v

        rounding = (
            payload.rounding_places
            if payload and payload.rounding_places is not None
            else formula_version.rounding_places
        )

        # 5. Evaluate Safe Formula AST
        calc_status = "SUCCESS"
        calc_error: str | None = None
        computed_value: Decimal | None = None
        now = datetime.now(UTC)

        try:
            computed_value = evaluate_formula(
                expression=formula_version.expression,
                inputs=inputs_dict,
                rounding_places=rounding,
            )
        except FormulaMissingVariableError as exc:
            calc_status = "ERROR"
            calc_error = f"Missing required variable: {', '.join(exc.missing_variables)}"
        except FormulaEvaluationError as exc:
            calc_status = "ERROR"
            calc_error = str(exc)
        except Exception as exc:
            calc_status = "ERROR"
            calc_error = f"Mathematical error: {exc}"

        outputs_dict: dict[str, Any] = {}
        results_list: list[CalculatedParameterResult] = []

        if calc_status == "SUCCESS" and computed_value is not None:
            target_param_id = formula_code.lower()
            outputs_dict[target_param_id] = str(computed_value)

            # 6. Upsert calculated field into DatasheetFieldValue
            ex_target_stmt = select(DatasheetFieldValue).where(
                DatasheetFieldValue.datasheet_record_id == datasheet.id,
                DatasheetFieldValue.parameter_id == target_param_id,
                DatasheetFieldValue.tenant_id == tenant_id,
            )
            existing_target = (await db.execute(ex_target_stmt)).scalars().first()

            if existing_target:
                existing_target.numeric_value = float(computed_value)
                existing_target.text_value = str(computed_value)
                existing_target.is_calculated = True
                existing_target.updated_at = now
            else:
                new_fv = DatasheetFieldValue(
                    tenant_id=tenant_id,
                    datasheet_record_id=datasheet.id,
                    parameter_id=target_param_id,
                    field_type="CALCULATED",
                    numeric_value=float(computed_value),
                    text_value=str(computed_value),
                    is_calculated=True,
                    entered_by_user_id=user_id,
                )
                db.add(new_fv)

            # 7. Upsert TestResultRecord
            result_record = TestResultRecord(
                tenant_id=tenant_id,
                test_record_id=test_record.id,
                datasheet_record_id=datasheet.id,
                result_name=formula_master.name if formula_master else "Calculated Result",
                result_value=float(computed_value),
                precision_applied=rounding,
                formatted_result=str(computed_value),
                result_status="CALCULATED",
                version_number=datasheet.version,
                calculated_at=now,
            )
            db.add(result_record)

            results_list.append(
                CalculatedParameterResult(
                    parameter_id=target_param_id,
                    calculated_value=computed_value,
                    formatted_value=str(computed_value),
                    is_out_of_range=False,
                )
            )

        # 8. Persist immutable CalculationRecord
        serializable_inputs = {
            k: (float(v) if isinstance(v, Decimal) else v) for k, v in inputs_dict.items()
        }
        calc_record = CalculationRecord(
            tenant_id=tenant_id,
            formula_version_id=formula_version.id,
            test_id=test_record.id,
            datasheet_record_id=datasheet.id,
            datasheet_version_number=datasheet.version,
            engine_version="1.0.0",
            inputs=serializable_inputs,
            outputs=outputs_dict,
            calculated_by_user_id=user_id,
            calculated_at=now,
            rounding_places=rounding,
            status=calc_status,
            error_message=calc_error,
        )
        db.add(calc_record)
        await db.flush()

        return DatasheetCalculationResponse(
            datasheet_id=datasheet.id,
            calculation_record_id=calc_record.id,
            formula_id=test_record.pinned_formula_id,
            formula_version_id=formula_version.id,
            formula_version_number=formula_version.version_number,
            status=calc_status,
            inputs=serializable_inputs,
            outputs=outputs_dict,
            results=results_list,
            rounding_places=rounding,
            calculated_at=now,
            error_message=calc_error,
        )

    @classmethod
    async def validate_datasheet(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        datasheet_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> DatasheetValidationResponse:
        """Executes pre-submission validation matrix and evaluates out-of-range action policy."""
        await set_tenant_context(db, tenant_id)

        # 1. Load DatasheetRecord
        ds_stmt = select(DatasheetRecord).where(
            DatasheetRecord.id == datasheet_id,
            DatasheetRecord.tenant_id == tenant_id,
        )
        datasheet = (await db.execute(ds_stmt)).scalars().first()
        if not datasheet:
            raise NotFoundError("Datasheet record not found.")

        if datasheet.is_locked:
            raise ConflictError("Datasheet is locked and cannot be validated.")

        # 2. Load DatasheetTemplate + dynamic formula parameters
        tpl_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.id == datasheet.template_id,
            and_(
                (DatasheetTemplate.tenant_id == tenant_id) | (DatasheetTemplate.tenant_id.is_(None))
            ),
        )
        template = (await db.execute(tpl_stmt)).scalars().first()
        from app.modules.testing_execution.datasheet_service import DatasheetService

        tr_row = (
            (
                await db.execute(
                    select(TestRecord).where(
                        TestRecord.id == datasheet.test_record_id,
                        TestRecord.tenant_id == tenant_id,
                    )
                )
            )
            .scalars()
            .first()
        )
        f_master, f_ver, out_u = (None, None, None)
        if tr_row is not None:
            (
                f_master,
                f_ver,
                out_u,
            ) = await DatasheetService.resolve_effective_formula_for_test_record(
                db=db,
                tenant_id=tenant_id,
                test_record=tr_row,
                template=template,
                sync_if_unlocked=True,
                datasheet_locked=datasheet.is_locked,
            )
        parameters = DatasheetService.build_effective_parameters(
            template=template,
            formula=f_master,
            formula_version=f_ver,
            output_unit_symbol=out_u,
        )

        # 3. Load ValidationPolicy for this tenant
        pol_stmt = (
            select(ValidationPolicy)
            .where(ValidationPolicy.tenant_id == tenant_id)
            .order_by(ValidationPolicy.created_at.desc())
        )
        policy = (await db.execute(pol_stmt)).scalars().first()
        out_of_range_action = policy.out_of_range_action if policy else "REQUIRE_REASON"

        # 4. Load current field values and observations
        fv_stmt = select(DatasheetFieldValue).where(
            DatasheetFieldValue.datasheet_record_id == datasheet.id,
            DatasheetFieldValue.tenant_id == tenant_id,
        )
        field_values = {fv.parameter_id: fv for fv in (await db.execute(fv_stmt)).scalars().all()}

        blocking_errors: list[ValidationDiagnosticItem] = []
        warnings: list[ValidationDiagnosticItem] = []
        requires_supervisor_approval = False

        # 5. Check Mandatory Parameters
        for p in parameters:
            p_id = p.get("id")
            p_label = p.get("label", p_id)
            is_required = p.get("required", False)

            fv = field_values.get(p_id)
            has_value = fv is not None and (
                fv.text_value is not None
                or fv.numeric_value is not None
                or fv.boolean_value is not None
                or fv.json_value is not None
            )

            if is_required and not has_value:
                blocking_errors.append(
                    ValidationDiagnosticItem(
                        code="MISSING_REQUIRED_FIELD",
                        message=f"Mandatory parameter '{p_label}' has not been recorded.",
                        parameter_id=p_id,
                        severity="ERROR",
                    )
                )

            # Check Numeric Limits (Out-of-Range)
            if fv and fv.numeric_value is not None:
                val = Decimal(str(fv.numeric_value))
                min_val = (
                    Decimal(str(p["min_value"]))
                    if "min_value" in p and p["min_value"] is not None
                    else None
                )
                max_val = (
                    Decimal(str(p["max_value"]))
                    if "max_value" in p and p["max_value"] is not None
                    else None
                )

                is_out = (min_val is not None and val < min_val) or (
                    max_val is not None and val > max_val
                )
                if is_out:
                    fv.is_out_of_range = True
                    # Evaluate laboratory policy
                    if out_of_range_action == "WARN":
                        warnings.append(
                            ValidationDiagnosticItem(
                                code="OUT_OF_RANGE_WARNING",
                                message=f"Parameter '{p_label}' ({val}) is outside standard range [{min_val}, {max_val}].",
                                parameter_id=p_id,
                                severity="WARNING",
                            )
                        )
                    elif out_of_range_action == "CONFIRM":
                        warnings.append(
                            ValidationDiagnosticItem(
                                code="OUT_OF_RANGE_CONFIRMATION",
                                message=f"Parameter '{p_label}' ({val}) exceeds limits. Technician confirmation required.",
                                parameter_id=p_id,
                                severity="WARNING",
                                action_required="CONFIRM_OUT_OF_RANGE",
                            )
                        )
                    elif out_of_range_action == "REQUIRE_REASON":
                        if not fv.out_of_range_reason:
                            blocking_errors.append(
                                ValidationDiagnosticItem(
                                    code="OUT_OF_RANGE_REASON_REQUIRED",
                                    message=f"Parameter '{p_label}' ({val}) is out of range. Out-of-range reason is mandatory.",
                                    parameter_id=p_id,
                                    severity="ERROR",
                                    action_required="PROVIDE_REASON",
                                )
                            )
                        else:
                            warnings.append(
                                ValidationDiagnosticItem(
                                    code="OUT_OF_RANGE_JUSTIFIED",
                                    message=f"Parameter '{p_label}' is out of range with justification: {fv.out_of_range_reason}",
                                    parameter_id=p_id,
                                    severity="WARNING",
                                )
                            )
                    elif out_of_range_action == "MANDATORY_APPROVAL":
                        requires_supervisor_approval = True
                        warnings.append(
                            ValidationDiagnosticItem(
                                code="OUT_OF_RANGE_MANDATORY_APPROVAL",
                                message=f"Parameter '{p_label}' is out of range. Mandatory Section Head approval will be required.",
                                parameter_id=p_id,
                                severity="WARNING",
                            )
                        )

        # 6. Check Calculated Parameters
        for p in parameters:
            p_id = p.get("id")
            p_type = p.get("field_type")
            if p_type == "CALCULATED":
                fv = field_values.get(p_id)
                if not fv or fv.numeric_value is None:
                    blocking_errors.append(
                        ValidationDiagnosticItem(
                            code="CALCULATION_NOT_EXECUTED",
                            message=f"Calculated parameter '{p.get('label', p_id)}' has not been calculated.",
                            parameter_id=p_id,
                            severity="ERROR",
                            action_required="TRIGGER_CALCULATION",
                        )
                    )

        now = datetime.now(UTC)
        is_valid = len(blocking_errors) == 0

        # 7. Persist TestValidationRecord
        val_record = TestValidationRecord(
            tenant_id=tenant_id,
            datasheet_record_id=datasheet.id,
            validation_type="PRE_SUBMISSION_FULL",
            is_valid=is_valid,
            blocking_errors=[e.model_dump() for e in blocking_errors],
            warnings=[w.model_dump() for w in warnings],
            validated_by_user_id=user_id,
            validated_at=now,
        )
        db.add(val_record)

        # 8. Update Datasheet Status
        datasheet.status = "READY_TO_SUBMIT" if is_valid else "VALIDATION_FAILED"
        datasheet.updated_at = now
        await db.flush()

        return DatasheetValidationResponse(
            datasheet_id=datasheet.id,
            is_valid=is_valid,
            status=datasheet.status,
            blocking_errors=blocking_errors,
            warnings=warnings,
            out_of_range_action=out_of_range_action,
            requires_supervisor_approval=requires_supervisor_approval,
            validated_at=now,
        )
