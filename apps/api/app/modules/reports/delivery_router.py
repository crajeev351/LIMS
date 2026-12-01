"""FastAPI HTTP Router for L8.11 Lab Report Customer Delivery & Audit History.

Mounted under `reports_router` (`/api/v1/reports` and `/api/v1/lab/reports`).
Kept separate from `portal_report_router` to avoid circular imports during package init.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id as get_tenant_id,
)
from app.common.deps import (
    get_current_user_id,
    get_db,
)
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.reports.portal_report_schemas import (
    PortalDeliveryMetadataOptionsResponse,
    ReportDeliveryHistoryResponse,
    SendReportRequest,
    SendReportResponse,
)
from app.modules.reports.portal_report_service import ReportPortalDeliveryService

lab_report_delivery_router = APIRouter(tags=["Report Customer Delivery"])


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@lab_report_delivery_router.get(
    "/delivery/metadata/options",
    response_model=PortalDeliveryMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Lab Report Delivery Metadata Options",
)
async def get_lab_delivery_metadata_options(
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> PortalDeliveryMetadataOptionsResponse:
    """Return configured L8.11 delivery channels and statuses."""
    return ReportPortalDeliveryService.get_metadata_options()


@lab_report_delivery_router.post(
    "/{report_id}/send",
    response_model=SendReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Dispatch Released Report to Customer Channels",
)
async def send_report_to_customer(
    report_id: uuid.UUID,
    payload: SendReportRequest,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.CREATE.value)
    ),
) -> SendReportResponse:
    """Send or re-send a released report via Email, Customer Portal, or WhatsApp."""
    result = await ReportPortalDeliveryService.send_report_to_customer(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
        actor_user_id=user_id,
        payload=payload,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@lab_report_delivery_router.get(
    "/{report_id}/delivery-history",
    response_model=ReportDeliveryHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List Report Delivery & Portal Audit History",
)
async def list_report_delivery_history(
    report_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> ReportDeliveryHistoryResponse:
    """Return chronological delivery, email dispatch, download, and acknowledgement logs."""
    return await ReportPortalDeliveryService.list_report_delivery_history(
        db=db,
        tenant_id=tenant_id,
        report_id=report_id,
    )
