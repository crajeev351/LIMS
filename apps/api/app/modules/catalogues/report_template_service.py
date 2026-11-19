"""Service layer for Report Template Definitions, Anti-Tamper Invariants, and Versioning."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.modules.catalogues.report_template_schemas import (
    CreateReportTemplateRequest,
    CreateReportTemplateVersionRequest,
    FooterConfigSchema,
    HeaderConfigSchema,
    LayoutType,
    ReportTemplateListResponse,
    ReportTemplateResponse,
    UpdateReportTemplateRequest,
    normalize_and_validate_quality_fields,
)
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import ReportTemplate


class ReportTemplateService:
    """Business logic for test certificate and report layouts with quality invariant enforcement."""

    @staticmethod
    def _to_response(template: ReportTemplate) -> ReportTemplateResponse:
        """Converts ReportTemplate model instance to ReportTemplateResponse."""
        return ReportTemplateResponse(
            id=template.id,
            tenant_id=template.tenant_id,
            code=template.code,
            name=template.name,
            version=template.version,
            layout_type=template.layout_type,
            header_config=template.header_config,
            footer_config=template.footer_config,
            mandatory_quality_fields=template.mandatory_quality_fields,
            is_active=template.is_active,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )

    @classmethod
    async def create_template(
        cls,
        db: AsyncSession,
        payload: CreateReportTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Creates a new Version 1 report template enforcing quality invariants."""
        code = payload.code.strip()

        # Check code uniqueness for version 1
        dup_stmt = select(ReportTemplate).where(
            ReportTemplate.code == code, ReportTemplate.version == 1
        )
        if tenant_id is None:
            dup_stmt = dup_stmt.where(ReportTemplate.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(ReportTemplate.tenant_id == tenant_id)

        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(
                f"A report template with code '{code}' already exists at version 1."
            )

        # Validate mandatory quality fields invariant
        validated_quality_fields = normalize_and_validate_quality_fields(
            payload.mandatory_quality_fields
        )

        header_dict = (
            payload.header_config.model_dump(mode="json")
            if isinstance(payload.header_config, HeaderConfigSchema)
            else payload.header_config
        )
        footer_dict = (
            payload.footer_config.model_dump(mode="json")
            if isinstance(payload.footer_config, FooterConfigSchema)
            else payload.footer_config
        )

        template = ReportTemplate(
            tenant_id=tenant_id,
            code=code,
            name=payload.name.strip(),
            version=1,
            layout_type=payload.layout_type.value,
            header_config=header_dict,
            footer_config=footer_dict,
            mandatory_quality_fields=validated_quality_fields,
            is_active=payload.is_active,
        )
        db.add(template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=template.id,
            action="CREATE",
            after_state={"code": template.code, "version": template.version, "name": template.name},
        )

        return cls._to_response(template)

    @classmethod
    async def get_template_by_id(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Retrieves a single report template respecting tenant boundaries."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    ReportTemplate.tenant_id.is_(None),
                    ReportTemplate.tenant_id == tenant_id,
                )
            )

        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")
        return cls._to_response(template)

    @classmethod
    async def list_templates(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        layout_type: LayoutType | None = None,
        search: str | None = None,
        is_active: bool | None = True,
        page: int = 1,
        page_size: int = 50,
    ) -> ReportTemplateListResponse:
        """Lists report templates with pagination and search filtering."""
        query = select(ReportTemplate)

        if tenant_id is not None:
            query = query.where(
                or_(
                    ReportTemplate.tenant_id.is_(None),
                    ReportTemplate.tenant_id == tenant_id,
                )
            )

        if layout_type is not None:
            query = query.where(ReportTemplate.layout_type == layout_type.value)

        if is_active is not None:
            query = query.where(ReportTemplate.is_active == is_active)

        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                or_(
                    ReportTemplate.code.ilike(term),
                    ReportTemplate.name.ilike(term),
                )
            )

        # Count total
        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        # Order and paginate
        query = query.order_by(ReportTemplate.code.asc(), ReportTemplate.version.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)

        result = (await db.execute(query)).scalars().all()
        return ReportTemplateListResponse(
            items=[cls._to_response(t) for t in result],
            total=total,
        )

    @classmethod
    async def create_new_version(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: CreateReportTemplateVersionRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Creates a new revision version (e.g. v2, v3) from an existing template."""
        # Retrieve existing template
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        current = (await db.execute(stmt)).scalar_one_or_none()
        if not current:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        # Permissions & scope check
        if tenant_id is not None:
            if current.tenant_id is None:
                raise ForbiddenError(
                    "Laboratories cannot directly version platform master templates. "
                    "Use fork_master_template to create a laboratory-customized template."
                )
            if current.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif current.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot modify laboratory-scoped templates.")

        # Calculate next version
        max_ver_stmt = select(func.coalesce(func.max(ReportTemplate.version), 0)).where(
            ReportTemplate.code == current.code
        )
        if tenant_id is None:
            max_ver_stmt = max_ver_stmt.where(ReportTemplate.tenant_id.is_(None))
        else:
            max_ver_stmt = max_ver_stmt.where(ReportTemplate.tenant_id == tenant_id)

        next_version = (await db.execute(max_ver_stmt)).scalar() + 1

        # Enforce quality invariant on quality fields
        if payload.mandatory_quality_fields is not None:
            validated_quality_fields = normalize_and_validate_quality_fields(
                payload.mandatory_quality_fields
            )
        else:
            validated_quality_fields = current.mandatory_quality_fields

        header_dict = (
            payload.header_config.model_dump(mode="json")
            if isinstance(payload.header_config, HeaderConfigSchema)
            else (
                payload.header_config
                if payload.header_config is not None
                else current.header_config
            )
        )
        footer_dict = (
            payload.footer_config.model_dump(mode="json")
            if isinstance(payload.footer_config, FooterConfigSchema)
            else (
                payload.footer_config
                if payload.footer_config is not None
                else current.footer_config
            )
        )

        new_template = ReportTemplate(
            tenant_id=current.tenant_id,
            code=current.code,
            name=payload.name.strip() if payload.name else current.name,
            version=next_version,
            layout_type=(payload.layout_type.value if payload.layout_type else current.layout_type),
            header_config=header_dict,
            footer_config=footer_dict,
            mandatory_quality_fields=validated_quality_fields,
            is_active=payload.is_active,
        )
        db.add(new_template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=current.tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=new_template.id,
            action="CREATE_VERSION",
            after_state={
                "code": new_template.code,
                "version": new_template.version,
                "name": new_template.name,
            },
        )

        return cls._to_response(new_template)

    @classmethod
    async def fork_master_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID,
        new_code: str | None = None,
    ) -> ReportTemplateResponse:
        """Forks a platform master template into a tenant-scoped custom report template."""
        stmt = select(ReportTemplate).where(
            ReportTemplate.id == template_id,
            ReportTemplate.tenant_id.is_(None),
        )
        master = (await db.execute(stmt)).scalar_one_or_none()
        if not master:
            raise NotFoundError(f"Platform master report template '{template_id}' was not found.")

        target_code = (new_code or master.code).strip()

        # Check if tenant already has this code
        dup_stmt = select(ReportTemplate).where(
            ReportTemplate.tenant_id == tenant_id,
            ReportTemplate.code == target_code,
            ReportTemplate.version == 1,
        )
        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(
                f"Laboratory already has a custom report template with code '{target_code}'."
            )

        forked = ReportTemplate(
            tenant_id=tenant_id,
            code=target_code,
            name=f"{master.name} (Customized)",
            version=1,
            layout_type=master.layout_type,
            header_config=master.header_config,
            footer_config=master.footer_config,
            mandatory_quality_fields=master.mandatory_quality_fields,
            is_active=True,
        )
        db.add(forked)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=forked.id,
            action="FORK",
            after_state={
                "code": forked.code,
                "version": forked.version,
                "forked_from": str(master.id),
            },
        )

        return cls._to_response(forked)

    @classmethod
    async def update_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: UpdateReportTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Modifies a report template while preserving regulatory quality invariants."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        # Multi-tenant and platform protection
        if tenant_id is not None:
            if template.tenant_id is None:
                raise ForbiddenError(
                    "Platform master templates cannot be modified by laboratory tenants. "
                    "Fork the master template to customize it for your facility."
                )
            if template.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif template.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot modify laboratory-scoped templates.")

        if payload.name is not None:
            template.name = payload.name.strip()

        if payload.layout_type is not None:
            template.layout_type = payload.layout_type.value

        if payload.header_config is not None:
            template.header_config = (
                payload.header_config.model_dump(mode="json")
                if isinstance(payload.header_config, HeaderConfigSchema)
                else payload.header_config
            )

        if payload.footer_config is not None:
            template.footer_config = (
                payload.footer_config.model_dump(mode="json")
                if isinstance(payload.footer_config, FooterConfigSchema)
                else payload.footer_config
            )

        if payload.mandatory_quality_fields is not None:
            template.mandatory_quality_fields = normalize_and_validate_quality_fields(
                payload.mandatory_quality_fields
            )

        if payload.is_active is not None:
            template.is_active = payload.is_active

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=template.id,
            action="UPDATE",
            after_state={"code": template.code, "version": template.version, "name": template.name},
        )

        return cls._to_response(template)

    @classmethod
    async def delete_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes a report template respecting tenant ownership and master immutability."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        if tenant_id is not None:
            if template.tenant_id is None:
                raise ForbiddenError("Laboratories cannot delete platform master templates.")
            if template.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif template.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot delete laboratory-scoped templates.")

        await db.delete(template)
        await db.flush()
