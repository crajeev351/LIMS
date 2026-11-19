"""FastAPI HTTP Router for Session Governance, Security Policies, Access Audit, and Activity Logs."""

import uuid
from datetime import datetime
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
from app.modules.users.security_schemas import (
    AccessAuditLogListResponse,
    RevokeSessionsRequest,
    RevokeSessionsResponse,
    SecurityPolicyResponse,
    SessionListResponse,
    UpdateSecurityPolicyRequest,
    UserActivityLogListResponse,
)
from app.modules.users.security_service import SecurityGovernanceService

sessions_router = APIRouter(prefix="/lab/users", tags=["Employee Sessions"])
security_policy_router = APIRouter(
    prefix="/lab/security-policy", tags=["Laboratory Security Policy"]
)
lab_audit_router = APIRouter(prefix="/lab", tags=["Audit and Activity Trails"])


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# 1. Employee Session Governance Endpoints
# ------------------------------------------------------------------------------


@sessions_router.get(
    "/{membership_id}/sessions",
    response_model=SessionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Employee Sessions",
    description="Returns active and historical device/browser sessions for an employee.",
)
async def list_user_sessions(
    membership_id: uuid.UUID,
    is_active: bool | None = Query(
        default=None,
        description="Filter by active status (true for current valid sessions, false for expired/revoked)",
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
) -> SessionListResponse:
    return await SecurityGovernanceService.list_user_sessions(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        current_session_id=context.session_id,
        is_active=is_active,
        page=page,
        limit=limit,
    )


@sessions_router.delete(
    "/{membership_id}/sessions/{session_id}",
    status_code=status.HTTP_200_OK,
    summary="Revoke Single Session",
    description="Immediately invalidates a specific active employee device session.",
)
async def revoke_session(
    membership_id: uuid.UUID,
    session_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> dict[str, str]:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    return await SecurityGovernanceService.revoke_session(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        session_id=session_id,
        actor=context,
        client_ip=ip,
        user_agent=ua,
    )


@sessions_router.post(
    "/{membership_id}/revoke-sessions",
    response_model=RevokeSessionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke All Sessions",
    description="Invalidates all active sessions for a user, bumps permission_version, and evicts cache.",
)
async def revoke_all_sessions(
    membership_id: uuid.UUID,
    request: Request,
    payload: RevokeSessionsRequest = RevokeSessionsRequest(),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> RevokeSessionsResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    keep = payload.resolve_keep_current() if payload else False
    return await SecurityGovernanceService.revoke_all_sessions(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        actor=context,
        keep_current=keep,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 2. Laboratory Security Policy Endpoints
# ------------------------------------------------------------------------------


@security_policy_router.get(
    "",
    response_model=SecurityPolicyResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Security Policy",
    description="Returns security governance rules including MFA requirements and session limits.",
)
async def get_security_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> SecurityPolicyResponse:
    return await SecurityGovernanceService.get_security_policy(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
    )


@security_policy_router.put(
    "",
    response_model=SecurityPolicyResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory Security Policy",
    description="Configures laboratory MFA enforcement, TTLs, session thresholds, and timeouts.",
)
async def update_security_policy(
    payload: UpdateSecurityPolicyRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.CONFIGURE.value,
        )
    ),
) -> SecurityPolicyResponse:
    ip = _get_client_ip(request)
    ua = request.headers.get("user-agent")
    return await SecurityGovernanceService.update_security_policy(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        actor=context,
        payload=payload,
        client_ip=ip,
        user_agent=ua,
    )


# ------------------------------------------------------------------------------
# 3. Access Audit & Activity Trail Endpoints
# ------------------------------------------------------------------------------


@lab_audit_router.get(
    "/audit-logs",
    response_model=AccessAuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Access Audit Logs",
    description="Returns immutable administrative and authorization audit trail scoped to current laboratory.",
)
async def list_audit_logs(
    actor_user_id: uuid.UUID | None = Query(default=None, description="Filter by actor user ID"),
    target_membership_id: uuid.UUID | None = Query(
        default=None, description="Filter by target membership ID"
    ),
    event_type: str | None = Query(default=None, description="Filter by audit event type"),
    from_date: datetime | None = Query(default=None, description="ISO timestamp cutoff start"),
    to_date: datetime | None = Query(default=None, description="ISO timestamp cutoff end"),
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=50, ge=1, le=100, description="Page limit"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> AccessAuditLogListResponse:
    return await SecurityGovernanceService.list_audit_logs(
        db=db,
        tenant_id=context.membership.tenant_id,
        actor_user_id=actor_user_id,
        target_membership_id=target_membership_id,
        event_type=event_type,
        from_date=from_date,
        to_date=to_date,
        page=page,
        limit=limit,
    )


@lab_audit_router.get(
    "/activity-logs",
    response_model=UserActivityLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Activity Logs",
    description="Returns operational activity history across laboratory subsystems.",
)
async def list_activity_logs(
    membership_id: uuid.UUID | None = Query(
        default=None, description="Filter by actor membership ID"
    ),
    module: str | None = Query(default=None, description="Filter by LIMS subsystem"),
    action: str | None = Query(default=None, description="Filter by operational verb"),
    from_date: datetime | None = Query(default=None, description="ISO timestamp cutoff start"),
    to_date: datetime | None = Query(default=None, description="ISO timestamp cutoff end"),
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=50, ge=1, le=100, description="Page limit"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.USER_MANAGEMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> UserActivityLogListResponse:
    return await SecurityGovernanceService.list_activity_logs(
        db=db,
        tenant_id=context.membership.tenant_id,
        membership_id=membership_id,
        module=module,
        action=action,
        from_date=from_date,
        to_date=to_date,
        page=page,
        limit=limit,
    )
