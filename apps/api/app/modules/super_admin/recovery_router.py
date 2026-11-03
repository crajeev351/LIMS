"""FastAPI Router for Controlled Laboratory Administrator Identity Recovery."""

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import require_permission
from app.modules.super_admin.recovery_schemas import (
    IdentityRecoveryCompleteRequest,
    IdentityRecoveryCompleteResponse,
    IdentityRecoveryInitiateRequest,
    IdentityRecoveryInitiateResponse,
)
from app.modules.super_admin.recovery_service import IdentityRecoveryService

recovery_router = APIRouter(
    prefix="/super-admin/laboratories",
    tags=["Controlled Identity Recovery"],
)

recovery_service = IdentityRecoveryService()


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@recovery_router.post(
    "/{lab_id}/identity-recovery/initiate",
    response_model=IdentityRecoveryInitiateResponse,
    status_code=status.HTTP_200_OK,
    summary="Initiate Administrator Identity Recovery Challenge",
    description="Generates an OTP challenge to transfer registered lab administrator identity under audit control.",
)
async def initiate_identity_recovery(
    lab_id: uuid.UUID,
    payload: IdentityRecoveryInitiateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("identity:recover")),
    db: AsyncSession = Depends(get_db_session),
) -> IdentityRecoveryInitiateResponse:
    return await recovery_service.initiate_recovery(
        db=db,
        lab_id=lab_id,
        payload=payload,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )


@recovery_router.post(
    "/{lab_id}/identity-recovery/complete",
    response_model=IdentityRecoveryCompleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete Administrator Identity Recovery Challenge",
    description="Verifies OTP and two-person authorization to permanently update the registered administrator email.",
)
async def complete_identity_recovery(
    lab_id: uuid.UUID,
    payload: IdentityRecoveryCompleteRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("identity:recover")),
    db: AsyncSession = Depends(get_db_session),
) -> IdentityRecoveryCompleteResponse:
    return await recovery_service.complete_recovery(
        db=db,
        lab_id=lab_id,
        payload=payload,
        current_admin=current_admin,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
    )
