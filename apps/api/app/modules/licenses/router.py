"""FastAPI Router for License Issuance, Activation Resend, Revocation, and Audit Listings."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.common.enums import LicenseStatus
from app.modules.licenses.schemas import (
    IssueLicenseRequest,
    IssueLicenseResponse,
    LicenseListResponse,
    LicenseSummaryResponse,
    ResendActivationRequest,
    RevokeLicenseRequest,
)
from app.modules.licenses.service import get_license_service
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import require_permission

# Router for platform licenses: /api/v1/super-admin/licenses
licenses_router = APIRouter(prefix="/super-admin/licenses", tags=["Super Admin Licenses"])

# Router for laboratory license operations: /api/v1/super-admin/laboratories
lab_licenses_router = APIRouter(
    prefix="/super-admin/laboratories", tags=["Super Admin Laboratories"]
)


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# Laboratory-Scoped License Actions
# ------------------------------------------------------------------------------
@lab_licenses_router.post(
    "/{id}/issue-license",
    response_model=IssueLicenseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue Laboratory Activation License",
    description="Generates an unguessable 16-digit activation key, saves HMAC verifier, and queues background activation email.",
)
async def issue_license(
    id: uuid.UUID,
    payload: IssueLicenseRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("license:create")),
    db: AsyncSession = Depends(get_db_session),
) -> IssueLicenseResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)
    license_service = get_license_service()

    return await license_service.issue_license_for_laboratory(
        session=db,
        laboratory_id=id,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@lab_licenses_router.post(
    "/{id}/resend-activation",
    response_model=IssueLicenseResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend Laboratory Activation Instructions",
    description="Zero-knowledge pattern: Revokes prior unredeemed key, generates fresh 16-digit key, and dispatches activation email.",
)
async def resend_activation(
    id: uuid.UUID,
    payload: ResendActivationRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("license:create")),
    db: AsyncSession = Depends(get_db_session),
) -> IssueLicenseResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)
    license_service = get_license_service()

    return await license_service.resend_activation_key(
        session=db,
        laboratory_id=id,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@lab_licenses_router.get(
    "/{id}/licenses",
    response_model=LicenseListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Licenses",
    description="Lists all historical and current license records for a specific laboratory.",
)
async def list_laboratory_licenses(
    id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: LicenseStatus | None = Query(default=None),
    current_admin: PlatformAdmin = Depends(require_permission("license:read")),
    db: AsyncSession = Depends(get_db_session),
) -> LicenseListResponse:
    license_service = get_license_service()
    return await license_service.list_licenses(
        session=db,
        page=page,
        page_size=page_size,
        status=status,
        laboratory_id=id,
    )


# ------------------------------------------------------------------------------
# Global License Operations
# ------------------------------------------------------------------------------
@licenses_router.get(
    "",
    response_model=LicenseListResponse,
    status_code=status.HTTP_200_OK,
    summary="List All Platform Licenses",
    description="Lists all issued activation keys across laboratories with status filtering and pagination.",
)
async def list_all_licenses(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: LicenseStatus | None = Query(default=None),
    laboratory_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(
        default=None, description="Search by registered administrator email"
    ),
    sort_by: str = Query(
        default="created_at",
        description="Field to sort by ('created_at', 'issued_at', 'expires_at')",
    ),
    sort_order: str = Query(default="desc", description="Sort order ('asc' or 'desc')"),
    current_admin: PlatformAdmin = Depends(require_permission("license:read")),
    db: AsyncSession = Depends(get_db_session),
) -> LicenseListResponse:
    license_service = get_license_service()
    return await license_service.list_licenses(
        session=db,
        page=page,
        page_size=page_size,
        status=status,
        laboratory_id=laboratory_id,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@licenses_router.post(
    "/{license_id}/revoke",
    response_model=LicenseSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Unredeemed License",
    description="Manually revokes an unredeemed activation license key. Requires explicit confirmation.",
)
async def revoke_license(
    license_id: uuid.UUID,
    payload: RevokeLicenseRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("license:delete")),
    db: AsyncSession = Depends(get_db_session),
) -> LicenseSummaryResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)
    license_service = get_license_service()

    return await license_service.revoke_license_key(
        session=db,
        license_id=license_id,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )
