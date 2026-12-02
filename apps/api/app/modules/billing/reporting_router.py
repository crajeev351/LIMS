"""FastAPI HTTP Routers for Module 9 Part L9.12 — Accounts Dashboard & 14 Financial Reports."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.rate_limits import enforce_billing_rate_limit
from app.modules.billing.reporting_schemas import (
    AsyncExportJobResponse,
    DashboardKpiResponse,
    FinancialReportDefinitionItem,
    FinancialReportResultResponse,
    SendReportEmailRequest,
)
from app.modules.billing.reporting_service import FinancialReportingService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

reporting_router = APIRouter(prefix="/billing", tags=["Billing Dashboard & Financial Reports"])


@reporting_router.get("/dashboard/kpis", response_model=DashboardKpiResponse)
async def get_billing_dashboard_kpis(
    as_of_date: date | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> DashboardKpiResponse:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialReportingService.get_dashboard_kpis(
        db, context.tenant_id, as_of_date=as_of_date
    )


@reporting_router.get("/reports/definitions", response_model=list[FinancialReportDefinitionItem])
async def list_financial_report_definitions(
    active_only: bool = True,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[FinancialReportDefinitionItem]:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialReportingService.list_report_definitions(
        db, context.tenant_id, active_only=active_only
    )


@reporting_router.get("/reports/{report_code}", response_model=FinancialReportResultResponse)
async def run_financial_report(
    report_code: str,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    payment_method_code: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> FinancialReportResultResponse:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialReportingService.run_report(
        db,
        context.tenant_id,
        report_code,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        section_id=section_id,
        payment_method_code=payment_method_code,
        status_filter=status_filter,
    )


@reporting_router.get("/reports/{report_code}/export")
async def export_financial_report(
    report_code: str,
    format_type: str = Query(default="XLSX", alias="format"),
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    payment_method_code: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EXPORT.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("exports")),
) -> Response:
    await set_tenant_context(db, context.tenant_id)
    out_bytes, filename, content_type, _ = await FinancialReportingService.export_report_bytes(
        db,
        context.tenant_id,
        context.user.id,
        report_code,
        format_type,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        section_id=section_id,
        payment_method_code=payment_method_code,
        status_filter=status_filter,
    )
    return Response(
        content=out_bytes,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@reporting_router.post(
    "/reports/{report_code}/export-async",
    response_model=AsyncExportJobResponse,
)
async def export_financial_report_async(
    report_code: str,
    format_type: str = Query(default="XLSX", alias="format"),
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    payment_method_code: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EXPORT.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("exports")),
) -> AsyncExportJobResponse:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialReportingService.run_async_large_export(
        db,
        context.tenant_id,
        context.user.id,
        report_code,
        format_type,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        section_id=section_id,
        payment_method_code=payment_method_code,
        status_filter=status_filter,
    )


@reporting_router.post("/reports/{report_code}/email")
async def email_financial_report(
    report_code: str,
    payload: SendReportEmailRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EXPORT.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("exports")),
) -> dict[str, str]:
    await set_tenant_context(db, context.tenant_id)
    log = await FinancialReportingService.email_report(
        db,
        context.tenant_id,
        context.user.id,
        report_code,
        recipient_email=payload.recipient_email,
        export_format=payload.export_format,
        date_from=payload.date_from,
        date_to=payload.date_to,
        customer_id=payload.customer_id,
        section_id=payload.section_id,
        payment_method_code=payload.payment_method_code,
        status_filter=payload.status,
        message=payload.message,
    )
    return {
        "email_log_id": str(log.id),
        "recipient_email": log.recipient_email,
        "status": log.status,
    }
