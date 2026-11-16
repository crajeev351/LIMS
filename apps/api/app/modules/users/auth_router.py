"""FastAPI Router for Unified Multi-Tenant User Authentication and Workspace Switching."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.users.auth_schemas import (
    LogoutResponse,
    MembershipSelectionResponse,
    SelectMembershipRequest,
    SwitchMembershipRequest,
    UserLoginRequest,
    UserProfileResponse,
    UserRefreshTokenRequest,
    UserTokenResponse,
)
from app.modules.users.auth_service import UnifiedAuthService, get_unified_auth_service
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

users_auth_router = APIRouter(prefix="/users/auth", tags=["User Authentication & Workspaces"])


def _get_client_ip(request: Request) -> str | None:
    """Extracts client IP considering standard reverse-proxy forwarding headers."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else None


@users_auth_router.post(
    "/login",
    response_model=UserTokenResponse | MembershipSelectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Unified User Login",
    description="Authenticates against global user credentials and resolves active laboratory memberships.",
)
async def login(
    payload: UserLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> UserTokenResponse | MembershipSelectionResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.login(
        db=db,
        email=payload.email,
        password=payload.password,
        target_membership_id=payload.membership_id,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@users_auth_router.post(
    "/select-membership",
    response_model=UserTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete Multi-Tenant Selection",
    description="Selects an active facility for users belonging to multiple laboratories.",
)
async def select_membership(
    payload: SelectMembershipRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> UserTokenResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.complete_membership_selection(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@users_auth_router.post(
    "/switch-membership",
    response_model=UserTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Switch Active Laboratory Workspace",
    description="Transitions an authenticated session into a different laboratory membership.",
)
async def switch_membership(
    payload: SwitchMembershipRequest,
    request: Request,
    auth_context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> UserTokenResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.switch_membership(
        db=db,
        user_id=auth_context.user.id,
        target_membership_id=payload.target_membership_id,
        current_session_id=auth_context.session_id,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@users_auth_router.post(
    "/refresh",
    response_model=UserTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh Access Token with Rotation",
    description="Rotates opaque refresh token and issues a new access token with latest permission version.",
)
async def refresh_token(
    payload: UserRefreshTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> UserTokenResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.refresh_access_token(
        db=db,
        refresh_token=payload.refresh_token,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@users_auth_router.post(
    "/logout",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="User Session Logout",
    description="Terminates the active user session and invalidates refresh token.",
)
async def logout(
    auth_context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> LogoutResponse:
    if auth_context.session_id:
        await auth_service.logout(db=db, session_id=auth_context.session_id)
    return LogoutResponse()


@users_auth_router.get(
    "/me",
    response_model=UserProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Current Authenticated User Profile",
    description="Retrieves current global user identity, active laboratory membership, roles, and sections.",
)
async def get_me(
    auth_context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    auth_service: UnifiedAuthService = Depends(get_unified_auth_service),
) -> UserProfileResponse:
    return await auth_service.get_current_user_profile(
        db=db,
        user_id=auth_context.user.id,
        membership_id=auth_context.membership.id,
    )
