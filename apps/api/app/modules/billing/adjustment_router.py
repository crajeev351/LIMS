"""FastAPI HTTP Routers for Module 9 Part L9.10 — Credit Notes, Debit Notes & Refunds."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.core.exceptions import ForbiddenError, NotFoundError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.adjustment_schemas import (
    CreditDebitNoteCreateRequest,
    CreditNoteResponse,
    DebitNoteResponse,
    NoteDecisionRequest,
    RefundCreateRequest,
    RefundDecisionRequest,
    RefundProcessRequest,
    RefundResponse,
)
from app.modules.billing.adjustment_service import AdjustmentAndRefundService
from app.modules.billing.models_ledger import (
    CreditNote,
    CreditNoteItem,
    DebitNote,
    DebitNoteItem,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

adjustment_router = APIRouter(prefix="/billing", tags=["Credit Notes, Debit Notes & Refunds"])


# ----------------------------------------------------------------------
# Credit Notes
# ----------------------------------------------------------------------
@adjustment_router.get("/credit-notes", response_model=list[CreditNoteResponse])
async def list_credit_notes(
    customer_id: uuid.UUID | None = None,
    original_invoice_id: uuid.UUID | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[CreditNoteResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.list_credit_notes(
        db,
        context.tenant_id,
        customer_id=customer_id,
        original_invoice_id=original_invoice_id,
    )


@adjustment_router.post(
    "/credit-notes",
    response_model=CreditNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_credit_note(
    payload: CreditDebitNoteCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> CreditNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.create_credit_note(
        db, context.tenant_id, context.user.id, payload
    )


@adjustment_router.get("/credit-notes/{credit_note_id}", response_model=CreditNoteResponse)
async def get_credit_note(
    credit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> CreditNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.get_credit_note(db, context.tenant_id, credit_note_id)


@adjustment_router.post(
    "/credit-notes/{credit_note_id}/submit",
    response_model=CreditNoteResponse,
)
async def submit_credit_note(
    credit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> CreditNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.submit_credit_note(
        db, context.tenant_id, credit_note_id, context.user.id
    )


@adjustment_router.post(
    "/credit-notes/{credit_note_id}/decide",
    response_model=CreditNoteResponse,
)
async def decide_credit_note(
    credit_note_id: uuid.UUID,
    payload: NoteDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> CreditNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.decide_credit_note(
        db,
        context.tenant_id,
        credit_note_id,
        context.user.id,
        payload.decision,
        payload.reason,
    )


@adjustment_router.get("/credit-notes/{credit_note_id}/pdf")
async def download_credit_note_pdf(
    credit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> Response:
    await set_tenant_context(db, context.tenant_id)
    pdf_bytes, filename = await AdjustmentAndRefundService.download_credit_note_pdf(
        db, context.tenant_id, credit_note_id
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@adjustment_router.delete("/credit-notes/{credit_note_id}")
async def delete_credit_note(
    credit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    await set_tenant_context(db, context.tenant_id)
    note = await db.scalar(
        select(CreditNote).where(
            CreditNote.tenant_id == context.tenant_id,
            CreditNote.id == credit_note_id,
        )
    )
    if not note:
        raise NotFoundError(f"Credit note '{credit_note_id}' was not found.")
    if note.is_locked or note.status != "DRAFT":
        raise ForbiddenError("Only DRAFT unlocked credit notes may be deleted.")
    items = list(
        (
            await db.scalars(select(CreditNoteItem).where(CreditNoteItem.credit_note_id == note.id))
        ).all()
    )
    for it in items:
        await db.delete(it)
    await db.delete(note)
    await db.flush()
    return {"deleted_id": str(credit_note_id)}


# ----------------------------------------------------------------------
# Debit Notes
# ----------------------------------------------------------------------
@adjustment_router.get("/debit-notes", response_model=list[DebitNoteResponse])
async def list_debit_notes(
    customer_id: uuid.UUID | None = None,
    original_invoice_id: uuid.UUID | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[DebitNoteResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.list_debit_notes(
        db,
        context.tenant_id,
        customer_id=customer_id,
        original_invoice_id=original_invoice_id,
    )


@adjustment_router.post(
    "/debit-notes",
    response_model=DebitNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_debit_note(
    payload: CreditDebitNoteCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> DebitNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.create_debit_note(
        db, context.tenant_id, context.user.id, payload
    )


@adjustment_router.get("/debit-notes/{debit_note_id}", response_model=DebitNoteResponse)
async def get_debit_note(
    debit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> DebitNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.get_debit_note(db, context.tenant_id, debit_note_id)


@adjustment_router.post(
    "/debit-notes/{debit_note_id}/submit",
    response_model=DebitNoteResponse,
)
async def submit_debit_note(
    debit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> DebitNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.submit_debit_note(
        db, context.tenant_id, debit_note_id, context.user.id
    )


@adjustment_router.post(
    "/debit-notes/{debit_note_id}/decide",
    response_model=DebitNoteResponse,
)
async def decide_debit_note(
    debit_note_id: uuid.UUID,
    payload: NoteDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> DebitNoteResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.decide_debit_note(
        db,
        context.tenant_id,
        debit_note_id,
        context.user.id,
        payload.decision,
        payload.reason,
    )


@adjustment_router.get("/debit-notes/{debit_note_id}/pdf")
async def download_debit_note_pdf(
    debit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> Response:
    await set_tenant_context(db, context.tenant_id)
    pdf_bytes, filename = await AdjustmentAndRefundService.download_debit_note_pdf(
        db, context.tenant_id, debit_note_id
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@adjustment_router.delete("/debit-notes/{debit_note_id}")
async def delete_debit_note(
    debit_note_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    await set_tenant_context(db, context.tenant_id)
    note = await db.scalar(
        select(DebitNote).where(
            DebitNote.tenant_id == context.tenant_id,
            DebitNote.id == debit_note_id,
        )
    )
    if not note:
        raise NotFoundError(f"Debit note '{debit_note_id}' was not found.")
    if note.is_locked or note.status != "DRAFT":
        raise ForbiddenError("Only DRAFT unlocked debit notes may be deleted.")
    items = list(
        (
            await db.scalars(select(DebitNoteItem).where(DebitNoteItem.debit_note_id == note.id))
        ).all()
    )
    for it in items:
        await db.delete(it)
    await db.delete(note)
    await db.flush()
    return {"deleted_id": str(debit_note_id)}


# ----------------------------------------------------------------------
# Refunds
# ----------------------------------------------------------------------
@adjustment_router.get("/refunds", response_model=list[RefundResponse])
async def list_refunds(
    customer_id: uuid.UUID | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[RefundResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.list_refunds(
        db, context.tenant_id, customer_id=customer_id
    )


@adjustment_router.post(
    "/refunds",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_refund(
    payload: RefundCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> RefundResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.create_refund(
        db, context.tenant_id, context.user.id, payload
    )


@adjustment_router.post("/refunds/{refund_id}/decide", response_model=RefundResponse)
async def decide_refund(
    refund_id: uuid.UUID,
    payload: RefundDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> RefundResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.decide_refund(
        db,
        context.tenant_id,
        refund_id,
        context.user.id,
        payload.decision,
        reason=payload.reason,
        auto_process=payload.auto_process,
    )


@adjustment_router.post("/refunds/{refund_id}/process", response_model=RefundResponse)
async def process_refund(
    refund_id: uuid.UUID,
    payload: RefundProcessRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> RefundResponse:
    await set_tenant_context(db, context.tenant_id)
    return await AdjustmentAndRefundService.process_refund(
        db,
        context.tenant_id,
        refund_id,
        context.user.id,
        supporting_attachment_key=payload.supporting_attachment_key,
        remarks=payload.remarks,
    )
