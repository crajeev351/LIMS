"""FastAPI Router for Laboratory Roles, Custom Role Builder, and Access Control Administration."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.role_schemas import (
    BulkModuleAccessRequest,
    CloneRoleRequest,
    CreateRoleRequest,
    ModuleAccessOverviewResponse,
    RoleDetailResponse,
    RoleListResponse,
    UpdateRolePermissionsRequest,
    UpdateRoleRequest,
)
from app.modules.access_control.role_service import RoleService, get_role_service
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

roles_router = APIRouter(prefix="/lab/roles", tags=["Roles & Role Builder"])
access_control_admin_router = APIRouter(
    prefix="/lab/access-control", tags=["Access Control Administration"]
)


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# Roles Endpoints
# ------------------------------------------------------------------------------


@roles_router.get(
    "",
    response_model=RoleListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Roles and Templates",
    description="Returns all platform role templates and laboratory custom roles.",
)
async def list_roles(
    include_templates: bool = True,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleListResponse:
    return await role_service.list_roles(
        db=db,
        tenant_id=context.membership.tenant_id,
        include_templates=include_templates,
    )


@roles_router.post(
    "",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Role",
    description="Provisions a new tenant custom role with optional initial permissions.",
)
async def create_custom_role(
    payload: CreateRoleRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.create_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        actor=context,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@roles_router.get(
    "/{role_id}",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Role Details",
)
async def get_role_details(
    role_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    return await role_service.get_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        role_id=role_id,
    )


@roles_router.put(
    "/{role_id}",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Role Metadata",
)
async def update_role_metadata(
    role_id: uuid.UUID,
    payload: UpdateRoleRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.update_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        role_id=role_id,
        actor=context,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@roles_router.get(
    "/{role_id}/permissions",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Role Permissions",
)
async def get_role_permissions(
    role_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    return await role_service.get_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        role_id=role_id,
    )


@roles_router.put(
    "/{role_id}/permissions",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Role Permissions",
    description="Updates role permission matrix. Synchronously bumps permission_version for affected members.",
)
async def update_role_permissions(
    role_id: uuid.UUID,
    payload: UpdateRolePermissionsRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.update_role_permissions(
        db=db,
        tenant_id=context.membership.tenant_id,
        role_id=role_id,
        actor=context,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@roles_router.post(
    "/{role_id}/clone",
    response_model=RoleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Clone Role from Template",
    description="Clones permissions and attributes of a template or custom role into a new tenant role.",
)
async def clone_role(
    role_id: uuid.UUID,
    payload: CloneRoleRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> RoleDetailResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.clone_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        source_role_id=role_id,
        actor=context,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@roles_router.delete(
    "/{role_id}",
    status_code=status.HTTP_200_OK,
    summary="Retire or Delete Role",
    description="Soft-deactivates role if assigned to active members; permanently purges if unassigned.",
)
async def delete_or_deactivate_role(
    role_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> dict[str, Any]:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.deactivate_or_delete_role(
        db=db,
        tenant_id=context.membership.tenant_id,
        role_id=role_id,
        actor=context,
        client_ip=client_ip,
        user_agent=user_agent,
    )


# ------------------------------------------------------------------------------
# Access Control Overview & Bulk Endpoints
# ------------------------------------------------------------------------------


@access_control_admin_router.get(
    "",
    response_model=ModuleAccessOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Module Access Overview",
    description="Returns cross-module permission summary matrix across all roles.",
)
async def get_module_access_overview(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> ModuleAccessOverviewResponse:
    return await role_service.get_module_access_overview(
        db=db,
        tenant_id=context.membership.tenant_id,
    )


@access_control_admin_router.put(
    "",
    status_code=status.HTTP_200_OK,
    summary="Bulk Update Module Access",
    description="Enables or disables all permissions of a given module for a role.",
)
async def bulk_update_module_access(
    payload: BulkModuleAccessRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(require_permission("User Management", "configure")),
    db: AsyncSession = Depends(get_db_session),
    role_service: RoleService = Depends(get_role_service),
) -> dict[str, Any]:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await role_service.bulk_update_module_access(
        db=db,
        tenant_id=context.membership.tenant_id,
        actor=context,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )
