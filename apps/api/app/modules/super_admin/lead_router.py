"""FastAPI router for Demo Booking Leads ingestion and platform administration."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.lead_schemas import (
    DemoBookingCreateRequest,
    DemoBookingLeadResponse,
    DemoBookingListResponse,
    DemoBookingStatusUpdateRequest,
)
from app.modules.super_admin.lead_service import DemoLeadService
from app.modules.super_admin.permissions import require_permission

leads_router = APIRouter(tags=["Live Demo Booking & Leads Management"])
lead_service = DemoLeadService()


# --------------------------------------------------------------------------
# Public Ingestion Route (Triggered from Homepage 'Book a Live Demo' modal)
# --------------------------------------------------------------------------
@leads_router.post(
    "/demo-booking",
    response_model=DemoBookingLeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit Live Demo Request",
    description="Public endpoint to capture inbound laboratory demonstration requests.",
)
async def submit_demo_booking(
    payload: DemoBookingCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> DemoBookingLeadResponse:
    # Resolve client IP address considering proxy headers
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    else:
        client_ip = (
            request.headers.get("CF-Connecting-IP")
            or request.headers.get("X-Real-IP")
            or (request.client.host if request.client else None)
        )
    user_agent = request.headers.get("user-agent")

    return await lead_service.create_lead(
        db=db,
        payload=payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@leads_router.get(
    "/demo-booking/options",
    response_model=dict[str, list[str]],
    status_code=status.HTTP_200_OK,
    summary="Get Dropdown Options for Demo Modal",
)
async def get_demo_booking_options() -> dict[str, list[str]]:
    from app.modules.super_admin.master_settings_router import _load_demo_options

    return _load_demo_options()


# --------------------------------------------------------------------------
# Super Admin Governance Routes (Platform Users navigation view)
# --------------------------------------------------------------------------
@leads_router.get(
    "/super-admin/demo-leads",
    response_model=DemoBookingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Demo Booking Inquiries",
)
async def list_demo_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    status: str | None = Query(None),
    search: str | None = Query(None),
    current_admin: PlatformAdmin = Depends(require_permission("users:read")),
    db: AsyncSession = Depends(get_db_session),
) -> DemoBookingListResponse:
    return await lead_service.list_leads(
        db=db,
        page=page,
        page_size=page_size,
        status=status,
        search=search,
    )


@leads_router.patch(
    "/super-admin/demo-leads/{lead_id}/status",
    response_model=DemoBookingLeadResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Demo Lead Status",
)
async def update_demo_lead_status(
    lead_id: uuid.UUID,
    payload: DemoBookingStatusUpdateRequest,
    current_admin: PlatformAdmin = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db_session),
) -> DemoBookingLeadResponse:
    return await lead_service.update_lead_status(
        db=db,
        lead_id=lead_id,
        new_status=payload.status,
    )


@leads_router.delete(
    "/super-admin/demo-leads/{lead_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete Demo Lead",
)
async def delete_demo_lead(
    lead_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(require_permission("users:delete")),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    return await lead_service.delete_lead(db=db, lead_id=lead_id)
