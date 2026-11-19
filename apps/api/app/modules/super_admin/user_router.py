"""FastAPI Router for Super Admin Platform User and Role Management."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import require_permission
from app.modules.super_admin.user_schemas import (
    PlatformRoleResponse,
    PlatformUserCreateRequest,
    PlatformUserListResponse,
    PlatformUserResponse,
    PlatformUserUpdateRequest,
)
from app.modules.super_admin.user_service import PlatformUserService

platform_users_router = APIRouter(
    prefix="/super-admin/users", tags=["Super Admin Personnel Management"]
)
platform_roles_router = APIRouter(prefix="/super-admin/roles", tags=["Super Admin Role Management"])

user_service = PlatformUserService()


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@platform_users_router.get(
    "",
    response_model=PlatformUserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Platform Administrators",
)
async def list_platform_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    is_active: bool | None = Query(None),
    role_id: uuid.UUID | None = Query(None),
    search: str | None = Query(None),
    current_admin: PlatformAdmin = Depends(require_permission("users:read")),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformUserListResponse:
    return await user_service.list_platform_users(
        db=db,
        page=page,
        page_size=page_size,
        is_active=is_active,
        role_id=role_id,
        search=search,
    )


@platform_users_router.post(
    "",
    response_model=PlatformUserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Platform Administrator",
)
async def create_platform_user(
    payload: PlatformUserCreateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("users:create")),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformUserResponse:
    return await user_service.create_platform_user(
        db=db,
        payload=payload,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@platform_users_router.get(
    "/{user_id}",
    response_model=PlatformUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Platform Administrator Details",
)
async def get_platform_user(
    user_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(require_permission("users:read")),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformUserResponse:
    return await user_service.get_platform_user(db=db, user_id=user_id)


@platform_users_router.patch(
    "/{user_id}",
    response_model=PlatformUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Platform Administrator Profile / Status",
)
async def update_platform_user(
    user_id: uuid.UUID,
    payload: PlatformUserUpdateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformUserResponse:
    return await user_service.update_platform_user(
        db=db,
        user_id=user_id,
        payload=payload,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@platform_users_router.post(
    "/{user_id}/force-mfa-reset",
    response_model=PlatformUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Force MFA Enrollment for Administrator",
)
async def force_mfa(
    user_id: uuid.UUID,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformUserResponse:
    return await user_service.force_mfa(
        db=db,
        user_id=user_id,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@platform_users_router.post(
    "/{user_id}/revoke-sessions",
    status_code=status.HTTP_200_OK,
    summary="Revoke All Active Sessions for Administrator",
)
async def revoke_user_sessions(
    user_id: uuid.UUID,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    return await user_service.revoke_user_sessions(
        db=db,
        user_id=user_id,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@platform_roles_router.get(
    "",
    response_model=list[PlatformRoleResponse],
    status_code=status.HTTP_200_OK,
    summary="List Platform Roles",
)
async def list_platform_roles(
    current_admin: PlatformAdmin = Depends(require_permission("roles:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[PlatformRoleResponse]:
    return await user_service.list_platform_roles(db=db)
