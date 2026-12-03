"""FastAPI HTTP Router for Module 9 Part L9.5 — Financial Periods, Approvals & Retention Policy."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.period_schemas import (
    ApprovalRequestResponse,
    FinancialPeriodCreateRequest,
    FinancialPeriodResponse,
    GenerateFiscalYearPeriodsRequest,
    PeriodActionRequest,
    PeriodDecisionRequest,
    RetentionPolicyConfig,
)
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

period_router = APIRouter(prefix="/billing/periods", tags=["Financial Periods & Approvals"])


@period_router.get("", response_model=list[FinancialPeriodResponse])
async def list_financial_periods(
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[FinancialPeriodResponse]:
    await set_tenant_context(db, context.tenant_id)
    periods = await FinancialPeriodService.list_periods(db, context.tenant_id, status=status_filter)
    return [FinancialPeriodResponse.model_validate(p) for p in periods]


@period_router.post(
    "",
    response_model=FinancialPeriodResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_financial_period(
    payload: FinancialPeriodCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> FinancialPeriodResponse:
    await set_tenant_context(db, context.tenant_id)
    period = await FinancialPeriodService.create_period(
        db, context.tenant_id, context.user.id, payload
    )
    return FinancialPeriodResponse.model_validate(period)


@period_router.post(
    "/generate-fy",
    response_model=list[FinancialPeriodResponse],
    status_code=status.HTTP_201_CREATED,
)
async def generate_fiscal_year_periods(
    payload: GenerateFiscalYearPeriodsRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> list[FinancialPeriodResponse]:
    await set_tenant_context(db, context.tenant_id)
    periods = await FinancialPeriodService.generate_fy_periods(
        db, context.tenant_id, context.user.id, anchor_date=payload.anchor_date
    )
    return [FinancialPeriodResponse.model_validate(p) for p in periods]


@period_router.post(
    "/{period_id}/request-close",
    response_model=FinancialPeriodResponse,
)
async def request_period_close(
    period_id: uuid.UUID,
    payload: PeriodActionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> FinancialPeriodResponse:
    await set_tenant_context(db, context.tenant_id)
    period, _ = await FinancialPeriodService.request_period_close(
        db, context.tenant_id, period_id, context.user.id, payload.reason
    )
    return FinancialPeriodResponse.model_validate(period)


@period_router.post(
    "/{period_id}/decide-close",
    response_model=FinancialPeriodResponse,
)
async def decide_period_close(
    period_id: uuid.UUID,
    payload: PeriodDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> FinancialPeriodResponse:
    await set_tenant_context(db, context.tenant_id)
    period = await FinancialPeriodService.decide_period_close(
        db,
        context.tenant_id,
        period_id,
        context.user.id,
        payload.decision,
        remarks=payload.remarks,
    )
    return FinancialPeriodResponse.model_validate(period)


@period_router.post(
    "/{period_id}/request-reopen",
    response_model=FinancialPeriodResponse,
)
async def request_period_reopen(
    period_id: uuid.UUID,
    payload: PeriodActionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> FinancialPeriodResponse:
    await set_tenant_context(db, context.tenant_id)
    period, _ = await FinancialPeriodService.request_period_reopen(
        db, context.tenant_id, period_id, context.user.id, payload.reason
    )
    return FinancialPeriodResponse.model_validate(period)


@period_router.post(
    "/{period_id}/decide-reopen",
    response_model=FinancialPeriodResponse,
)
async def decide_period_reopen(
    period_id: uuid.UUID,
    payload: PeriodDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> FinancialPeriodResponse:
    await set_tenant_context(db, context.tenant_id)
    period = await FinancialPeriodService.decide_period_reopen(
        db,
        context.tenant_id,
        period_id,
        context.user.id,
        payload.decision,
        remarks=payload.remarks,
    )
    return FinancialPeriodResponse.model_validate(period)


@period_router.get("/approvals", response_model=list[ApprovalRequestResponse])
async def list_financial_approvals(
    subject_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ApprovalRequestResponse]:
    await set_tenant_context(db, context.tenant_id)
    reqs = await BillingApprovalService.list_requests(
        db, context.tenant_id, subject_type=subject_type, status=status_filter
    )
    return [ApprovalRequestResponse.model_validate(r) for r in reqs]


@period_router.get("/retention-policy", response_model=RetentionPolicyConfig)
async def get_retention_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> RetentionPolicyConfig:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialPeriodService.get_retention_policy(db, context.tenant_id)


@period_router.put("/retention-policy", response_model=RetentionPolicyConfig)
async def update_retention_policy(
    payload: RetentionPolicyConfig,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> RetentionPolicyConfig:
    await set_tenant_context(db, context.tenant_id)
    return await FinancialPeriodService.update_retention_policy(
        db, context.tenant_id, context.user.id, payload
    )


@period_router.get("/audit-history")
async def list_financial_audit_history(
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.modules.configuration.models import ConfigurationAuditLog

    await set_tenant_context(db, context.tenant_id)
    stmt = select(ConfigurationAuditLog).where(ConfigurationAuditLog.tenant_id == context.tenant_id)
    if entity_type and entity_type.strip():
        stmt = stmt.where(ConfigurationAuditLog.entity_type == entity_type.strip().upper())
    rows = list(
        (
            await db.scalars(stmt.order_by(ConfigurationAuditLog.created_at.desc()).limit(limit))
        ).all()
    )
    return [
        {
            "id": str(r.id),
            "entity_type": r.entity_type,
            "entity_id": str(r.entity_id) if r.entity_id else None,
            "action": r.action,
            "changed_by_user_id": str(r.changed_by_user_id) if r.changed_by_user_id else None,
            "before_state": r.before_state,
            "after_state": r.after_state,
            "change_reason": r.change_reason,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
