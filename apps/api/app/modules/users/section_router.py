"""FastAPI HTTP Router for Laboratory Testing Sections and Departmental Multi-Section Governance."""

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
from app.modules.users.section_schemas import (
    AssignSectionManagerRequest,
    AssignSectionUsersRequest,
    AssignUserSectionsRequest,
    CreateSectionRequest,
    SectionDetailResponse,
    SectionMemberSummary,
    SectionResponse,
    UpdateSectionRequest,
    UserSectionsResponse,
)
from app.modules.users.section_service import SectionService

sections_router = APIRouter(prefix="/lab/sections", tags=["Laboratory Sections"])
user_sections_router = APIRouter(prefix="/lab/users", tags=["User Section Assignments"])


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# Sections CRUD Endpoints
# ------------------------------------------------------------------------------


@sections_router.get(
    "",
    response_model=list[SectionResponse],
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Sections",
    description="Returns all operational testing sections in the laboratory.",
)
async def list_sections(
    include_inactive: bool = Query(
        default=False,
        description="Include deactivated historical sections",
    ),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[SectionResponse]:
    return await SectionService.list_sections(
        db=db,
        tenant_id=context.membership.tenant_id,
        include_inactive=include_inactive,
    )


@sections_router.post(
    "",
    response_model=SectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Section",
    description="Registers a new testing department or section within the laboratory.",
)
async def create_section(
    payload: CreateSectionRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> SectionResponse:
    return await SectionService.create_section(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        actor=context,
        payload=payload,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )


@sections_router.get(
    "/{section_id}",
    response_model=SectionDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Section Details",
    description="Returns details, access rules, and current member roster of a section.",
)
async def get_section(
    section_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> SectionDetailResponse:
    return await SectionService.get_section(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
    )


@sections_router.put(
    "/{section_id}",
    response_model=SectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Section",
    description="Modifies section metadata, access rules, manager, or operational status.",
)
async def update_section(
    section_id: uuid.UUID,
    payload: UpdateSectionRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> SectionResponse:
    return await SectionService.update_section(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
        actor=context,
        payload=payload,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )


@sections_router.post(
    "/{section_id}/manager",
    response_model=SectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign Section Manager",
    description="Assigns or unassigns the designated Section Manager for an operational section.",
)
@sections_router.put(
    "/{section_id}/manager",
    response_model=SectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Section Manager",
    description="Assigns or unassigns the designated Section Manager for an operational section.",
)
async def assign_section_manager(
    section_id: uuid.UUID,
    payload: AssignSectionManagerRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> SectionResponse:
    return await SectionService.assign_section_manager(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
        actor=context,
        payload=payload,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )


@sections_router.delete(
    "/{section_id}",
    response_model=SectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate Section",
    description="Soft-deactivates an operational section while strictly preserving historical audit records and test associations.",
)
async def deactivate_section(
    section_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> SectionResponse:
    return await SectionService.deactivate_section(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
        actor=context,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )


# ------------------------------------------------------------------------------
# Section Member Roster Endpoints
# ------------------------------------------------------------------------------


@sections_router.get(
    "/{section_id}/users",
    response_model=list[SectionMemberSummary],
    status_code=status.HTTP_200_OK,
    summary="Get Section Assigned Members",
    description="Lists all laboratory employees currently assigned to this operational section.",
)
async def get_section_users(
    section_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[SectionMemberSummary]:
    return await SectionService.get_section_users(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
    )


@sections_router.put(
    "/{section_id}/users",
    response_model=list[SectionMemberSummary],
    status_code=status.HTTP_200_OK,
    summary="Reconcile Section Assigned Members",
    description="Updates the complete list of employee memberships assigned to this section. Immediately bumps permission_version and invalidates authorization caches.",
)
async def assign_section_users(
    section_id: uuid.UUID,
    payload: AssignSectionUsersRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> list[SectionMemberSummary]:
    return await SectionService.assign_section_users(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
        actor=context,
        payload=payload,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )


# ------------------------------------------------------------------------------
# User Multi-Section Assignment Endpoints
# ------------------------------------------------------------------------------


@user_sections_router.get(
    "/{user_id}/sections",
    response_model=UserSectionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get User Sections",
    description="Returns all laboratory sections assigned to a specific employee membership.",
)
async def get_user_sections(
    user_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> UserSectionsResponse:
    return await SectionService.get_user_sections(
        db=db,
        tenant_id=context.membership.tenant_id,
        target_identifier=user_id,
    )


@user_sections_router.put(
    "/{user_id}/sections",
    response_model=UserSectionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign User Sections",
    description="Reconciles multi-section assignments for an employee. Bumps permission_version and invalidates Redis cache so SECTION scope updates immediately.",
)
async def assign_user_sections(
    user_id: uuid.UUID,
    payload: AssignUserSectionsRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SECTIONS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> UserSectionsResponse:
    return await SectionService.assign_user_sections(
        db=db,
        tenant_id=context.membership.tenant_id,
        target_identifier=user_id,
        actor=context,
        payload=payload,
        ip=_get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
