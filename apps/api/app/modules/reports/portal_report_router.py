"""FastAPI HTTP Router for L8.11 Customer Portal Report Access & Certificate Verification.

Provides `customer_report_portal_router` for:
- Customer-authenticated report listing, HTML/PDF viewing, short-lived signed S3 PDF download,
  authorized PDF streaming, and formal receipt acknowledgement.
- Unauthenticated public ULR certificate verification (zero customer PII).
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.customers.portal_service import (
    CustomerAuthenticatedContext,
    get_current_customer_context,
)
from app.modules.reports.portal_report_schemas import (
    CustomerAcknowledgeRequest,
    CustomerAcknowledgeResponse,
    CustomerReportDetailResponse,
    CustomerReportDownloadResponse,
    CustomerReportListResponse,
    PortalDeliveryMetadataOptionsResponse,
    PublicCertificateVerifyResponse,
)
from app.modules.reports.portal_report_service import ReportPortalDeliveryService

customer_report_portal_router = APIRouter(
    tags=["Customer Portal Reports & Certificate Verification"]
)


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@customer_report_portal_router.get(
    "/reports/metadata/options",
    response_model=PortalDeliveryMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Portal Report Delivery & Visibility Options",
)
async def get_customer_portal_delivery_metadata() -> PortalDeliveryMetadataOptionsResponse:
    """Return dynamic L8.11 delivery channels, statuses, TTL, and visibility rules."""
    return ReportPortalDeliveryService.get_metadata_options()


@customer_report_portal_router.get(
    "/reports",
    response_model=CustomerReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Customer Released Reports",
)
async def list_customer_reports(
    search: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    test_name: str | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerReportListResponse:
    """List RELEASED (and WITHDRAWN notice) reports strictly owned by the signed-in customer."""
    return await ReportPortalDeliveryService.list_customer_reports(
        db=db,
        ctx=ctx,
        search=search,
        status_filter=status_filter,
        test_name=test_name,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )


@customer_report_portal_router.get(
    "/reports/{report_id}",
    response_model=CustomerReportDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Report Detail & HTML Certificate",
)
async def get_customer_report_detail(
    report_id: uuid.UUID,
    request: Request,
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerReportDetailResponse:
    """Return customer-safe HTML certificate preview, signatories, and checksum."""
    result = await ReportPortalDeliveryService.get_customer_report_detail(
        db=db,
        ctx=ctx,
        report_id=report_id,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@customer_report_portal_router.get(
    "/reports/{report_id}/download",
    response_model=CustomerReportDownloadResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Short-Lived Signed PDF Download Link",
)
async def get_customer_report_download(
    report_id: uuid.UUID,
    request: Request,
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerReportDownloadResponse:
    """Return 15-minute presigned S3 download URL and authorized PDF stream fallback."""
    result = await ReportPortalDeliveryService.get_customer_report_download(
        db=db,
        ctx=ctx,
        report_id=report_id,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@customer_report_portal_router.get(
    "/reports/{report_id}/pdf",
    status_code=status.HTTP_200_OK,
    summary="Stream Authorized Customer Report PDF",
)
async def stream_customer_report_pdf(
    report_id: uuid.UUID,
    request: Request,
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    """Authorized PDF download stream for the authenticated owning customer."""
    pdf_bytes, filename, sha256 = await ReportPortalDeliveryService.stream_customer_report_pdf(
        db=db,
        ctx=ctx,
        report_id=report_id,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    }
    if sha256:
        headers["X-Report-SHA256"] = sha256
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)


@customer_report_portal_router.post(
    "/reports/{report_id}/acknowledge",
    response_model=CustomerAcknowledgeResponse,
    status_code=status.HTTP_200_OK,
    summary="Acknowledge Report Receipt",
)
async def acknowledge_customer_report(
    report_id: uuid.UUID,
    request: Request,
    payload: CustomerAcknowledgeRequest = CustomerAcknowledgeRequest(),
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerAcknowledgeResponse:
    """Record formal customer receipt acknowledgement for ISO 17025 delivery audit trail."""
    result = await ReportPortalDeliveryService.acknowledge_customer_report(
        db=db,
        ctx=ctx,
        report_id=report_id,
        payload=payload,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@customer_report_portal_router.get(
    "/verify/{ulr_number}",
    response_model=PublicCertificateVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify Certificate Authenticity by ULR (Public)",
)
async def verify_certificate_by_ulr(
    ulr_number: str,
    version: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db_session),
) -> PublicCertificateVerifyResponse:
    """Unauthenticated QR / ULR authenticity check returning zero customer PII."""
    return await ReportPortalDeliveryService.verify_certificate_by_ulr(
        db=db,
        ulr_number=ulr_number,
        version_number=version,
    )
