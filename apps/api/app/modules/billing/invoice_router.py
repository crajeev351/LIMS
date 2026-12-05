"""FastAPI HTTP Router for Module 9 Part L9.7 — GST Tax Invoices."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.invoice_schemas import (
    InvoiceCancelRequest,
    InvoiceCreateDraftRequest,
    InvoiceDraftUpdateRequest,
    InvoiceIssueRequest,
    InvoiceResponse,
    InvoiceSendRequest,
)
from app.modules.billing.invoice_service import InvoiceService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

invoice_router = APIRouter(prefix="/billing/invoices", tags=["GST Tax Invoices"])


@invoice_router.get("", response_model=list[InvoiceResponse])
async def list_invoices(
    customer_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    derived_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[InvoiceResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.list_invoices(
        db,
        context.tenant_id,
        customer_id=customer_id,
        status=status_filter,
        derived_status=derived_status,
        search=search,
    )


@invoice_router.post(
    "/auto-assemble",
    response_model=list[InvoiceResponse],
    status_code=status.HTTP_201_CREATED,
)
async def auto_assemble_pending_invoices(
    customer_id: uuid.UUID | None = Query(default=None),
    inward_entry_id: uuid.UUID | None = Query(default=None),
    auto_issue: bool = Query(default=False),
    gst_applicable: bool = Query(default=True),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> list[InvoiceResponse]:
    """Batch auto-generate Draft (and optionally Issue) Tax Invoices for all unbilled eligible tests."""
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.auto_assemble_pending_invoices(
        db,
        context.tenant_id,
        context.user.id,
        customer_id=customer_id,
        inward_entry_id=inward_entry_id,
        auto_issue=auto_issue,
        gst_applicable=gst_applicable,
    )


@invoice_router.post(
    "",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_draft_invoice(
    payload: InvoiceCreateDraftRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.create_draft_invoice(
        db, context.tenant_id, context.user.id, payload
    )


@invoice_router.get("/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(
    invoice_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.get_invoice(db, context.tenant_id, invoice_id)


@invoice_router.patch("/{invoice_id}", response_model=InvoiceResponse)
async def update_draft_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceDraftUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.update_draft_invoice(
        db, context.tenant_id, invoice_id, context.user.id, payload
    )


@invoice_router.delete("/{invoice_id}")
async def delete_draft_invoice(
    invoice_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.delete_draft_invoice(db, context.tenant_id, invoice_id)


@invoice_router.post("/{invoice_id}/issue", response_model=InvoiceResponse)
async def issue_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceIssueRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.issue_invoice(
        db,
        context.tenant_id,
        invoice_id,
        context.user.id,
        invoice_date=payload.invoice_date,
        idempotency_key=payload.idempotency_key,
        section_id=payload.section_id,
        generate_e_invoice=payload.generate_e_invoice,
    )


@invoice_router.post("/{invoice_id}/cancel", response_model=InvoiceResponse)
async def cancel_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceCancelRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.cancel_invoice(
        db, context.tenant_id, invoice_id, context.user.id, payload.reason
    )


@invoice_router.post("/{invoice_id}/send", response_model=InvoiceResponse)
async def send_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceSendRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> InvoiceResponse:
    await set_tenant_context(db, context.tenant_id)
    return await InvoiceService.send_invoice(
        db,
        context.tenant_id,
        invoice_id,
        context.user.id,
        payload.recipient_email,
        payload.message,
    )


@invoice_router.get("/{invoice_id}/pdf")
async def download_invoice_pdf(
    invoice_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> Response:
    from app.modules.billing.document_utils import fetch_or_render_pdf_bytes

    await set_tenant_context(db, context.tenant_id)
    inv = await InvoiceService.get_invoice(db, context.tenant_id, invoice_id)
    doc_no = inv.invoice_number or inv.draft_reference
    html_str = await InvoiceService.build_invoice_html(db, context.tenant_id, inv)
    pdf_bytes = await fetch_or_render_pdf_bytes(
        tenant_id=context.tenant_id,
        pdf_file_key=inv.pdf_file_key,
        html_fallback=html_str,
    )
    safe_name = f"{doc_no.replace('/', '_')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )
