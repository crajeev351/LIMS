"""FastAPI HTTP Routers for Report Template Definitions, Categories, Inheritance, and Preview (L8.6)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_any_permission, require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.report_template_schemas import (
    CreateReportTemplateCategoryRequest,
    CreateReportTemplateRequest,
    CreateReportTemplateVersionRequest,
    LayoutType,
    PlaceholderValidationResult,
    ReportSectionConfigResponse,
    ReportTemplateCategoryResponse,
    ReportTemplateListResponse,
    ReportTemplatePreviewRequest,
    ReportTemplatePreviewResponse,
    ReportTemplateResponse,
    ResolvedReportTemplateResponse,
    TemplateMetadataOptionsResponse,
    UpdateReportTemplateCategoryRequest,
    UpdateReportTemplateRequest,
    UpsertReportSectionRequest,
    ValidatePlaceholdersRequest,
)
from app.modules.catalogues.report_template_service import ReportTemplateService
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

report_templates_router = APIRouter(prefix="/lab/report-templates", tags=["Report Templates"])
super_admin_report_templates_router = APIRouter(
    prefix="/super-admin/report-templates", tags=["Super Admin Report Templates"]
)


# ------------------------------------------------------------------------------
# Lab Portal Endpoints (L8.6 Metadata, Validation, CRUD, Inheritance, Preview)
# ------------------------------------------------------------------------------


@report_templates_router.get(
    "/metadata/options",
    response_model=TemplateMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Report Template Metadata Options",
)
async def get_template_metadata_options(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> TemplateMetadataOptionsResponse:
    """Returns configured template categories, placeholder schemas, paper sizes, orientations, and layout types."""
    return await ReportTemplateService.get_metadata_options(
        db=db,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.post(
    "/categories",
    response_model=ReportTemplateCategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Report Template Category",
)
async def create_custom_category(
    payload: CreateReportTemplateCategoryRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> ReportTemplateCategoryResponse:
    """Registers a custom laboratory report template category and placeholder schema."""
    return await ReportTemplateService.create_category(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.put(
    "/categories/{category_id}",
    response_model=ReportTemplateCategoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Custom Report Template Category",
)
async def update_custom_category(
    category_id: uuid.UUID,
    payload: UpdateReportTemplateCategoryRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> ReportTemplateCategoryResponse:
    """Updates a custom laboratory report template category."""
    return await ReportTemplateService.update_category(
        db=db,
        category_id=category_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.post(
    "/validate-placeholders",
    response_model=PlaceholderValidationResult,
    status_code=status.HTTP_200_OK,
    summary="Validate Template Syntax and Category Placeholders",
)
async def validate_template_placeholders(
    payload: ValidatePlaceholdersRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> PlaceholderValidationResult:
    """Validates Jinja2 syntax and required category placeholder bindings."""
    return await ReportTemplateService.validate_placeholders(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.get(
    "",
    response_model=ReportTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Report Templates",
)
async def list_templates(
    layout_type: LayoutType | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ReportTemplateListResponse:
    """Lists platform master templates and tenant-customized report templates."""
    return await ReportTemplateService.list_templates(
        db=db,
        tenant_id=context.membership.tenant_id,
        layout_type=layout_type,
        category=category,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@report_templates_router.get(
    "/{template_id}",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Report Template by ID",
)
async def get_template(
    template_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ReportTemplateResponse:
    """Retrieves single report template respecting tenant boundaries."""
    return await ReportTemplateService.get_template_by_id(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.get(
    "/{template_id}/effective",
    response_model=ResolvedReportTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Effective Resolved Report Template (With Inheritance)",
)
async def get_effective_template(
    template_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ResolvedReportTemplateResponse:
    """Resolves parent template inheritance and returns effective merged configuration."""
    return await ReportTemplateService.resolve_effective_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.get(
    "/{template_id}/preview",
    response_model=ReportTemplatePreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview Report Template HTML With Sample Data",
)
async def preview_template_get(
    template_id: uuid.UUID,
    include_draft_watermark: bool = Query(default=True),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ReportTemplatePreviewResponse:
    """Renders HTML preview using configured category sample data and inheritance."""
    return await ReportTemplateService.preview_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
        preview_req=ReportTemplatePreviewRequest(include_draft_watermark=include_draft_watermark),
    )


@report_templates_router.post(
    "/{template_id}/preview",
    response_model=ReportTemplatePreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Live Preview Report Template With Unsaved Overrides",
)
async def preview_template_post(
    template_id: uuid.UUID,
    payload: ReportTemplatePreviewRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ReportTemplatePreviewResponse:
    """Renders live HTML preview applying transient overrides and optional sample payload."""
    return await ReportTemplateService.preview_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
        preview_req=payload,
    )


@report_templates_router.get(
    "/{template_id}/sections",
    response_model=list[ReportSectionConfigResponse],
    status_code=status.HTTP_200_OK,
    summary="List Report Template Sections",
)
async def list_template_sections(
    template_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> list[ReportSectionConfigResponse]:
    """Lists ordered configurable sections defined on a report template."""
    return await ReportTemplateService.list_sections(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.post(
    "/{template_id}/sections",
    response_model=ReportSectionConfigResponse,
    status_code=status.HTTP_200_OK,
    summary="Upsert Report Template Section",
)
async def upsert_template_section(
    template_id: uuid.UUID,
    payload: UpsertReportSectionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> ReportSectionConfigResponse:
    """Creates or updates a configurable section on a laboratory-scoped template."""
    return await ReportTemplateService.upsert_section(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.delete(
    "/{template_id}/sections/{section_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Optional Report Template Section",
)
async def delete_template_section(
    template_id: uuid.UUID,
    section_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> None:
    """Deletes an optional section from a laboratory-scoped template."""
    await ReportTemplateService.delete_section(
        db=db,
        template_id=template_id,
        section_id=section_id,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.post(
    "",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Laboratory Report Template",
)
async def create_custom_template(
    payload: CreateReportTemplateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> ReportTemplateResponse:
    """Creates a laboratory-scoped report template with mandatory quality invariants."""
    return await ReportTemplateService.create_template(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.post(
    "/{template_id}/fork",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fork Platform Master Report Template",
)
async def fork_master_template(
    template_id: uuid.UUID,
    new_code: str | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> ReportTemplateResponse:
    """Forks a platform master report template into a laboratory-owned custom template."""
    return await ReportTemplateService.fork_master_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
        new_code=new_code,
    )


@report_templates_router.post(
    "/{template_id}/versions",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Revision Version of Laboratory Report Template",
)
async def create_new_version(
    template_id: uuid.UUID,
    payload: CreateReportTemplateVersionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> ReportTemplateResponse:
    """Creates a new revision (e.g. v2, v3) of a laboratory-owned template."""
    return await ReportTemplateService.create_new_version(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.put(
    "/{template_id}",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Custom Laboratory Report Template",
)
async def update_custom_template(
    template_id: uuid.UUID,
    payload: UpdateReportTemplateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> ReportTemplateResponse:
    """Updates a laboratory-scoped report template enforcing quality invariants."""
    return await ReportTemplateService.update_template(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@report_templates_router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Custom Laboratory Report Template",
)
async def delete_custom_template(
    template_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    """Deletes a laboratory-scoped report template."""
    await ReportTemplateService.delete_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


# ------------------------------------------------------------------------------
# Super Admin Endpoints (Platform Master Data)
# ------------------------------------------------------------------------------


@super_admin_report_templates_router.get(
    "/metadata/options",
    response_model=TemplateMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Platform Report Template Metadata Options",
)
async def super_admin_get_metadata_options(
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> TemplateMetadataOptionsResponse:
    """Returns platform-level template categories, paper sizes, orientations, and layout types."""
    return await ReportTemplateService.get_metadata_options(db=db, tenant_id=None)


@super_admin_report_templates_router.post(
    "/categories",
    response_model=ReportTemplateCategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Platform Report Template Category",
)
async def super_admin_create_category(
    payload: CreateReportTemplateCategoryRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateCategoryResponse:
    """Creates a platform master report template category."""
    return await ReportTemplateService.create_category(db=db, payload=payload, tenant_id=None)


@super_admin_report_templates_router.put(
    "/categories/{category_id}",
    response_model=ReportTemplateCategoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Platform Report Template Category",
)
async def super_admin_update_category(
    category_id: uuid.UUID,
    payload: UpdateReportTemplateCategoryRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateCategoryResponse:
    """Updates a platform master report template category."""
    return await ReportTemplateService.update_category(
        db=db,
        category_id=category_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_report_templates_router.get(
    "",
    response_model=ReportTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Platform Master Report Templates",
)
async def super_admin_list_templates(
    layout_type: LayoutType | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateListResponse:
    """Lists platform master templates (tenant_id IS NULL)."""
    return await ReportTemplateService.list_templates(
        db=db,
        tenant_id=None,
        layout_type=layout_type,
        category=category,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@super_admin_report_templates_router.get(
    "/{template_id}",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Platform Master Report Template",
)
async def super_admin_get_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateResponse:
    """Retrieves single platform master report template."""
    return await ReportTemplateService.get_template_by_id(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )


@super_admin_report_templates_router.get(
    "/{template_id}/preview",
    response_model=ReportTemplatePreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview Platform Master Report Template",
)
async def super_admin_preview_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplatePreviewResponse:
    """Renders HTML preview of a platform master template."""
    return await ReportTemplateService.preview_template(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )


@super_admin_report_templates_router.post(
    "",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Platform Master Report Template",
)
async def super_admin_create_template(
    payload: CreateReportTemplateRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateResponse:
    """Creates a new canonical platform master report template."""
    return await ReportTemplateService.create_template(
        db=db,
        payload=payload,
        tenant_id=None,
    )


@super_admin_report_templates_router.post(
    "/{template_id}/versions",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Revision Version of Platform Master Report Template",
)
async def super_admin_create_new_version(
    template_id: uuid.UUID,
    payload: CreateReportTemplateVersionRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateResponse:
    """Creates a new revision (e.g. v2, v3) of a platform master template."""
    return await ReportTemplateService.create_new_version(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_report_templates_router.put(
    "/{template_id}",
    response_model=ReportTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Platform Master Report Template",
)
async def super_admin_update_template(
    template_id: uuid.UUID,
    payload: UpdateReportTemplateRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> ReportTemplateResponse:
    """Updates a platform master report template enforcing quality invariants."""
    return await ReportTemplateService.update_template(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_report_templates_router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Platform Master Report Template",
)
async def super_admin_delete_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """Deletes a platform master report template."""
    await ReportTemplateService.delete_template(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )
