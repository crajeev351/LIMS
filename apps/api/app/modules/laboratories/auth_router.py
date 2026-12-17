"""FastAPI Router for Laboratory Authentication and Operational Portal Endpoints.

Endpoints:
- POST /api/v1/lab/auth/login: Normal login with email + password (no license key).
- POST /api/v1/lab/auth/refresh: Rotate refresh token and obtain new access token.
- POST /api/v1/lab/auth/logout: Revoke refresh session.
- POST /api/v1/lab/auth/forgot-password: Anti-enumeration password reset OTP request.
- POST /api/v1/lab/auth/reset-password: OTP verification and password update.
- GET  /api/v1/lab/me: Protected endpoint proving Dual-State Gatekeeper and RLS enforcement.
"""

import logging

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.engine import get_db_session
from app.modules.laboratories.auth_schemas import (
    LabForgotPasswordRequest,
    LabForgotPasswordResponse,
    LabLaboratorySummary,
    LabLoginRequest,
    LabLoginResponse,
    LabLogoutRequest,
    LabLogoutResponse,
    LabMeResponse,
    LabRefreshTokenRequest,
    LabRefreshTokenResponse,
    LabResetPasswordRequest,
    LabResetPasswordResponse,
    LabSubscriptionSummary,
    LabTenantSummary,
    LabUserSummary,
)
from app.modules.laboratories.auth_service import LabAuthService, get_lab_auth_service
from app.modules.laboratories.dependencies import require_active_tenant
from app.modules.laboratories.models import LabUser
from app.modules.subscriptions.models import Subscription

logger = logging.getLogger("app.lab.auth_router")

lab_auth_router = APIRouter(prefix="/auth", tags=["Laboratory Authentication"])
lab_portal_router = APIRouter(prefix="", tags=["Laboratory Portal"])


async def get_auth_service(request: Request) -> LabAuthService:
    """FastAPI dependency to get request-scoped LabAuthService."""
    return get_lab_auth_service(request)


def _extract_client_ip(request: Request) -> str:
    """Extracts client IP address safely considering reverse proxies."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


# ------------------------------------------------------------------------------
# 1. Login
# ------------------------------------------------------------------------------
@lab_auth_router.post(
    "/login",
    response_model=LabLoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Laboratory User Login",
    description="Authenticates laboratory user credentials. Returns JWT tokens and dual-state active flags. No license key required.",
)
async def login(
    payload: LabLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_auth_service),
) -> LabLoginResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await auth_service.login(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


# ------------------------------------------------------------------------------
# 2. Refresh Token
# ------------------------------------------------------------------------------
@lab_auth_router.post(
    "/refresh",
    response_model=LabRefreshTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate Refresh Token",
    description="Submits an unrevoked refresh token to obtain a fresh access token with single-use rotation.",
)
async def refresh_tokens(
    payload: LabRefreshTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_auth_service),
) -> LabRefreshTokenResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await auth_service.refresh_tokens(
        db=db,
        refresh_token=payload.refresh_token,
        client_ip=client_ip,
        user_agent=user_agent,
    )


# ------------------------------------------------------------------------------
# 3. Logout
# ------------------------------------------------------------------------------
@lab_auth_router.post(
    "/logout",
    response_model=LabLogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Session",
    description="Revokes the active refresh session to complete user logout.",
)
async def logout(
    payload: LabLogoutRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_auth_service),
) -> LabLogoutResponse:
    return await auth_service.logout(
        db=db,
        refresh_token=payload.refresh_token,
    )


# ------------------------------------------------------------------------------
# 4. Forgot Password
# ------------------------------------------------------------------------------
@lab_auth_router.post(
    "/forgot-password",
    response_model=LabForgotPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Initiate Password Reset",
    description="Dispatches a 6-digit OTP code to the registered email address with 15-minute validity. Always returns generic success.",
)
async def forgot_password(
    payload: LabForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_auth_service),
) -> LabForgotPasswordResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await auth_service.forgot_password(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


# ------------------------------------------------------------------------------
# 5. Reset Password
# ------------------------------------------------------------------------------
@lab_auth_router.post(
    "/reset-password",
    response_model=LabResetPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify OTP and Reset Password",
    description="Validates OTP verification code, applies platform password policy, updates credentials, and revokes existing sessions.",
)
async def reset_password(
    payload: LabResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_auth_service),
) -> LabResetPasswordResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await auth_service.reset_password(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


# ------------------------------------------------------------------------------
# 6. Protected Operational Profile Endpoint (Dual-State Gatekeeper Guarded)
# ------------------------------------------------------------------------------
@lab_portal_router.get(
    "/me",
    response_model=LabMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Current Laboratory User & Tenant Context",
    description="Protected endpoint returning authenticated user, laboratory profile, tenant boundary, and subscription details. Blocked by Gatekeeper if lab is suspended or subscription is inactive.",
)
async def get_lab_me(
    user: LabUser = Depends(require_active_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> LabMeResponse:
    # Query current subscription
    sub_query = (
        select(Subscription)
        .options(selectinload(Subscription.plan))
        .where(Subscription.laboratory_id == user.laboratory_id)
        .order_by(Subscription.created_at.desc())
    )
    subscription = (await db.execute(sub_query)).scalars().first()

    from datetime import UTC, datetime

    now = datetime.now(UTC)
    is_sub_active = (
        subscription is not None
        and subscription.status == "ACTIVE"
        and (subscription.end_date is None or subscription.end_date >= now)
    )

    return LabMeResponse(
        user=LabUserSummary.model_validate(user),
        laboratory=LabLaboratorySummary.model_validate(user.laboratory),
        tenant=LabTenantSummary.model_validate(user.tenant),
        subscription=LabSubscriptionSummary(
            id=subscription.id if subscription else None,
            status=subscription.status if subscription else "NO_SUBSCRIPTION",
            plan_name=subscription.plan.name if (subscription and subscription.plan) else None,
            start_date=subscription.start_date if subscription else None,
            end_date=subscription.end_date if subscription else None,
            is_active=is_sub_active,
        ),
    )
