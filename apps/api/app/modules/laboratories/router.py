"""FastAPI Router for Laboratory Management and Administrative Lookups."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.common.enums import LaboratoryStatus, PaymentStatus
from app.modules.laboratories.schemas import (
    LaboratoryCreateRequest,
    LaboratoryListResponse,
    LaboratoryReactivateRequest,
    LaboratoryResponse,
    LaboratorySuspendRequest,
    LaboratoryTypeCreateRequest,
    LaboratoryTypeResponse,
    LaboratoryUpdateRequest,
    LocationLookupsResponse,
    SubscriptionDurationOptionResponse,
    SubscriptionPlanResponse,
)
from app.modules.laboratories.service import LaboratoryService
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import require_permission

# Router for laboratory operations: /api/v1/super-admin/laboratories
laboratories_router = APIRouter(
    prefix="/super-admin/laboratories", tags=["Super Admin Laboratories"]
)

# Router for lookups: /api/v1/super-admin/lookups
lookups_router = APIRouter(prefix="/super-admin/lookups", tags=["Super Admin Lookups"])

laboratory_service = LaboratoryService()


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ------------------------------------------------------------------------------
# Laboratory CRUD Endpoints
# ------------------------------------------------------------------------------
@laboratories_router.post(
    "",
    response_model=LaboratoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Laboratory & Tenant Onboarding",
    description="Atomically creates Laboratory master record, isolated tenant identity, lab contact, and pending subscription.",
)
async def create_laboratory(
    payload: LaboratoryCreateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("lab:create")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)

    return await laboratory_service.create_laboratory(
        db=db,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@laboratories_router.get(
    "",
    response_model=LaboratoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratories",
    description="Lists registered laboratories with pagination, searching, sorting, and status/payment filters.",
)
async def list_laboratories(
    page: int = Query(default=1, ge=1, description="Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page"),
    status: LaboratoryStatus | None = Query(
        default=None, description="Filter by laboratory status"
    ),
    lab_type_id: uuid.UUID | None = Query(
        default=None, description="Filter by laboratory category"
    ),
    payment_status: PaymentStatus | None = Query(
        default=None, description="Filter by payment status"
    ),
    expiry_window: str | None = Query(
        default=None,
        description="Filter by expiry window ('7d', '30d', '60d', 'expired')",
    ),
    search: str | None = Query(default=None, description="Search name, email, phone, city"),
    sort_by: str = Query(
        default="created_at",
        description="Field to sort by ('created_at', 'name', 'status', 'city')",
    ),
    sort_order: str = Query(default="desc", description="Sort order ('asc' or 'desc')"),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryListResponse:
    return await laboratory_service.list_laboratories(
        db=db,
        page=page,
        page_size=page_size,
        status=status,
        lab_type_id=lab_type_id,
        payment_status=payment_status,
        expiry_window=expiry_window,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@laboratories_router.get(
    "/types",
    response_model=list[LaboratoryTypeResponse],
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Categories",
    description="Lists active laboratory classification categories.",
)
async def list_types_on_labs(
    active_only: bool = Query(default=True),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[LaboratoryTypeResponse]:
    return await laboratory_service.list_laboratory_types(db=db, active_only=active_only)


@laboratories_router.post(
    "/types",
    response_model=LaboratoryTypeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Laboratory Category",
    description="Allows Super Admin to add new maintainable laboratory types/categories.",
)
async def create_laboratory_type(
    payload: LaboratoryTypeCreateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("lab:create")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryTypeResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)

    return await laboratory_service.create_laboratory_type(
        db=db,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@laboratories_router.get(
    "/{lab_id}",
    response_model=LaboratoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Profile",
    description="Retrieves comprehensive details for a specific laboratory including tenant and subscription metadata.",
)
async def get_laboratory(
    lab_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryResponse:
    return await laboratory_service.get_laboratory(db=db, lab_id=lab_id)


@laboratories_router.patch(
    "/{lab_id}",
    response_model=LaboratoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory Profile",
    description="Updates laboratory details, addresses, and primary contact information with audit logging.",
)
async def update_laboratory(
    lab_id: uuid.UUID,
    payload: LaboratoryUpdateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("lab:update")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)

    return await laboratory_service.update_laboratory(
        db=db,
        lab_id=lab_id,
        payload=payload,
        current_admin=current_admin,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@laboratories_router.post(
    "/{lab_id}/suspend",
    response_model=LaboratoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Suspend Laboratory Access",
    description="Manually suspends an operating laboratory, revokes active sessions, and evicts gatekeeper cache.",
)
async def suspend_laboratory(
    lab_id: uuid.UUID,
    payload: LaboratorySuspendRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("lab:update")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)

    return await laboratory_service.suspend_laboratory(
        db=db,
        lab_id=lab_id,
        reason=payload.reason,
        current_admin=current_admin,
        confirmation_password=payload.confirmation_password,
        confirmation_mfa_code=payload.confirmation_mfa_code,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


@laboratories_router.post(
    "/{lab_id}/reactivate",
    response_model=LaboratoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Reactivate Laboratory Access",
    description="Reactivates a suspended laboratory and evicts its gatekeeper cache.",
)
async def reactivate_laboratory(
    lab_id: uuid.UUID,
    payload: LaboratoryReactivateRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(require_permission("lab:update")),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryResponse:
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    correlation_id = getattr(request.state, "correlation_id", None)

    return await laboratory_service.reactivate_laboratory(
        db=db,
        lab_id=lab_id,
        current_admin=current_admin,
        reason=payload.reason,
        confirmation_password=payload.confirmation_password,
        confirmation_mfa_code=payload.confirmation_mfa_code,
        client_ip=client_ip,
        user_agent=user_agent,
        correlation_id=correlation_id,
    )


# ------------------------------------------------------------------------------
# Administrative Lookup Endpoints
# ------------------------------------------------------------------------------
@lookups_router.get(
    "/categories",
    response_model=list[LaboratoryTypeResponse],
    status_code=status.HTTP_200_OK,
    summary="Lookup Laboratory Categories",
)
async def lookup_lab_types(
    active_only: bool = Query(default=True),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[LaboratoryTypeResponse]:
    return await laboratory_service.list_laboratory_types(db=db, active_only=active_only)


@lookups_router.get(
    "/lab-types",
    response_model=list[LaboratoryTypeResponse],
    status_code=status.HTTP_200_OK,
    summary="Lookup Laboratory Categories (alias)",
    deprecated=True,
    include_in_schema=False,
)
async def lookup_lab_types_alias(
    active_only: bool = Query(default=True),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[LaboratoryTypeResponse]:
    """Deprecated alias for /categories. Use /categories instead."""
    return await laboratory_service.list_laboratory_types(db=db, active_only=active_only)


@lookups_router.get(
    "/plans",
    response_model=list[SubscriptionPlanResponse],
    status_code=status.HTTP_200_OK,
    summary="Lookup Subscription Plans",
)
async def lookup_subscription_plans(
    active_only: bool = Query(default=True),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[SubscriptionPlanResponse]:
    return await laboratory_service.list_subscription_plans(db=db, active_only=active_only)


@lookups_router.get(
    "/durations",
    response_model=list[SubscriptionDurationOptionResponse],
    status_code=status.HTTP_200_OK,
    summary="Lookup Subscription Duration Options",
)
async def lookup_duration_options(
    active_only: bool = Query(default=True),
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db_session),
) -> list[SubscriptionDurationOptionResponse]:
    return await laboratory_service.list_duration_options(db=db, active_only=active_only)


@lookups_router.get(
    "/locations",
    response_model=LocationLookupsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lookup Geographic Locations (States & Countries)",
)
async def lookup_locations(
    current_admin: PlatformAdmin = Depends(require_permission("lab:read")),
) -> LocationLookupsResponse:
    return laboratory_service.get_location_lookups()
