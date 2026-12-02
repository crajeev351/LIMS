"""FastAPI HTTP Routers for Module 9 Part L9.4 — Credit Policy & Customer Billing Tabs."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.credit_schemas import (
    CreditPolicyResponse,
    CreditPolicyUpdateRequest,
    CustomerCreditSettingsUpdateRequest,
    CustomerCreditSummaryResponse,
    CustomerInvoiceTabItem,
    CustomerLedgerTabItem,
    CustomerPaymentTabItem,
)
from app.modules.billing.credit_service import CreditControlService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

credit_router = APIRouter(prefix="/billing/credit", tags=["Billing Credit Control"])
customer_billing_router = APIRouter(prefix="/customers", tags=["Customer Profile Billing Tabs"])


@credit_router.get("/policy", response_model=CreditPolicyResponse)
async def get_credit_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> CreditPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    policy = await CreditControlService.get_credit_policy(db, context.tenant_id)
    return CreditPolicyResponse.model_validate(policy)


@credit_router.put("/policy", response_model=CreditPolicyResponse)
async def update_credit_policy(
    payload: CreditPolicyUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> CreditPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    policy = await CreditControlService.update_credit_policy(
        db, context.tenant_id, context.user.id, payload
    )
    return CreditPolicyResponse.model_validate(policy)


@credit_router.get(
    "/customers/{customer_id}/summary",
    response_model=CustomerCreditSummaryResponse,
)
async def get_customer_credit_summary(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> CustomerCreditSummaryResponse:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.get_customer_credit_summary(
        db, context.tenant_id, customer_id
    )


@credit_router.patch(
    "/customers/{customer_id}/settings",
    response_model=CustomerCreditSummaryResponse,
)
async def update_customer_credit_settings(
    customer_id: uuid.UUID,
    payload: CustomerCreditSettingsUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> CustomerCreditSummaryResponse:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.update_customer_credit_settings(
        db, context.tenant_id, context.user.id, customer_id, payload
    )


@customer_billing_router.get(
    "/{customer_id}/credit-summary",
    response_model=CustomerCreditSummaryResponse,
)
async def customer_tab_credit_summary(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerCreditSummaryResponse:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.get_customer_credit_summary(
        db, context.tenant_id, customer_id
    )


@customer_billing_router.get(
    "/{customer_id}/invoices",
    response_model=list[CustomerInvoiceTabItem],
)
async def customer_tab_invoices(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerInvoiceTabItem]:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.list_customer_invoices(db, context.tenant_id, customer_id)


@customer_billing_router.get(
    "/{customer_id}/payments",
    response_model=list[CustomerPaymentTabItem],
)
async def customer_tab_payments(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerPaymentTabItem]:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.list_customer_payments(db, context.tenant_id, customer_id)


@customer_billing_router.get(
    "/{customer_id}/ledger",
    response_model=list[CustomerLedgerTabItem],
)
async def customer_tab_ledger(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerLedgerTabItem]:
    await set_tenant_context(db, context.tenant_id)
    return await CreditControlService.list_customer_ledger_preview(
        db, context.tenant_id, customer_id
    )
