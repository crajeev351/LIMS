"""FastAPI HTTP Routers for Module 9 Part L9.9 — Customer Ledger, Ageing & Collections."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.ledger_schemas import (
    AgeingBucketConfigItem,
    AgeingBucketUpsertRequest,
    CollectionFollowUpCreateRequest,
    CollectionFollowUpResponse,
    CollectionStatusConfigItem,
    CollectionStatusUpsertRequest,
    CustomerAgeingResponse,
    CustomerLedgerStatementResponse,
    LedgerReconciliationReportResponse,
    OpeningBalanceCreateRequest,
    OpeningBalanceDecisionRequest,
    OpeningBalanceResponse,
    ReminderDispatchResponse,
    SendReminderRequest,
    SendStatementEmailRequest,
)
from app.modules.billing.ledger_service import LedgerAndCollectionsService
from app.modules.billing.rate_limits import enforce_billing_rate_limit
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

ledger_router = APIRouter(prefix="/billing/ledger", tags=["Billing Ledger & Collections"])


# ----------------------------------------------------------------------
# Customer Running Ledger & Exports (PDF, XLSX, Email)
# ----------------------------------------------------------------------
@ledger_router.get(
    "/customers/{customer_id}/statement",
    response_model=CustomerLedgerStatementResponse,
)
async def get_customer_ledger_statement(
    customer_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    entry_type: str | None = None,
    source_entity_type: str | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("statements")),
) -> CustomerLedgerStatementResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.get_customer_statement(
        db,
        context.tenant_id,
        customer_id,
        date_from=date_from,
        date_to=date_to,
        entry_type=entry_type,
        source_entity_type=source_entity_type,
    )


@ledger_router.get("/customers/{customer_id}/statement/pdf")
async def download_customer_ledger_statement_pdf(
    customer_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("statements")),
) -> Response:
    await set_tenant_context(db, context.tenant_id)
    pdf_bytes, filename, _ = await LedgerAndCollectionsService.export_statement_pdf(
        db, context.tenant_id, customer_id, date_from=date_from, date_to=date_to
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@ledger_router.get("/customers/{customer_id}/statement/xlsx")
async def download_customer_ledger_statement_xlsx(
    customer_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("statements")),
) -> Response:
    await set_tenant_context(db, context.tenant_id)
    xlsx_bytes, filename = await LedgerAndCollectionsService.export_statement_xlsx(
        db, context.tenant_id, customer_id, date_from=date_from, date_to=date_to
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@ledger_router.post("/customers/{customer_id}/statement/send")
async def send_customer_ledger_statement_email(
    customer_id: uuid.UUID,
    payload: SendStatementEmailRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("statements")),
) -> dict[str, Any]:
    await set_tenant_context(db, context.tenant_id)
    log = await LedgerAndCollectionsService.send_statement_email(
        db,
        context.tenant_id,
        customer_id,
        context.user.id,
        recipient_email=payload.recipient_email,
        date_from=payload.date_from,
        date_to=payload.date_to,
        message=payload.message,
    )
    return {
        "email_log_id": str(log.id),
        "recipient_email": log.recipient_email,
        "status": log.status,
    }


# ----------------------------------------------------------------------
# Controlled Opening Balance Onboarding (Maker-Checker)
# ----------------------------------------------------------------------
@ledger_router.post("/opening-balances", response_model=OpeningBalanceResponse)
async def create_opening_balance(
    payload: OpeningBalanceCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> OpeningBalanceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.create_opening_balance(
        db, context.tenant_id, context.user.id, payload
    )


@ledger_router.get("/opening-balances", response_model=list[OpeningBalanceResponse])
async def list_opening_balances(
    customer_id: uuid.UUID | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[OpeningBalanceResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.list_opening_balances(
        db, context.tenant_id, customer_id=customer_id
    )


@ledger_router.post(
    "/opening-balances/{opening_balance_id}/decide",
    response_model=OpeningBalanceResponse,
)
async def decide_opening_balance(
    opening_balance_id: uuid.UUID,
    payload: OpeningBalanceDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> OpeningBalanceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.decide_opening_balance(
        db,
        context.tenant_id,
        opening_balance_id,
        context.user.id,
        payload.decision,
        payload.reason,
    )


# ----------------------------------------------------------------------
# Configurable Ageing Buckets & Collection Status Master
# ----------------------------------------------------------------------
@ledger_router.get("/ageing-buckets", response_model=list[AgeingBucketConfigItem])
async def list_ageing_buckets(
    active_only: bool = False,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[AgeingBucketConfigItem]:
    await set_tenant_context(db, context.tenant_id)
    rows = await LedgerAndCollectionsService.list_ageing_buckets(
        db, context.tenant_id, active_only=active_only
    )
    return [AgeingBucketConfigItem.model_validate(r) for r in rows]


@ledger_router.put("/ageing-buckets", response_model=AgeingBucketConfigItem)
async def upsert_ageing_bucket(
    payload: AgeingBucketUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> AgeingBucketConfigItem:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.upsert_ageing_bucket(
        db, context.tenant_id, context.user.id, payload
    )


@ledger_router.get("/collection-statuses", response_model=list[CollectionStatusConfigItem])
async def list_collection_statuses(
    active_only: bool = False,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[CollectionStatusConfigItem]:
    await set_tenant_context(db, context.tenant_id)
    rows = await LedgerAndCollectionsService.list_collection_statuses(
        db, context.tenant_id, active_only=active_only
    )
    return [CollectionStatusConfigItem.model_validate(r) for r in rows]


@ledger_router.put("/collection-statuses", response_model=CollectionStatusConfigItem)
async def upsert_collection_status(
    payload: CollectionStatusUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> CollectionStatusConfigItem:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.upsert_collection_status(
        db, context.tenant_id, context.user.id, payload
    )


# ----------------------------------------------------------------------
# Overdue Ageing Breakdown, Collection Follow-Ups, Reminders & Reconciliation
# ----------------------------------------------------------------------
@ledger_router.get(
    "/customers/{customer_id}/ageing",
    response_model=CustomerAgeingResponse,
)
async def get_customer_ageing(
    customer_id: uuid.UUID,
    as_of_date: date | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> CustomerAgeingResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.get_customer_ageing(
        db, context.tenant_id, customer_id, as_of_date=as_of_date
    )


@ledger_router.post("/collection-notes", response_model=CollectionFollowUpResponse)
async def create_collection_note(
    payload: CollectionFollowUpCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> CollectionFollowUpResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.add_collection_note(
        db, context.tenant_id, context.user.id, payload
    )


@ledger_router.get(
    "/customers/{customer_id}/collection-notes",
    response_model=list[CollectionFollowUpResponse],
)
async def list_collection_notes(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[CollectionFollowUpResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.list_collection_notes(
        db, context.tenant_id, customer_id
    )


@ledger_router.post(
    "/customers/{customer_id}/send-reminder",
    response_model=ReminderDispatchResponse,
)
async def send_overdue_reminder(
    customer_id: uuid.UUID,
    payload: SendReminderRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> ReminderDispatchResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.send_overdue_reminder(
        db,
        context.tenant_id,
        customer_id,
        context.user.id,
        recipient_email=payload.recipient_email,
        invoice_ids=payload.invoice_ids,
        message=payload.message,
    )


@ledger_router.get("/reconciliation", response_model=LedgerReconciliationReportResponse)
async def reconcile_ledger(
    customer_id: uuid.UUID | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> LedgerReconciliationReportResponse:
    await set_tenant_context(db, context.tenant_id)
    return await LedgerAndCollectionsService.reconcile_customer_ledger(
        db, context.tenant_id, customer_id=customer_id
    )
