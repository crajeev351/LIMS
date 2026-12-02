"""FastAPI HTTP Routers for Module 9 Part L9.6 — Quotations, Proformas, Bank Accounts & Labels."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.quote_proforma_schemas import (
    BankAccountCreateRequest,
    BankAccountResponse,
    ConversionResultResponse,
    DocumentLabelUpdateRequest,
    DocumentSendRequest,
    DocumentTransitionRequest,
    ProformaConvertToInvoiceRequest,
    ProformaCreateRequest,
    ProformaResponse,
    QuotationConvertRequest,
    QuotationCreateRequest,
    QuotationDiscountDecisionRequest,
    QuotationResponse,
)
from app.modules.billing.quote_proforma_service import (
    ProformaInvoiceService,
    QuotationService,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

quote_proforma_router = APIRouter(prefix="/billing", tags=["Quotations & Proforma Invoices"])


# ----------------------------------------------------------------------
# Quotations
# ----------------------------------------------------------------------


@quote_proforma_router.get("/quotations", response_model=list[QuotationResponse])
async def list_quotations(
    customer_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[QuotationResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await QuotationService.list_quotations(
        db, context.tenant_id, customer_id=customer_id, status=status_filter
    )
    return [QuotationResponse.model_validate(r) for r in rows]


@quote_proforma_router.post(
    "/quotations",
    response_model=QuotationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_quotation(
    payload: QuotationCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote, req_disc = await QuotationService.create_quotation(
        db, context.tenant_id, context.user.id, payload
    )
    resp = QuotationResponse.model_validate(quote)
    resp.requires_discount_approval = req_disc
    return resp


@quote_proforma_router.get("/quotations/{quotation_id}", response_model=QuotationResponse)
async def get_quotation(
    quotation_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote = await QuotationService.get_quotation(db, context.tenant_id, quotation_id)
    return QuotationResponse.model_validate(quote)


@quote_proforma_router.post(
    "/quotations/{quotation_id}/transition",
    response_model=QuotationResponse,
)
async def transition_quotation(
    quotation_id: uuid.UUID,
    payload: DocumentTransitionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote = await QuotationService.transition_quotation(
        db, context.tenant_id, quotation_id, context.user.id, payload.target_state, payload.reason
    )
    return QuotationResponse.model_validate(quote)


@quote_proforma_router.post(
    "/quotations/{quotation_id}/discount-approval",
    response_model=QuotationResponse,
)
async def decide_quotation_discount(
    quotation_id: uuid.UUID,
    payload: QuotationDiscountDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote = await QuotationService.decide_discount_approval(
        db,
        context.tenant_id,
        quotation_id,
        context.user.id,
        payload.decision,
        remarks=payload.remarks,
    )
    return QuotationResponse.model_validate(quote)


@quote_proforma_router.post(
    "/quotations/{quotation_id}/pdf",
    response_model=QuotationResponse,
)
async def generate_quotation_pdf(
    quotation_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote = await QuotationService.generate_quotation_pdf(db, context.tenant_id, quotation_id)
    return QuotationResponse.model_validate(quote)


@quote_proforma_router.post(
    "/quotations/{quotation_id}/send",
    response_model=QuotationResponse,
)
async def send_quotation(
    quotation_id: uuid.UUID,
    payload: DocumentSendRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> QuotationResponse:
    await set_tenant_context(db, context.tenant_id)
    quote = await QuotationService.send_quotation(
        db,
        context.tenant_id,
        quotation_id,
        context.user.id,
        payload.recipient_email,
        payload.message,
    )
    return QuotationResponse.model_validate(quote)


@quote_proforma_router.post(
    "/quotations/{quotation_id}/convert",
    response_model=ConversionResultResponse,
)
async def convert_quotation(
    quotation_id: uuid.UUID,
    payload: QuotationConvertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> ConversionResultResponse:
    await set_tenant_context(db, context.tenant_id)
    return await QuotationService.convert_quotation(
        db, context.tenant_id, quotation_id, context.user.id, payload
    )


@quote_proforma_router.post("/quotations/expire-overdue")
async def expire_overdue_quotations(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, int]:
    await set_tenant_context(db, context.tenant_id)
    count = await QuotationService.expire_overdue_quotations(db, context.tenant_id)
    return {"expired_count": count}


# ----------------------------------------------------------------------
# Proforma Invoices
# ----------------------------------------------------------------------


@quote_proforma_router.get("/proformas", response_model=list[ProformaResponse])
async def list_proformas(
    customer_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ProformaResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await ProformaInvoiceService.list_proformas(
        db, context.tenant_id, customer_id=customer_id, status=status_filter
    )
    return [ProformaResponse.model_validate(r) for r in rows]


@quote_proforma_router.post(
    "/proformas",
    response_model=ProformaResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_proforma(
    payload: ProformaCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> ProformaResponse:
    await set_tenant_context(db, context.tenant_id)
    pi = await ProformaInvoiceService.create_proforma(
        db, context.tenant_id, context.user.id, payload
    )
    return ProformaResponse.model_validate(pi)


@quote_proforma_router.post(
    "/proformas/{proforma_id}/transition",
    response_model=ProformaResponse,
)
async def transition_proforma(
    proforma_id: uuid.UUID,
    payload: DocumentTransitionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> ProformaResponse:
    await set_tenant_context(db, context.tenant_id)
    pi = await ProformaInvoiceService.transition_proforma(
        db, context.tenant_id, proforma_id, context.user.id, payload.target_state, payload.reason
    )
    return ProformaResponse.model_validate(pi)


@quote_proforma_router.post(
    "/proformas/{proforma_id}/pdf",
    response_model=ProformaResponse,
)
async def generate_proforma_pdf(
    proforma_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> ProformaResponse:
    await set_tenant_context(db, context.tenant_id)
    pi = await ProformaInvoiceService.generate_proforma_pdf(db, context.tenant_id, proforma_id)
    return ProformaResponse.model_validate(pi)


@quote_proforma_router.post(
    "/proformas/{proforma_id}/convert-to-invoice",
    response_model=ConversionResultResponse,
)
async def convert_proforma_to_invoice(
    proforma_id: uuid.UUID,
    payload: ProformaConvertToInvoiceRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> ConversionResultResponse:
    await set_tenant_context(db, context.tenant_id)
    return await ProformaInvoiceService.convert_to_invoice_draft(
        db, context.tenant_id, proforma_id, context.user.id, payload
    )


# ----------------------------------------------------------------------
# Bank Accounts & Protected Document Labels
# ----------------------------------------------------------------------


@quote_proforma_router.post(
    "/bank-accounts",
    response_model=BankAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_bank_account(
    payload: BankAccountCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> BankAccountResponse:
    await set_tenant_context(db, context.tenant_id)
    acct = await ProformaInvoiceService.create_bank_account(
        db, context.tenant_id, context.user.id, payload
    )
    return BankAccountResponse.model_validate(acct)


@quote_proforma_router.put("/document-labels/{code}")
async def update_document_label(
    code: str,
    payload: DocumentLabelUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> dict[str, Any]:
    await set_tenant_context(db, context.tenant_id)
    lbl = await ProformaInvoiceService.update_document_label(
        db, context.tenant_id, context.user.id, code, payload
    )
    return {
        "id": str(lbl.id),
        "code": lbl.code,
        "label_text": lbl.label_text,
        "is_protected_mandatory": lbl.is_protected_mandatory,
        "is_active": lbl.is_active,
    }
