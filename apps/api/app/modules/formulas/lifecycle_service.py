"""Service layer for Formula Versioning, Approval Workflow, and Sandbox Validation."""

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.catalogues.models import MeasurementUnit
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.formulas.evaluator import SafeFormulaEvaluator
from app.modules.formulas.exceptions import FormulaEngineError
from app.modules.formulas.models import (
    CalculationFormula,
    CalculationRecord,
    FormulaApproval,
    FormulaVersion,
)
from app.modules.formulas.parser import (
    extract_variables,
    serialize_ast,
    validate_and_parse_ast,
)
from app.modules.formulas.schemas import (
    CreateDraftVersionRequest,
    CreateFormulaRequest,
    FormulaListResponse,
    FormulaResponse,
    FormulaVersionResponse,
    FormulaVersionStatus,
    SandboxExecutionRequest,
    SandboxExecutionResponse,
    UpdateFormulaDraftRequest,
)


class FormulaLifecycleService:
    """Business operations for Calculation Formulas and Version Lifecycles."""

    @staticmethod
    def _to_version_response(version: FormulaVersion) -> FormulaVersionResponse:
        """Converts FormulaVersion model to Pydantic response."""
        return FormulaVersionResponse(
            id=version.id,
            tenant_id=version.tenant_id,
            formula_id=version.formula_id,
            version_number=version.version_number,
            expression=version.expression,
            ast_representation=version.ast_representation,
            input_parameters=version.input_parameters,
            output_unit_id=version.output_unit_id,
            output_unit_symbol=version.output_unit.symbol if version.output_unit else None,
            rounding_places=version.rounding_places,
            status=version.status,
            is_locked=version.is_locked,
            approved_by_user_id=version.approved_by_user_id,
            approved_at=version.approved_at,
            change_summary=version.change_summary,
            created_at=version.created_at,
            updated_at=version.updated_at,
        )

    @classmethod
    def _to_formula_response(cls, formula: CalculationFormula) -> FormulaResponse:
        """Converts CalculationFormula model with all linked versions."""
        versions = [cls._to_version_response(v) for v in formula.versions]
        current_version = None
        if formula.current_version_id:
            current_version = next(
                (v for v in versions if v.id == formula.current_version_id), None
            )

        curr_expr = (
            current_version.expression
            if current_version
            else (versions[0].expression if versions else None)
        )
        out_unit = (
            current_version.output_unit_symbol
            if current_version and current_version.output_unit_symbol
            else (versions[0].output_unit_symbol if versions else None)
        )
        curr_ver_num = (
            current_version.version_number
            if current_version
            else (versions[0].version_number if versions else 1)
        )

        return FormulaResponse(
            id=formula.id,
            tenant_id=formula.tenant_id,
            code=formula.code,
            name=formula.name,
            description=formula.description,
            is_active=formula.is_active,
            current_version_id=formula.current_version_id,
            current_version=current_version,
            current_expression=curr_expr,
            return_unit=out_unit,
            current_version_number=curr_ver_num,
            versions=versions,
            created_at=formula.created_at,
            updated_at=formula.updated_at,
        )

    @classmethod
    async def create_formula(
        cls,
        db: AsyncSession,
        payload: CreateFormulaRequest,
        tenant_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
    ) -> FormulaResponse:
        """Creates a new calculation formula with initial Version 1 in DRAFT state."""
        code = payload.code.strip()

        # Check code uniqueness
        dup_stmt = select(CalculationFormula).where(CalculationFormula.code == code)
        if tenant_id is None:
            dup_stmt = dup_stmt.where(CalculationFormula.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(CalculationFormula.tenant_id == tenant_id)

        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(f"A formula with code '{code}' already exists in this scope.")

        # Validate expression using AST parser
        try:
            tree = validate_and_parse_ast(payload.expression)
        except FormulaEngineError as exc:
            raise ValidationError(f"Invalid formula expression: {exc}") from exc

        # Extract required variables and ensure they are declared
        extracted_vars = extract_variables(tree)
        declared_names = {p.name for p in payload.input_parameters}
        missing_declarations = [v for v in extracted_vars if v not in declared_names]
        if missing_declarations:
            raise ValidationError(
                f"Formula references undeclared variables: {', '.join(sorted(missing_declarations))}. "
                "All variables used in expression must be declared in input_parameters."
            )

        # Validate output_unit_id if provided
        if payload.output_unit_id:
            u_stmt = select(MeasurementUnit).where(MeasurementUnit.id == payload.output_unit_id)
            if tenant_id is not None:
                u_stmt = u_stmt.where(
                    or_(
                        MeasurementUnit.tenant_id.is_(None),
                        MeasurementUnit.tenant_id == tenant_id,
                    )
                )
            if not (await db.execute(u_stmt)).scalar_one_or_none():
                raise NotFoundError(
                    f"Measurement unit with ID '{payload.output_unit_id}' not found."
                )

        # Create formula master
        formula = CalculationFormula(
            tenant_id=tenant_id,
            code=code,
            name=payload.name.strip(),
            description=payload.description.strip() if payload.description else None,
            is_active=True,
        )
        db.add(formula)
        await db.flush()

        # Create initial Version 1 (DRAFT)
        initial_version = FormulaVersion(
            tenant_id=tenant_id,
            formula_id=formula.id,
            version_number=1,
            expression=payload.expression.strip(),
            ast_representation=serialize_ast(tree),
            input_parameters=[p.model_dump() for p in payload.input_parameters],
            output_unit_id=payload.output_unit_id,
            rounding_places=payload.rounding_places,
            status=FormulaVersionStatus.DRAFT.value,
            is_locked=False,
            change_summary="Initial formula draft version",
        )
        db.add(initial_version)
        await db.flush()

        if user_id:
            db.add(
                FormulaApproval(
                    formula_version_id=initial_version.id,
                    stage="SUBMITTED",
                    action_by_user_id=user_id,
                    comments="Initial formula draft created",
                )
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CALCULATION_FORMULA",
            entity_id=formula.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "code": formula.code,
                "name": formula.name,
                "initial_version_id": str(initial_version.id),
            },
        )

        return await cls.get_formula(db, formula.id, tenant_id=tenant_id)

    @classmethod
    async def list_formulas(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        search: str | None = None,
        is_active: bool | None = True,
        page: int = 1,
        page_size: int = 50,
    ) -> FormulaListResponse:
        """Lists formulas with their version history."""
        stmt = select(CalculationFormula).options(
            selectinload(CalculationFormula.versions).selectinload(FormulaVersion.output_unit)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    CalculationFormula.tenant_id.is_(None),
                    CalculationFormula.tenant_id == tenant_id,
                )
            )

        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    CalculationFormula.code.ilike(pattern),
                    CalculationFormula.name.ilike(pattern),
                )
            )

        if is_active is not None:
            stmt = stmt.where(CalculationFormula.is_active.is_(is_active))

        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total_count = (await db.execute(count_stmt)).scalar_one()

        stmt = stmt.order_by(CalculationFormula.code.asc())
        offset = (page - 1) * page_size
        stmt = stmt.offset(offset).limit(page_size)

        rows = (await db.execute(stmt)).scalars().all()
        items = [cls._to_formula_response(f) for f in rows]
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        return FormulaListResponse(
            formulas=items,
            items=items,
            total=total_count,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    @classmethod
    async def get_formula(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> FormulaResponse:
        """Retrieves a single formula with full version history."""
        stmt = (
            select(CalculationFormula)
            .options(
                selectinload(CalculationFormula.versions).selectinload(FormulaVersion.output_unit)
            )
            .where(CalculationFormula.id == formula_id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    CalculationFormula.tenant_id.is_(None),
                    CalculationFormula.tenant_id == tenant_id,
                )
            )

        formula = (await db.execute(stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Formula with ID '{formula_id}' not found.")

        return cls._to_formula_response(formula)

    @classmethod
    async def update_draft_version(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        version_id: uuid.UUID,
        payload: UpdateFormulaDraftRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> FormulaVersionResponse:
        """Updates an unlocked DRAFT version. Fails if version is already published/locked."""
        f_stmt = select(CalculationFormula).where(CalculationFormula.id == formula_id)
        formula = (await db.execute(f_stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Formula with ID '{formula_id}' not found.")

        if tenant_id is not None and formula.tenant_id is None:
            raise ForbiddenError(
                "Platform master formulas can only be modified by Super Administrators."
            )

        v_stmt = (
            select(FormulaVersion)
            .options(selectinload(FormulaVersion.output_unit))
            .where(FormulaVersion.id == version_id, FormulaVersion.formula_id == formula_id)
        )
        version = (await db.execute(v_stmt)).scalar_one_or_none()
        if not version:
            raise NotFoundError(f"Formula version with ID '{version_id}' not found.")

        # Immutability assertion
        if version.is_locked or version.status == FormulaVersionStatus.PUBLISHED.value:
            raise ConflictError(
                "Published formula versions are locked and immutable. "
                "Please create a new draft version instead."
            )

        if payload.name is not None:
            formula.name = payload.name.strip()
        if payload.description is not None:
            formula.description = payload.description.strip() if payload.description else None

        if payload.output_unit_id is not None:
            version.output_unit_id = payload.output_unit_id
        if payload.rounding_places is not None:
            version.rounding_places = payload.rounding_places
        if payload.change_summary is not None:
            version.change_summary = (
                payload.change_summary.strip() if payload.change_summary else None
            )

        if payload.input_parameters is not None:
            version.input_parameters = [p.model_dump() for p in payload.input_parameters]

        if payload.expression is not None:
            clean_expr = payload.expression.strip()
            try:
                tree = validate_and_parse_ast(clean_expr)
            except FormulaEngineError as exc:
                raise ValidationError(f"Invalid formula expression: {exc}") from exc

            extracted_vars = extract_variables(tree)
            declared_names = {p["name"] for p in version.input_parameters}
            missing_declarations = [v for v in extracted_vars if v not in declared_names]
            if missing_declarations:
                raise ValidationError(
                    f"Formula references undeclared variables: {', '.join(sorted(missing_declarations))}."
                )

            version.expression = clean_expr
            version.ast_representation = serialize_ast(tree)

        await db.flush()
        # Reload version
        v_reload = (await db.execute(v_stmt)).scalar_one()
        return cls._to_version_response(v_reload)

    @classmethod
    async def create_new_draft_version(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        payload: CreateDraftVersionRequest,
        tenant_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
    ) -> FormulaVersionResponse:
        """Bumps version number and creates a new DRAFT version for the formula."""
        f_stmt = (
            select(CalculationFormula)
            .options(selectinload(CalculationFormula.versions))
            .where(CalculationFormula.id == formula_id)
        )
        formula = (await db.execute(f_stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Formula with ID '{formula_id}' not found.")

        if tenant_id is not None and formula.tenant_id is None:
            raise ForbiddenError(
                "Platform master formulas can only be modified by Super Administrators."
            )

        try:
            tree = validate_and_parse_ast(payload.expression)
        except FormulaEngineError as exc:
            raise ValidationError(f"Invalid formula expression: {exc}") from exc

        extracted_vars = extract_variables(tree)
        declared_names = {p.name for p in payload.input_parameters}
        missing_declarations = [v for v in extracted_vars if v not in declared_names]
        if missing_declarations:
            raise ValidationError(
                f"Formula references undeclared variables: {', '.join(sorted(missing_declarations))}."
            )

        max_v = max([v.version_number for v in formula.versions], default=0)
        next_v = max_v + 1

        new_version = FormulaVersion(
            tenant_id=tenant_id,
            formula_id=formula.id,
            version_number=next_v,
            expression=payload.expression.strip(),
            ast_representation=serialize_ast(tree),
            input_parameters=[p.model_dump() for p in payload.input_parameters],
            output_unit_id=payload.output_unit_id,
            rounding_places=payload.rounding_places,
            status=FormulaVersionStatus.DRAFT.value,
            is_locked=False,
            change_summary=payload.change_summary.strip() if payload.change_summary else None,
        )
        db.add(new_version)
        await db.flush()

        if user_id:
            db.add(
                FormulaApproval(
                    formula_version_id=new_version.id,
                    stage="SUBMITTED",
                    action_by_user_id=user_id,
                    comments=payload.change_summary or "New draft version created",
                )
            )

        v_stmt = (
            select(FormulaVersion)
            .options(selectinload(FormulaVersion.output_unit))
            .where(FormulaVersion.id == new_version.id)
        )
        v_loaded = (await db.execute(v_stmt)).scalar_one()
        return cls._to_version_response(v_loaded)

    @classmethod
    async def publish_version(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        version_id: uuid.UUID,
        user_id: uuid.UUID | None,
        change_summary: str | None = None,
        tenant_id: uuid.UUID | None = None,
    ) -> FormulaResponse:
        """Approves and locks a formula version, pointing parent formula current_version_id to it."""
        f_stmt = (
            select(CalculationFormula)
            .options(
                selectinload(CalculationFormula.versions).selectinload(FormulaVersion.output_unit)
            )
            .where(CalculationFormula.id == formula_id)
        )
        formula = (await db.execute(f_stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Formula with ID '{formula_id}' not found.")

        if tenant_id is not None and formula.tenant_id is None:
            raise ForbiddenError(
                "Platform master formulas can only be modified by Super Administrators."
            )

        version = next((v for v in formula.versions if v.id == version_id), None)
        if not version:
            raise NotFoundError(f"Formula version with ID '{version_id}' not found.")

        # Check segregation of duties: author who submitted cannot approve
        if user_id:
            sub_stmt = select(FormulaApproval).where(
                FormulaApproval.formula_version_id == version.id,
                FormulaApproval.stage == "SUBMITTED",
            )
            submission = (await db.execute(sub_stmt)).scalars().first()
            if submission and submission.action_by_user_id == user_id:
                raise ForbiddenError(
                    "Segregation of duties violation: The author who submitted the formula version "
                    "cannot approve or publish it."
                )

        # Lock and publish
        version.status = FormulaVersionStatus.PUBLISHED.value
        version.is_locked = True
        version.approved_by_user_id = user_id
        version.approved_at = datetime.now(UTC)
        if change_summary:
            version.change_summary = change_summary.strip()

        formula.current_version_id = version.id

        if user_id:
            db.add(
                FormulaApproval(
                    formula_version_id=version.id,
                    stage="PUBLISHED",
                    action_by_user_id=user_id,
                    comments=change_summary or "Version approved and published",
                )
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="FORMULA_VERSION",
            entity_id=version.id,
            action="PUBLISH",
            changed_by_user_id=user_id,
            after_state={
                "formula_code": formula.code,
                "version_number": version.version_number,
                "status": version.status,
                "is_locked": version.is_locked,
            },
        )

        await db.flush()

        # Real-time sync: refresh linked MasterTest datasheet templates & unlocked test records
        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.catalogues.master_test_service import MasterTestService
        from app.modules.catalogues.models import MasterTest
        from app.modules.testing_execution.datasheet_service import DatasheetService

        if tenant_id is None:
            await set_super_admin_context(db, True)
        linked_mts = list(
            (
                await db.execute(
                    select(MasterTest).where(
                        MasterTest.formula_id == formula.id,
                        MasterTest.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        for mt in linked_mts:
            await DatasheetService.ensure_template_for_master_test(db, mt, formula_id=formula.id)
            await MasterTestService._sync_unlocked_test_records_for_master_test(db, mt)

        return cls._to_formula_response(formula)

    @classmethod
    async def record_calculation(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        formula_version_id: uuid.UUID,
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        calculated_by_user_id: uuid.UUID | None = None,
        test_id: uuid.UUID | None = None,
        sample_id: uuid.UUID | None = None,
    ) -> CalculationRecord:
        """Appends an immutable calculation snapshot ledger record adhering to ISO 17025."""

        def _clean_json(obj: Any) -> Any:
            if isinstance(obj, Decimal):
                return str(obj)
            if isinstance(obj, dict):
                return {k: _clean_json(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_clean_json(v) for v in obj]
            return obj

        record = CalculationRecord(
            tenant_id=tenant_id,
            formula_version_id=formula_version_id,
            test_id=test_id,
            sample_id=sample_id,
            inputs=_clean_json(inputs),
            outputs=_clean_json(outputs),
            calculated_by_user_id=calculated_by_user_id,
        )
        db.add(record)
        await db.flush()
        return record

    @classmethod
    async def delete_draft_version(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        version_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes an un-published DRAFT version. Published versions cannot be deleted."""
        v_stmt = select(FormulaVersion).where(
            FormulaVersion.id == version_id, FormulaVersion.formula_id == formula_id
        )
        version = (await db.execute(v_stmt)).scalar_one_or_none()
        if not version:
            raise NotFoundError(f"Formula version with ID '{version_id}' not found.")

        if version.is_locked or version.status == FormulaVersionStatus.PUBLISHED.value:
            raise ConflictError(
                "Published formula versions are strictly immutable and cannot be deleted."
            )

        await db.delete(version)
        await db.flush()

    @classmethod
    async def delete_formula(
        cls,
        db: AsyncSession,
        formula_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes a calculation formula, its versions, and unlinks it wherever it is linked."""
        stmt = select(CalculationFormula).where(CalculationFormula.id == formula_id)
        if tenant_id is not None:
            stmt = stmt.where(CalculationFormula.tenant_id == tenant_id)
        else:
            stmt = stmt.where(CalculationFormula.tenant_id.is_(None))
        formula = (await db.execute(stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Calculation formula with ID '{formula_id}' not found.")

        # 1. Clear current_version_id to break circular foreign key dependency
        formula.current_version_id = None
        await db.flush()

        # 2. Unlink from Master Tests (reflect wherever it is linked)
        from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
        from app.modules.configuration.models import DatasheetTemplate

        await db.execute(
            update(MasterTest).where(MasterTest.formula_id == formula_id).values(formula_id=None)
        )

        # 3. Unlink from Laboratory Enabled Tests (reflect wherever it is linked)
        await db.execute(
            update(LaboratoryEnabledTest)
            .where(LaboratoryEnabledTest.custom_formula_id == formula_id)
            .values(custom_formula_id=None)
        )

        # 4. Unlink from Datasheet Templates
        ds_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.calculation_bindings.is_not(None)
        )
        ds_res = await db.execute(ds_stmt)
        for ds in ds_res.scalars().all():
            if ds.calculation_bindings and str(ds.calculation_bindings.get("formula_id")) == str(
                formula_id
            ):
                ds.calculation_bindings = None

        # 5. Delete all associated formula versions
        await db.execute(delete(FormulaVersion).where(FormulaVersion.formula_id == formula_id))

        # 6. Delete the formula itself
        await db.delete(formula)
        await db.flush()

    @classmethod
    async def execute_sandbox(
        cls,
        db: AsyncSession,
        payload: SandboxExecutionRequest,
        formula_id: uuid.UUID | None = None,
        version_id: uuid.UUID | None = None,
        tenant_id: uuid.UUID | None = None,
    ) -> SandboxExecutionResponse:
        """Executes formula calculation in an isolated sandbox environment."""
        start_time = time.perf_counter()
        target_expression = payload.expression
        rounding = payload.rounding_places

        if not target_expression:
            if not formula_id or not version_id:
                raise ValidationError(
                    "Must supply either an expression string or formula_id and version_id."
                )

            v_stmt = select(FormulaVersion).where(
                FormulaVersion.id == version_id, FormulaVersion.formula_id == formula_id
            )
            version = (await db.execute(v_stmt)).scalar_one_or_none()
            if not version:
                raise NotFoundError(f"Formula version with ID '{version_id}' not found.")
            target_expression = version.expression
            if rounding is None:
                rounding = version.rounding_places

        try:
            evaluator = SafeFormulaEvaluator(target_expression)
            result = evaluator.evaluate(payload.inputs, rounding_places=rounding)
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 3)

            # If version was tested in sandbox, advance status to SANDBOX_TESTED if currently DRAFT
            if version_id:
                v_obj = (
                    await db.execute(select(FormulaVersion).where(FormulaVersion.id == version_id))
                ).scalar_one_or_none()
                if (
                    v_obj
                    and v_obj.status == FormulaVersionStatus.DRAFT.value
                    and not v_obj.is_locked
                ):
                    v_obj.status = FormulaVersionStatus.SANDBOX_TESTED.value
                    await db.flush()

            return SandboxExecutionResponse(
                success=True,
                result=result,
                variables_required=evaluator.required_variables,
                execution_time_ms=elapsed_ms,
            )
        except FormulaEngineError as exc:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 3)
            return SandboxExecutionResponse(
                success=False,
                error=str(exc),
                execution_time_ms=elapsed_ms,
            )
