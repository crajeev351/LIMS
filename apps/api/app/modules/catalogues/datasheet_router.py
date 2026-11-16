"""FastAPI HTTP Routers for Datasheet Parameter Builder and Templates."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.datasheet_schemas import (
    CreateDatasheetTemplateRequest,
    DatasheetTemplateListResponse,
    DatasheetTemplateResponse,
    UpdateDatasheetTemplateRequest,
)
from app.modules.catalogues.datasheet_service import DatasheetService
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

datasheets_router = APIRouter(prefix="/lab/datasheet-templates", tags=["Datasheet Templates"])
super_admin_datasheets_router = APIRouter(
    prefix="/super-admin/datasheet-templates", tags=["Super Admin Datasheet Templates"]
)


# ------------------------------------------------------------------------------
# Lab Portal Endpoints
# ------------------------------------------------------------------------------


@datasheets_router.get(
    "",
    response_model=DatasheetTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Datasheet Templates",
)
async def list_templates(
    master_test_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=True),
    is_published: bool | None = Query(default=None),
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
) -> DatasheetTemplateListResponse:
    return await DatasheetService.list_templates(
        db=db,
        tenant_id=context.membership.tenant_id,
        master_test_id=master_test_id,
        search=search,
        is_active=is_active,
        is_published=is_published,
        page=page,
        page_size=page_size,
    )


@datasheets_router.get(
    "/{template_id}",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Datasheet Template Details",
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
) -> DatasheetTemplateResponse:
    return await DatasheetService.get_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


@datasheets_router.post(
    "",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Laboratory Datasheet Template",
)
async def create_custom_template(
    payload: CreateDatasheetTemplateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> DatasheetTemplateResponse:
    return await DatasheetService.create_template(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@datasheets_router.put(
    "/{template_id}",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Unlocked Custom Datasheet Template",
)
async def update_custom_template(
    template_id: uuid.UUID,
    payload: UpdateDatasheetTemplateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> DatasheetTemplateResponse:
    return await DatasheetService.update_template(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@datasheets_router.post(
    "/{template_id}/publish",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Lock & Publish Custom Datasheet Template",
)
async def publish_custom_template(
    template_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> DatasheetTemplateResponse:
    return await DatasheetService.publish_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


@datasheets_router.post(
    "/{template_id}/versions",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Revision Version of Datasheet Template",
)
async def create_new_version(
    template_id: uuid.UUID,
    payload: CreateDatasheetTemplateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> DatasheetTemplateResponse:
    return await DatasheetService.create_new_version(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@datasheets_router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Unpublished Custom Datasheet Template",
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
    await DatasheetService.delete_template(
        db=db,
        template_id=template_id,
        tenant_id=context.membership.tenant_id,
    )


# ------------------------------------------------------------------------------
# Super Admin Portal Endpoints
# ------------------------------------------------------------------------------


@super_admin_datasheets_router.get(
    "",
    response_model=DatasheetTemplateListResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List Platform Datasheet Templates",
)
async def super_admin_list_templates(
    master_test_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    is_published: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateListResponse:
    return await DatasheetService.list_templates(
        db=db,
        tenant_id=None,
        master_test_id=master_test_id,
        search=search,
        is_active=is_active,
        is_published=is_published,
        page=page,
        page_size=page_size,
    )


@super_admin_datasheets_router.get(
    "/{template_id}",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Get Platform Datasheet Template",
)
async def super_admin_get_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateResponse:
    return await DatasheetService.get_template(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )


@super_admin_datasheets_router.post(
    "",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create Platform Datasheet Template",
)
async def super_admin_create_template(
    payload: CreateDatasheetTemplateRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateResponse:
    return await DatasheetService.create_template(
        db=db,
        payload=payload,
        tenant_id=None,
    )


@super_admin_datasheets_router.put(
    "/{template_id}",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Update Unlocked Platform Template",
)
async def super_admin_update_template(
    template_id: uuid.UUID,
    payload: UpdateDatasheetTemplateRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateResponse:
    return await DatasheetService.update_template(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_datasheets_router.post(
    "/{template_id}/publish",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Publish Platform Datasheet Template",
)
async def super_admin_publish_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateResponse:
    return await DatasheetService.publish_template(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )


@super_admin_datasheets_router.post(
    "/{template_id}/versions",
    response_model=DatasheetTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Bump Platform Template Version",
)
async def super_admin_bump_version(
    template_id: uuid.UUID,
    payload: CreateDatasheetTemplateRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DatasheetTemplateResponse:
    return await DatasheetService.create_new_version(
        db=db,
        template_id=template_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_datasheets_router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Unpublished Platform Template",
)
async def super_admin_delete_template(
    template_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await DatasheetService.delete_template(
        db=db,
        template_id=template_id,
        tenant_id=None,
    )
