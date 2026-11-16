"""FastAPI HTTP Router for Employee Invitations, Token Lifecycle, and Membership Acceptance."""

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
from app.modules.users.invitation_schemas import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    CreateInvitationRequest,
    InspectInvitationResponse,
    InvitationListResponse,
    InvitationResponse,
)
from app.modules.users.invitation_service import InvitationService

invitations_router = APIRouter(prefix="/lab/invitations", tags=["Employee Invitations"])


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# 1. Public Endpoints: Inspect & Accept Invitations (No Auth required)
# ------------------------------------------------------------------------------


@invitations_router.get(
    "/inspect",
    response_model=InspectInvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect Invitation Token",
    description="Public endpoint to validate an invitation token and view laboratory details before accepting.",
)
async def inspect_invitation(
    token: str = Query(..., min_length=10, description="Raw invitation token"),
    db: AsyncSession = Depends(get_db_session),
) -> InspectInvitationResponse:
    return await InvitationService.inspect_invitation(db=db, token=token)


@invitations_router.post(
    "/accept",
    response_model=AcceptInvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept Invitation & Activate Account",
    description="Public endpoint to redeem an invitation, set password if new user, and receive initial session tokens.",
)
async def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> AcceptInvitationResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = InvitationService()
    return await service.accept_invitation(
        db=db,
        payload=payload,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 2. Authenticated Endpoints: Laboratory Invitations Management
# ------------------------------------------------------------------------------


@invitations_router.get(
    "",
    response_model=InvitationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Invitations",
    description="Returns a paginated list of invitations dispatched for this laboratory facility.",
)
async def list_invitations(
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="Filter by invitation status (PENDING, ACCEPTED, REVOKED, EXPIRED)",
    ),
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=50, ge=1, le=100, description="Page size limit"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> InvitationListResponse:
    return await InvitationService.list_invitations(
        db=db,
        tenant_id=context.membership.tenant_id,
        status_filter=status_filter,
        page=page,
        limit=limit,
    )


@invitations_router.post(
    "",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create & Dispatch Invitation",
    description="Invites a new employee to join this laboratory with specific roles and sections.",
)
async def create_invitation(
    payload: CreateInvitationRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> InvitationResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = InvitationService()
    return await service.create_invitation(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        actor=context,
        payload=payload,
        client_ip=ip,
        user_agent=ua,
    )


@invitations_router.get(
    "/{invitation_id}",
    response_model=InvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Invitation Details",
    description="Fetches full details of a specific invitation by ID.",
)
async def get_invitation(
    invitation_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> InvitationResponse:
    return await InvitationService.get_invitation(
        db=db,
        tenant_id=context.membership.tenant_id,
        invitation_id=invitation_id,
    )


@invitations_router.post(
    "/{invitation_id}/resend",
    response_model=InvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend Invitation",
    description="Regenerates a fresh token and dispatches a new invitation email.",
)
async def resend_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> InvitationResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    service = InvitationService()
    return await service.resend_invitation(
        db=db,
        tenant_id=context.membership.tenant_id,
        invitation_id=invitation_id,
        actor=context,
        client_ip=ip,
        user_agent=ua,
    )


@invitations_router.post(
    "/{invitation_id}/revoke",
    response_model=InvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Invitation",
    description="Revokes an active invitation and deactivates the associated pending membership.",
)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> InvitationResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    return await InvitationService.revoke_invitation(
        db=db,
        tenant_id=context.membership.tenant_id,
        invitation_id=invitation_id,
        actor=context,
        client_ip=ip,
        user_agent=ua,
    )
