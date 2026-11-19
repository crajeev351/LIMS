"""FastAPI HTTP Router for Laboratory Employee Records and User Management."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)
from app.modules.users.user_schemas import (
    UpdateUserRequest,
    UserDetailResponse,
    UserListResponse,
    UserStatusChangeRequest,
    UserStatusResponse,
)
from app.modules.users.user_service import UserService

users_management_router = APIRouter(prefix="/lab/users", tags=["Laboratory User Management"])


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# 1. List Laboratory Employees
# ------------------------------------------------------------------------------


@users_management_router.get(
    "",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Employees",
    description="Returns filtered and paginated roster of laboratory staff.",
)
async def list_users(
    search: str | None = Query(
        default=None,
        description="Filter by employee name, official email, or employee ID code",
    ),
    section_id: uuid.UUID | None = Query(
        default=None,
        description="Filter by assigned testing section ID",
    ),
    role_id: uuid.UUID | None = Query(
        default=None,
        description="Filter by assigned role ID",
    ),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="Filter by membership status (ACTIVE, SUSPENDED, DEACTIVATED, INVITED)",
    ),
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=50, ge=1, le=100, description="Page size limit"),
    sort_by: str = Query(
        default="created_at",
        description="Sort field: created_at, name, employee_id, joining_date",
    ),
    sort_dir: str = Query(
        default="desc",
        description="Sort direction: asc, desc",
    ),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> UserListResponse:
    return await UserService.list_users(
        db=db,
        tenant_id=context.membership.tenant_id,
        search=search,
        section_id=section_id,
        role_id=role_id,
        status_filter=status_filter,
        page=page,
        limit=limit,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


# ------------------------------------------------------------------------------
# 2. Get Single Employee Profile
# ------------------------------------------------------------------------------


@users_management_router.get(
    "/{membership_id}",
    response_model=UserDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Employee Detail",
    description="Fetches detailed employee record including reporting hierarchy and role assignments.",
)
async def get_user(
    membership_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> UserDetailResponse:
    return await UserService.get_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
    )


# ------------------------------------------------------------------------------
# 3. Update Employee Record
# ------------------------------------------------------------------------------


@users_management_router.put(
    "/{membership_id}",
    response_model=UserDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Employee Record",
    description="Updates employee profile, hierarchy, designated roles, or section assignments.",
)
async def update_user(
    membership_id: uuid.UUID,
    payload: UpdateUserRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> UserDetailResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = UserService()
    return await service.update_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        payload=payload,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 4. Suspend User Account
# ------------------------------------------------------------------------------


@users_management_router.post(
    "/{membership_id}/suspend",
    response_model=UserStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Suspend Employee Account",
    description="Temporarily suspends employee access and invalidates active sessions.",
)
async def suspend_user(
    membership_id: uuid.UUID,
    request: Request,
    payload: UserStatusChangeRequest = UserStatusChangeRequest(),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> UserStatusResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = UserService()
    effective_reason = (
        payload.reason if payload and payload.reason else "Administrative suspension by Lab Admin"
    )
    return await service.suspend_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        reason=effective_reason,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 5. Reactivate User Account
# ------------------------------------------------------------------------------


@users_management_router.post(
    "/{membership_id}/activate",
    response_model=UserStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Reactivate Employee Account",
    description="Restores suspended employee account back to active status.",
)
async def activate_user(
    membership_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> UserStatusResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = UserService()
    return await service.activate_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 6. Deactivate User Account
# ------------------------------------------------------------------------------


@users_management_router.post(
    "/{membership_id}/deactivate",
    response_model=UserStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate Employee Account",
    description="Soft-deactivates employee account with Last Admin Protection.",
)
async def deactivate_user(
    membership_id: uuid.UUID,
    request: Request,
    payload: UserStatusChangeRequest = UserStatusChangeRequest(),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> UserStatusResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = UserService()
    effective_reason = (
        payload.reason if payload and payload.reason else "Administrative deactivation by Lab Admin"
    )
    return await service.deactivate_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        reason=effective_reason,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 7. Delete Employee Account Permanently
# ------------------------------------------------------------------------------


@users_management_router.delete(
    "/{membership_id}",
    response_model=UserStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Employee Account",
    description="Permanently deletes employee account and tenant memberships with Last Admin Protection.",
)
async def delete_user(
    membership_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> UserStatusResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = UserService()
    return await service.delete_user(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        client_ip=ip,
        user_agent=ua,
    )
