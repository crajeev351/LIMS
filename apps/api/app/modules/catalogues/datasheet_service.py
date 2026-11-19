"""Service layer for Datasheet Parameter Builder and Versioned Templates."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.catalogues.datasheet_schemas import (
    CalculationBindingSchema,
    CreateDatasheetTemplateRequest,
    DatasheetFieldType,
    DatasheetParameterSchema,
    DatasheetTemplateListResponse,
    DatasheetTemplateResponse,
    UpdateDatasheetTemplateRequest,
)
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import DatasheetTemplate
from app.modules.formulas.models import CalculationFormula


class DatasheetService:
    """Business operations for configurable datasheet templates and parameter definitions."""

    @staticmethod
    def _to_response(template: DatasheetTemplate) -> DatasheetTemplateResponse:
        """Converts DatasheetTemplate model instance to DatasheetTemplateResponse."""
        return DatasheetTemplateResponse(
            id=template.id,
            tenant_id=template.tenant_id,
            master_test_id=template.master_test_id,
            master_test_code=template.master_test.code if template.master_test else None,
            master_test_name=template.master_test.name if template.master_test else None,
            code=template.code,
            name=template.name,
            version=template.version,
            is_active=template.is_active,
            is_published=template.is_published,
            parameters=template.parameters,
            calculation_bindings=template.calculation_bindings,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )

    @classmethod
    async def _validate_bindings(
        cls,
        db: AsyncSession,
        bindings: CalculationBindingSchema,
        parameters: list[DatasheetParameterSchema] | list[dict],
        tenant_id: uuid.UUID | None,
    ) -> None:
        """Validates that referenced calculation formula and parameter mappings exist."""
        # 1. Validate formula exists and is accessible
        f_stmt = select(CalculationFormula).where(CalculationFormula.id == bindings.formula_id)
        if tenant_id is not None:
            f_stmt = f_stmt.where(
                or_(
                    CalculationFormula.tenant_id.is_(None),
                    CalculationFormula.tenant_id == tenant_id,
                )
            )
        formula = (await db.execute(f_stmt)).scalar_one_or_none()
        if not formula:
            raise NotFoundError(f"Calculation formula with ID '{bindings.formula_id}' not found.")

        # 2. Extract declared parameter IDs
        declared_ids = {
            p.id if isinstance(p, DatasheetParameterSchema) else p["id"] for p in parameters
        }

        # 3. Check parameter mappings
        for formula_var, ds_param_id in bindings.parameter_mappings.items():
            if ds_param_id not in declared_ids:
                raise ValidationError(
                    f"Calculation binding maps formula variable '{formula_var}' to "
                    f"non-existent datasheet parameter ID '{ds_param_id}'."
                )

        # 4. Check output parameter if set
        if bindings.output_parameter_id and bindings.output_parameter_id not in declared_ids:
            raise ValidationError(
                f"Calculation output parameter ID '{bindings.output_parameter_id}' "
                "does not exist in datasheet parameters."
            )

    @classmethod
    def _validate_parameters(cls, parameters: list[DatasheetParameterSchema]) -> None:
        """Enforces parameter uniqueness and domain bounds."""
        param_ids = set()
        for p in parameters:
            if p.id in param_ids:
                raise ValidationError(f"Duplicate parameter ID '{p.id}' in datasheet template.")
            param_ids.add(p.id)

            if p.min_value is not None and p.max_value is not None and p.min_value > p.max_value:
                raise ValidationError(
                    f"Parameter '{p.id}' minimum boundary ({p.min_value}) cannot exceed "
                    f"maximum boundary ({p.max_value})."
                )

            if p.field_type == DatasheetFieldType.SELECT and not p.options:
                raise ValidationError(
                    f"Parameter '{p.id}' of type SELECT must provide dropdown options."
                )

    @classmethod
    async def create_template(
        cls,
        db: AsyncSession,
        payload: CreateDatasheetTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> DatasheetTemplateResponse:
        """Creates a new Version 1 datasheet template in draft state."""
        code = payload.code.strip()

        # Check code uniqueness for version 1
        dup_stmt = select(DatasheetTemplate).where(
            DatasheetTemplate.code == code, DatasheetTemplate.version == 1
        )
        if tenant_id is None:
            dup_stmt = dup_stmt.where(DatasheetTemplate.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(DatasheetTemplate.tenant_id == tenant_id)

        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(f"A datasheet template with code '{code}' already exists.")

        cls._validate_parameters(payload.parameters)

        # Validate master_test_id if provided
        if payload.master_test_id:
            t_stmt = select(MasterTest).where(MasterTest.id == payload.master_test_id)
            if tenant_id is not None:
                t_stmt = t_stmt.where(
                    or_(
                        MasterTest.tenant_id.is_(None),
                        MasterTest.tenant_id == tenant_id,
                    )
                )
            if not (await db.execute(t_stmt)).scalar_one_or_none():
                raise NotFoundError(f"Master test with ID '{payload.master_test_id}' not found.")

        # Validate calculation bindings if provided
        if payload.calculation_bindings:
            await cls._validate_bindings(
                db, payload.calculation_bindings, payload.parameters, tenant_id
            )

        template = DatasheetTemplate(
            tenant_id=tenant_id,
            master_test_id=payload.master_test_id,
            code=code,
            name=payload.name.strip(),
            version=1,
            is_active=True,
            is_published=False,
            parameters=[p.model_dump(mode="json") for p in payload.parameters],
            calculation_bindings=payload.calculation_bindings.model_dump(mode="json")
            if payload.calculation_bindings
            else None,
        )
        db.add(template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DATASHEET_TEMPLATE",
            entity_id=template.id,
            action="CREATE",
            after_state={"code": template.code, "version": template.version, "name": template.name},
        )

        return await cls.get_template(db, template.id, tenant_id=tenant_id)

    @classmethod
    async def list_templates(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        master_test_id: uuid.UUID | None = None,
        search: str | None = None,
        is_active: bool | None = True,
        is_published: bool | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> DatasheetTemplateListResponse:
        """Lists datasheet templates accessible to caller with pagination."""
        stmt = select(DatasheetTemplate).options(selectinload(DatasheetTemplate.master_test))

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    DatasheetTemplate.tenant_id.is_(None),
                    DatasheetTemplate.tenant_id == tenant_id,
                )
            )

        if master_test_id:
            stmt = stmt.where(DatasheetTemplate.master_test_id == master_test_id)

        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    DatasheetTemplate.code.ilike(pattern),
                    DatasheetTemplate.name.ilike(pattern),
                )
            )

        if is_active is not None:
            stmt = stmt.where(DatasheetTemplate.is_active.is_(is_active))

        if is_published is not None:
            stmt = stmt.where(DatasheetTemplate.is_published.is_(is_published))

        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total_count = (await db.execute(count_stmt)).scalar_one()

        stmt = stmt.order_by(DatasheetTemplate.code.asc(), DatasheetTemplate.version.desc())
        offset = (page - 1) * page_size
        stmt = stmt.offset(offset).limit(page_size)

        rows = (await db.execute(stmt)).scalars().all()
        return DatasheetTemplateListResponse(
            templates=[cls._to_response(t) for t in rows],
            total=total_count,
            page=page,
            page_size=page_size,
        )

    @classmethod
    async def get_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> DatasheetTemplateResponse:
        """Retrieves a single datasheet template by ID."""
        stmt = (
            select(DatasheetTemplate)
            .options(selectinload(DatasheetTemplate.master_test))
            .where(DatasheetTemplate.id == template_id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    DatasheetTemplate.tenant_id.is_(None),
                    DatasheetTemplate.tenant_id == tenant_id,
                )
            )

        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        return cls._to_response(template)

    @classmethod
    async def update_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: UpdateDatasheetTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> DatasheetTemplateResponse:
        """Updates an unlocked datasheet template. Fails if already published."""
        stmt = select(DatasheetTemplate).where(DatasheetTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        if tenant_id is not None and template.tenant_id is None:
            raise ForbiddenError(
                "Platform master templates can only be modified by Super Administrators."
            )

        if tenant_id is not None and template.tenant_id != tenant_id:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        if template.is_published:
            raise ConflictError(
                "Published datasheet templates are immutable. "
                "Please create a new version revision instead."
            )

        if payload.name is not None:
            template.name = payload.name.strip()

        if payload.master_test_id is not None:
            t_stmt = select(MasterTest).where(MasterTest.id == payload.master_test_id)
            if tenant_id is not None:
                t_stmt = t_stmt.where(
                    or_(
                        MasterTest.tenant_id.is_(None),
                        MasterTest.tenant_id == tenant_id,
                    )
                )
            if not (await db.execute(t_stmt)).scalar_one_or_none():
                raise NotFoundError(f"Master test with ID '{payload.master_test_id}' not found.")
            template.master_test_id = payload.master_test_id

        if payload.parameters is not None:
            cls._validate_parameters(payload.parameters)
            template.parameters = [p.model_dump(mode="json") for p in payload.parameters]

        if payload.calculation_bindings is not None:
            await cls._validate_bindings(
                db,
                payload.calculation_bindings,
                payload.parameters or template.parameters,
                tenant_id,
            )
            template.calculation_bindings = payload.calculation_bindings.model_dump(mode="json")

        if payload.is_active is not None:
            template.is_active = payload.is_active

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DATASHEET_TEMPLATE",
            entity_id=template.id,
            action="UPDATE",
            after_state={"code": template.code, "version": template.version, "name": template.name},
        )
        return await cls.get_template(db, template.id, tenant_id=tenant_id)

    @classmethod
    async def publish_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> DatasheetTemplateResponse:
        """Locks and marks a datasheet template as published."""
        stmt = select(DatasheetTemplate).where(DatasheetTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        if tenant_id is not None and template.tenant_id is None:
            raise ForbiddenError(
                "Platform master templates can only be modified by Super Administrators."
            )

        if tenant_id is not None and template.tenant_id != tenant_id:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        template.is_published = True
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DATASHEET_TEMPLATE",
            entity_id=template.id,
            action="PUBLISH",
            after_state={"code": template.code, "version": template.version, "is_published": True},
        )

        return await cls.get_template(db, template.id, tenant_id=tenant_id)

    @classmethod
    async def create_new_version(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: CreateDatasheetTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> DatasheetTemplateResponse:
        """Creates a new version revision for an existing template code."""
        base = await cls.get_template(db, template_id, tenant_id=tenant_id)

        if tenant_id is not None and base.tenant_id is None:
            raise ForbiddenError(
                "Platform master templates can only be modified by Super Administrators."
            )

        cls._validate_parameters(payload.parameters)

        if payload.calculation_bindings:
            await cls._validate_bindings(
                db, payload.calculation_bindings, payload.parameters, tenant_id
            )

        # Get highest version for this code
        v_stmt = select(func.max(DatasheetTemplate.version)).where(
            DatasheetTemplate.code == base.code
        )
        if tenant_id is None:
            v_stmt = v_stmt.where(DatasheetTemplate.tenant_id.is_(None))
        else:
            v_stmt = v_stmt.where(DatasheetTemplate.tenant_id == tenant_id)

        max_v = (await db.execute(v_stmt)).scalar_one() or 1
        new_v = max_v + 1

        new_template = DatasheetTemplate(
            tenant_id=tenant_id,
            master_test_id=payload.master_test_id or base.master_test_id,
            code=base.code,
            name=payload.name.strip(),
            version=new_v,
            is_active=True,
            is_published=False,
            parameters=[p.model_dump(mode="json") for p in payload.parameters],
            calculation_bindings=payload.calculation_bindings.model_dump(mode="json")
            if payload.calculation_bindings
            else None,
        )
        db.add(new_template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DATASHEET_TEMPLATE",
            entity_id=new_template.id,
            action="CREATE_VERSION",
            after_state={
                "code": new_template.code,
                "version": new_template.version,
                "name": new_template.name,
            },
        )

        return await cls.get_template(db, new_template.id, tenant_id=tenant_id)

    @classmethod
    async def delete_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes an unpublished datasheet template. Published templates cannot be deleted."""
        stmt = select(DatasheetTemplate).where(DatasheetTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        if tenant_id is not None and template.tenant_id is None:
            raise ForbiddenError(
                "Platform master templates can only be modified by Super Administrators."
            )

        if tenant_id is not None and template.tenant_id != tenant_id:
            raise NotFoundError(f"Datasheet template with ID '{template_id}' not found.")

        if template.is_published:
            raise ConflictError(
                "Published datasheet templates are immutable and cannot be deleted."
            )

        await db.delete(template)
        await db.flush()
