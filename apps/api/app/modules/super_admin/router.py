"""FastAPI Route Handlers for Super Admin Authentication & Session Management."""

import uuid

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UnauthorizedError
from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.auth import SuperAdminAuthService
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.super_admin.schemas import (
    AdminProfileResponse,
    AuthSuccessResponse,
    LoginResponse,
    LogoutRequest,
    MessageResponse,
    MfaEnrollRequest,
    MfaEnrollResponse,
    MfaVerifyRequest,
    RefreshTokenRequest,
    SessionListResponse,
    SuperAdminLoginRequest,
)

auth_router = APIRouter(prefix="/super-admin/auth", tags=["Super Admin Authentication"])
auth_service = SuperAdminAuthService()


def _get_client_ip(request: Request) -> str | None:
    """Extracts client IP respecting proxy headers if present."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@auth_router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin Initial Login Step",
    description="Validates administrative credentials and generates an MFA challenge or enrollment token.",
)
async def login(
    payload: SuperAdminLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> LoginResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await auth_service.login(
        db=db,
        email=payload.email,
        password=payload.password,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@auth_router.post(
    "/mfa/enroll",
    response_model=MfaEnrollResponse,
    status_code=status.HTTP_200_OK,
    summary="Enroll Mandatory MFA",
    description="Generates a new Base32 TOTP secret and recovery codes for initial administrator setup.",
)
async def enroll_mfa(
    request: Request,
    payload: MfaEnrollRequest | None = None,
    authorization: str | None = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db_session),
) -> MfaEnrollResponse:
    # Resolve MFA token from body or Authorization header
    mfa_token: str | None = payload.mfa_token if payload else None
    if not mfa_token and authorization and authorization.startswith("Bearer "):
        mfa_token = authorization.split("Bearer ", 1)[1].strip()

    if not mfa_token:
        raise UnauthorizedError("MFA enrollment token required.")

    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.enroll_mfa(
        db=db,
        mfa_token=mfa_token,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@auth_router.post(
    "/mfa/verify",
    response_model=AuthSuccessResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify MFA Code & Complete Authentication",
    description="Validates 6-digit TOTP code and issues signed access token and rotating refresh token.",
)
async def verify_mfa(
    payload: MfaVerifyRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSuccessResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.verify_mfa(
        db=db,
        mfa_token=payload.mfa_token,
        code=payload.code,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@auth_router.post(
    "/refresh",
    response_model=AuthSuccessResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate Refresh Token & Issue Access Token",
    description="Implements token family rotation and invalidates compromised sessions upon reuse.",
)
async def refresh_tokens(
    payload: RefreshTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSuccessResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await auth_service.refresh_tokens(
        db=db,
        refresh_token_str=payload.refresh_token,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@auth_router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Terminate Super Admin Session",
    description="Revokes the active refresh session in the database.",
)
async def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    current_sid = getattr(request.state, "current_session_id", None)
    refresh_token_str = payload.refresh_token if payload else None

    await auth_service.logout(
        db=db,
        current_admin=current_admin,
        session_id=current_sid,
        refresh_token_str=refresh_token_str,
        client_ip=client_ip,
        user_agent=user_agent,
    )
    return MessageResponse(message="Successfully logged out.")


@auth_router.get(
    "/sessions",
    response_model=SessionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Active Super Admin Sessions",
    description="Returns metadata of unexpired and unrevoked login sessions for the administrator.",
)
async def list_sessions(
    request: Request,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SessionListResponse:
    current_sid = getattr(request.state, "current_session_id", None)
    return await auth_service.list_active_sessions(
        db=db,
        current_admin=current_admin,
        current_session_id=current_sid,
    )


@auth_router.delete(
    "/sessions/{session_id}",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Specific Super Admin Session",
    description="Terminates a designated session identifier.",
)
async def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    await auth_service.revoke_session(
        db=db,
        current_admin=current_admin,
        session_id=session_id,
        client_ip=client_ip,
        user_agent=user_agent,
    )
    return MessageResponse(message="Session revoked successfully.")


@auth_router.post(
    "/sessions/revoke-all",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke All Super Admin Sessions",
    description="Terminates all active login sessions for the administrator.",
)
async def revoke_all_sessions(
    request: Request,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    await auth_service.revoke_all_sessions(
        db=db,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
    )
    return MessageResponse(message="All active sessions revoked successfully.")


@auth_router.get(
    "/me",
    response_model=AdminProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Current Super Admin Identity",
    description="Returns the profile and assigned role permissions of the authenticated administrator.",
)
async def get_me(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
) -> AdminProfileResponse:
    permissions = current_admin.role.permissions if current_admin.role else []
    return AdminProfileResponse(
        id=current_admin.id,
        email=current_admin.email,
        full_name=current_admin.full_name,
        role=current_admin.role.name,
        permissions=permissions,
    )
