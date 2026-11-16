"""FastAPI HTTP Routers for Report Template Definitions and Anti-Tamper Quality Invariants."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.report_template_schemas import (
    CreateReportTemplateRequest,
    CreateReportTemplateVersionRequest,
    LayoutType,
    ReportTemplateListResponse,
    ReportTemplateResponse,
    UpdateReportTemplateRequest,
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
# Lab Portal Endpoints
# ------------------------------------------------------------------------------


@report_templates_router.get(
    "",
    response_model=ReportTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Report Templates",
)
async def list_templates(
    layout_type: LayoutType | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> ReportTemplateListResponse:
    """Lists platform master templates and tenant-customized report templates."""
    return await ReportTemplateService.list_templates(
        db=db,
        tenant_id=context.membership.tenant_id,
        layout_type=layout_type,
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
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> ReportTemplateResponse:
    """Retrieves single report template respecting tenant boundaries."""
    return await ReportTemplateService.get_template_by_id(
        db=db,
        template_id=template_id,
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
    "",
    response_model=ReportTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Platform Master Report Templates",
)
async def super_admin_list_templates(
    layout_type: LayoutType | None = Query(default=None),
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
