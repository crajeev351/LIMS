"""FastAPI Router for Unified Gateway Authentication."""

import logging

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.common.unified_auth_schemas import (
    UnifiedLoginRequest,
    UnifiedLoginResponse,
    UnifiedSelectMembershipRequest,
)
from app.modules.common.unified_auth_service import UnifiedAuthService

logger = logging.getLogger("app.unified_auth_router")

unified_auth_router = APIRouter(prefix="/auth", tags=["Unified Authentication Gateway"])
unified_auth_service = UnifiedAuthService()


def _extract_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@unified_auth_router.post(
    "/unified-login",
    response_model=UnifiedLoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Unified Authentication Login",
    description="Single login entrypoint that auto-detects Platform Super Admins vs Laboratory Personnel.",
)
async def unified_login(
    payload: UnifiedLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> UnifiedLoginResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await unified_auth_service.login(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@unified_auth_router.post(
    "/login",
    response_model=UnifiedLoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Unified Authentication Login (Alias)",
    description="Alias route for single unified portal login.",
)
async def unified_login_alias(
    payload: UnifiedLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> UnifiedLoginResponse:
    return await unified_login(payload=payload, request=request, db=db)


@unified_auth_router.post(
    "/select-membership",
    response_model=UnifiedLoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete Multi-Workspace Login Selection",
    description="Selects a specific laboratory workspace and role when a user holds multiple memberships.",
)
async def unified_select_membership(
    payload: UnifiedSelectMembershipRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> UnifiedLoginResponse:
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")
    return await unified_auth_service.select_membership(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )
