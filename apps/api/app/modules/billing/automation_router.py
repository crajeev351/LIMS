"""FastAPI Endpoints for Module 9 Part L9.14 — Billing Notification Policy & Automation Sweeps."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.automation_schemas import (
    AutomationPolicyResponse,
    AutomationPolicyUpdateRequest,
    AutomationRunRequest,
    DispatchBillingEventRequest,
    DispatchBillingEventResult,
    GatewayReconciliationSweepResponse,
    MonthlyClosingSummaryResponse,
    OverdueReminderSweepResponse,
    QuotationExpirySweepResponse,
)
from app.modules.billing.automation_service import BillingAutomationService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

automation_router = APIRouter(
    prefix="/billing/automations",
    tags=["Module 9 - Automations & Alerts"],
)


@automation_router.get("/policy", response_model=AutomationPolicyResponse)
async def get_automation_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> AutomationPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    return await BillingAutomationService.get_automation_policy(db, context.tenant_id)


@automation_router.get("/notifications")
async def list_billing_notifications(
    unread_only: bool = False,
    page: int = 1,
    page_size: int = 30,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> Any:
    from app.modules.notifications.escalation_service import NotificationEscalationService

    await set_tenant_context(db, context.tenant_id)
    return await NotificationEscalationService.list_user_notifications(
        db=db,
        tenant_id=context.tenant_id,
        user_id=context.user_id,
        unread_only=unread_only,
        include_all_tenant=True,
        page=page,
        page_size=page_size,
    )


@automation_router.put("/policy", response_model=AutomationPolicyResponse)
async def update_automation_policy(
    payload: AutomationPolicyUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> AutomationPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.update_automation_policy(
        db, context.tenant_id, context.user_id, payload
    )
    await db.commit()
    return res


@automation_router.post("/dispatch-event", response_model=DispatchBillingEventResult)
async def dispatch_billing_event(
    payload: DispatchBillingEventRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> DispatchBillingEventResult:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.dispatch_billing_event(
        db,
        context.tenant_id,
        event_code=payload.event_code,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        customer_id=payload.customer_id,
        recipient_user_ids=payload.recipient_user_ids,
        action_url=payload.action_url,
        context_data=payload.context_data,
        actor_user_id=context.user_id,
    )
    await db.commit()
    return res


@automation_router.post("/run-quotation-expiry", response_model=QuotationExpirySweepResponse)
async def run_quotation_expiry_sweep(
    payload: AutomationRunRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> QuotationExpirySweepResponse:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.run_quotation_expiry_sweep(
        db,
        context.tenant_id,
        clock=payload.clock,
        actor_user_id=context.user_id,
        dry_run=payload.dry_run,
    )
    await db.commit()
    return res


@automation_router.post("/run-overdue-reminders", response_model=OverdueReminderSweepResponse)
async def run_overdue_reminders(
    payload: AutomationRunRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> OverdueReminderSweepResponse:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.run_overdue_ageing_and_reminders(
        db,
        context.tenant_id,
        clock=payload.clock,
        actor_user_id=context.user_id,
        dry_run=payload.dry_run,
    )
    await db.commit()
    return res


@automation_router.post(
    "/run-gateway-reconciliation", response_model=GatewayReconciliationSweepResponse
)
async def run_gateway_reconciliation(
    payload: AutomationRunRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.PAYMENTS.value, PermissionAction.APPROVE.value)
    ),
) -> GatewayReconciliationSweepResponse:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.run_gateway_webhook_reconciliation(
        db,
        context.tenant_id,
        clock=payload.clock,
        actor_user_id=context.user_id,
    )
    await db.commit()
    return res


@automation_router.post(
    "/run-monthly-closing-summary", response_model=MonthlyClosingSummaryResponse
)
async def run_monthly_closing_summary(
    payload: AutomationRunRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> MonthlyClosingSummaryResponse:
    await set_tenant_context(db, context.tenant_id)
    res = await BillingAutomationService.run_monthly_closing_summary(
        db,
        context.tenant_id,
        clock=payload.clock,
        actor_user_id=context.user_id,
    )
    await db.commit()
    return res
