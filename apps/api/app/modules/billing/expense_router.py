"""FastAPI HTTP Routers for Module 9 Part L9.11 — Operational Expenses & Vendors."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.expense_schemas import (
    ExpenseApprovalPolicyItem,
    ExpenseApprovalPolicyUpsertRequest,
    ExpenseCategoryItem,
    ExpenseCategoryUpsertRequest,
    ExpenseCreateRequest,
    ExpenseDecisionRequest,
    ExpenseResponse,
    ExpenseSummaryResponse,
    VendorCreateRequest,
    VendorResponse,
    VendorUpdateRequest,
)
from app.modules.billing.expense_service import ExpenseAndVendorService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

expense_router = APIRouter(prefix="/billing/expenses", tags=["Operational Expenses & Vendors"])


# ----------------------------------------------------------------------
# Expense Categories & Approval Policies
# ----------------------------------------------------------------------
@expense_router.get("/categories", response_model=list[ExpenseCategoryItem])
async def list_expense_categories(
    active_only: bool = False,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ExpenseCategoryItem]:
    await set_tenant_context(db, context.tenant_id)
    rows = await ExpenseAndVendorService.list_categories(
        db, context.tenant_id, active_only=active_only
    )
    return [ExpenseCategoryItem.model_validate(r) for r in rows]


@expense_router.put("/categories", response_model=ExpenseCategoryItem)
async def upsert_expense_category(
    payload: ExpenseCategoryUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> ExpenseCategoryItem:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.upsert_category(
        db, context.tenant_id, context.user.id, payload
    )


@expense_router.get("/approval-policies", response_model=list[ExpenseApprovalPolicyItem])
async def list_expense_approval_policies(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ExpenseApprovalPolicyItem]:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.list_approval_policies(db, context.tenant_id)


@expense_router.put("/approval-policies", response_model=ExpenseApprovalPolicyItem)
async def upsert_expense_approval_policy(
    payload: ExpenseApprovalPolicyUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> ExpenseApprovalPolicyItem:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.upsert_approval_policy(
        db, context.tenant_id, context.user.id, payload
    )


# ----------------------------------------------------------------------
# Vendors
# ----------------------------------------------------------------------
@expense_router.get("/vendors", response_model=list[VendorResponse])
async def list_vendors(
    active_only: bool = False,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[VendorResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.list_vendors(
        db, context.tenant_id, active_only=active_only
    )


@expense_router.post("/vendors", response_model=VendorResponse, status_code=status.HTTP_201_CREATED)
async def create_vendor(
    payload: VendorCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> VendorResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.create_vendor(
        db, context.tenant_id, context.user.id, payload
    )


@expense_router.patch("/vendors/{vendor_id}", response_model=VendorResponse)
async def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> VendorResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.update_vendor(
        db, context.tenant_id, vendor_id, context.user.id, payload
    )


# ----------------------------------------------------------------------
# Expenses & Summary
# ----------------------------------------------------------------------
@expense_router.get("", response_model=list[ExpenseResponse])
async def list_expenses(
    expense_category_id: uuid.UUID | None = None,
    vendor_id: uuid.UUID | None = None,
    instrument_id: uuid.UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ExpenseResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.list_expenses(
        db,
        context.tenant_id,
        expense_category_id=expense_category_id,
        vendor_id=vendor_id,
        instrument_id=instrument_id,
        status_filter=status_filter,
    )


@expense_router.get("/summary", response_model=ExpenseSummaryResponse)
async def get_expense_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> ExpenseSummaryResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.get_expense_summary(
        db, context.tenant_id, date_from=date_from, date_to=date_to
    )


@expense_router.post("", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
async def create_expense(
    payload: ExpenseCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> ExpenseResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.create_expense(
        db, context.tenant_id, context.user.id, payload
    )


@expense_router.post("/{expense_id}/submit", response_model=ExpenseResponse)
async def submit_expense(
    expense_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> ExpenseResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.submit_expense(
        db, context.tenant_id, expense_id, context.user.id
    )


@expense_router.post("/{expense_id}/decide", response_model=ExpenseResponse)
async def decide_expense(
    expense_id: uuid.UUID,
    payload: ExpenseDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> ExpenseResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ExpenseAndVendorService.decide_expense(
        db,
        context.tenant_id,
        expense_id,
        context.user.id,
        payload.decision,
        payload.reason,
    )


@expense_router.delete("/{expense_id}")
async def delete_draft_expense(
    expense_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    from sqlalchemy import select

    from app.core.exceptions import ForbiddenError, NotFoundError
    from app.modules.billing.models_ledger import Expense

    await set_tenant_context(db, context.tenant_id)
    exp = await db.scalar(
        select(Expense).where(Expense.tenant_id == context.tenant_id, Expense.id == expense_id)
    )
    if not exp:
        raise NotFoundError(f"Expense '{expense_id}' was not found.")
    if exp.status != "DRAFT":
        raise ForbiddenError("Only DRAFT expenses may be deleted.")
    await db.delete(exp)
    await db.flush()
    return {"deleted_id": str(expense_id)}
