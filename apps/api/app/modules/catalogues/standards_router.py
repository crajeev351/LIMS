"""FastAPI HTTP Router for Standards and Approved Testing Methods."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.standards_schemas import (
    CreateMethodRequest,
    CreateStandardRequest,
    MethodResponse,
    StandardResponse,
    StandardWithMethodsResponse,
    UpdateMethodRequest,
    UpdateStandardRequest,
)
from app.modules.catalogues.standards_service import StandardsService
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

standards_router = APIRouter(prefix="/lab/standards", tags=["Test Standards & Methods"])
methods_router = APIRouter(prefix="/lab/methods", tags=["Testing Methods"])
super_admin_standards_router = APIRouter(
    prefix="/super-admin/standards", tags=["Super Admin Standards"]
)
super_admin_methods_router = APIRouter(prefix="/super-admin/methods", tags=["Super Admin Methods"])


# ------------------------------------------------------------------------------
# Standards Endpoints
# ------------------------------------------------------------------------------


@standards_router.get(
    "",
    response_model=list[StandardResponse],
    status_code=status.HTTP_200_OK,
    summary="List Standards",
    description="Returns platform master and laboratory custom testing standards.",
)
async def list_standards(
    organization: str | None = Query(
        default=None,
        description="Filter by standards body (BIS, ASTM, ISO, etc.)",
    ),
    status: str | None = Query(
        default=None,
        description="Filter by lifecycle status (CURRENT, SUPERSEDED, WITHDRAWN)",
    ),
    search: str | None = Query(
        default=None,
        description="Search keyword in code or title",
    ),
    include_inactive: bool = Query(
        default=False,
        description="Include deactivated standards",
    ),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[StandardResponse]:
    return await StandardsService.list_standards(
        db=db,
        tenant_id=context.membership.tenant_id,
        organization=organization,
        status=status,
        search=search,
        include_inactive=include_inactive,
    )


@standards_router.get(
    "/{standard_id}",
    response_model=StandardWithMethodsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Standard Details",
    description="Returns standard specifications and all approved testing procedures/methods.",
)
async def get_standard(
    standard_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> StandardWithMethodsResponse:
    return await StandardsService.get_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=context.membership.tenant_id,
    )


@standards_router.post(
    "",
    response_model=StandardResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Testing Standard",
    description="Registers an accredited or in-house testing standard.",
)
async def create_standard(
    payload: CreateStandardRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> StandardResponse:
    standard = await StandardsService.create_standard(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )
    await db.commit()
    return StandardResponse.model_validate(standard)


@standards_router.put(
    "/{standard_id}",
    response_model=StandardResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Standard",
    description="Updates standard metadata, status, or supersession link.",
)
async def update_standard(
    standard_id: uuid.UUID,
    payload: UpdateStandardRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> StandardResponse:
    standard = await StandardsService.update_standard(
        db=db,
        standard_id=standard_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )
    await db.commit()
    return StandardResponse.model_validate(standard)


@standards_router.delete(
    "/{standard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Testing Standard",
)
async def delete_standard(
    standard_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    await StandardsService.delete_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=context.membership.tenant_id,
        is_super_admin=False,
    )
    await db.commit()


# ------------------------------------------------------------------------------
# Methods Endpoints
# ------------------------------------------------------------------------------


@standards_router.get(
    "/{standard_id}/methods",
    response_model=list[MethodResponse],
    status_code=status.HTTP_200_OK,
    summary="List Methods for Standard",
    description="Returns approved test methods under a standard.",
)
async def list_methods_for_standard(
    standard_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[MethodResponse]:
    return await StandardsService.list_methods_for_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=context.membership.tenant_id,
        include_inactive=include_inactive,
    )


@standards_router.post(
    "/{standard_id}/methods",
    response_model=MethodResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Testing Method",
    description="Registers an approved testing method procedure under a standard.",
)
async def create_method_for_standard(
    standard_id: uuid.UUID,
    payload: CreateMethodRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> MethodResponse:
    # Ensure URL standard_id matches payload
    payload.standard_id = standard_id
    method = await StandardsService.create_method(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )
    await db.commit()
    return method


@methods_router.put(
    "/{method_id}",
    response_model=MethodResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Method",
    description="Updates testing method procedure or apparatus requirements.",
)
async def update_method(
    method_id: uuid.UUID,
    payload: UpdateMethodRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> MethodResponse:
    method = await StandardsService.update_method(
        db=db,
        method_id=method_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )
    await db.commit()
    return method


@methods_router.delete(
    "/{method_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Testing Method",
)
async def delete_method(
    method_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    await StandardsService.delete_method(
        db=db,
        method_id=method_id,
        tenant_id=context.membership.tenant_id,
        is_super_admin=False,
    )
    await db.commit()


# ------------------------------------------------------------------------------
# Super Admin Portal Endpoints
# ------------------------------------------------------------------------------


@super_admin_standards_router.get(
    "",
    response_model=list[StandardResponse],
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List Platform Standards",
)
async def super_admin_list_standards(
    organization: str | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[StandardResponse]:
    return await StandardsService.list_standards(
        db=db,
        tenant_id=None,
        organization=organization,
        status=status,
        search=search,
        include_inactive=include_inactive,
    )


@super_admin_standards_router.get(
    "/{standard_id}",
    response_model=StandardWithMethodsResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Get Platform Standard Details",
)
async def super_admin_get_standard(
    standard_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> StandardWithMethodsResponse:
    return await StandardsService.get_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=None,
    )


@super_admin_standards_router.post(
    "",
    response_model=StandardResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create Platform Standard",
)
async def super_admin_create_standard(
    payload: CreateStandardRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> StandardResponse:
    standard = await StandardsService.create_standard(
        db=db,
        payload=payload,
        tenant_id=None,
    )
    await db.commit()
    return StandardResponse.model_validate(standard)


@super_admin_standards_router.put(
    "/{standard_id}",
    response_model=StandardResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Update Platform Standard",
)
async def super_admin_update_standard(
    standard_id: uuid.UUID,
    payload: UpdateStandardRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> StandardResponse:
    standard = await StandardsService.update_standard(
        db=db,
        standard_id=standard_id,
        payload=payload,
        tenant_id=None,
        is_super_admin=True,
    )
    await db.commit()
    return StandardResponse.model_validate(standard)


@super_admin_standards_router.delete(
    "/{standard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Platform Standard",
)
async def super_admin_delete_standard(
    standard_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await StandardsService.delete_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=None,
        is_super_admin=True,
    )
    await db.commit()


@super_admin_standards_router.get(
    "/{standard_id}/methods",
    response_model=list[MethodResponse],
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List Methods for Standard",
)
async def super_admin_list_methods_for_standard(
    standard_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[MethodResponse]:
    return await StandardsService.list_methods_for_standard(
        db=db,
        standard_id=standard_id,
        tenant_id=None,
        include_inactive=include_inactive,
    )


@super_admin_standards_router.post(
    "/{standard_id}/methods",
    response_model=MethodResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create Method under Standard",
)
async def super_admin_create_method_for_standard(
    standard_id: uuid.UUID,
    payload: CreateMethodRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MethodResponse:
    payload.standard_id = standard_id
    method = await StandardsService.create_method(
        db=db,
        payload=payload,
        tenant_id=None,
    )
    await db.commit()
    return method


@super_admin_methods_router.get(
    "",
    response_model=list[MethodResponse],
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List All Platform Methods",
)
async def super_admin_list_all_methods(
    search: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[MethodResponse]:
    return await StandardsService.list_all_methods(
        db=db,
        tenant_id=None,
        search=search,
        include_inactive=include_inactive,
    )


@super_admin_methods_router.put(
    "/{method_id}",
    response_model=MethodResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Update Platform Method",
)
async def super_admin_update_method(
    method_id: uuid.UUID,
    payload: UpdateMethodRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MethodResponse:
    method = await StandardsService.update_method(
        db=db,
        method_id=method_id,
        payload=payload,
        tenant_id=None,
        is_super_admin=True,
    )
    await db.commit()
    return method


@super_admin_methods_router.delete(
    "/{method_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Platform Method",
)
async def super_admin_delete_method(
    method_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await StandardsService.delete_method(
        db=db,
        method_id=method_id,
        tenant_id=None,
        is_super_admin=True,
    )
    await db.commit()
