"""FastAPI HTTP Router for Module 9 Part L9.8 — Payments, Verification, Allocations & Gateways."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.payment_schemas import (
    GatewayConfigUpsertRequest,
    GatewayWebhookPayload,
    PaymentAllocateRequest,
    PaymentBounceRequest,
    PaymentCreateRequest,
    PaymentResponse,
    PaymentVerificationPolicyResponse,
    PaymentVerificationPolicyUpsertRequest,
    PaymentVerifyDecisionRequest,
)
from app.modules.billing.payment_service import PaymentService
from app.modules.billing.rate_limits import enforce_billing_rate_limit
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

payment_router = APIRouter(prefix="/billing/payments", tags=["Payments, Allocations & Receipts"])


@payment_router.get("", response_model=list[PaymentResponse])
async def list_payments(
    customer_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[PaymentResponse]:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.list_payments(
        db, context.tenant_id, customer_id=customer_id, status=status_filter
    )


@payment_router.post(
    "",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_payment(
    payload: PaymentCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
    _rl: Any = Depends(enforce_billing_rate_limit("payments")),
) -> PaymentResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.record_payment(db, context.tenant_id, context.user.id, payload)


@payment_router.put(
    "/verification-policy",
    response_model=PaymentVerificationPolicyResponse,
)
async def upsert_verification_policy(
    payload: PaymentVerificationPolicyUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> PaymentVerificationPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await PaymentService.upsert_verification_policy(
        db, context.tenant_id, context.user.id, payload
    )
    return PaymentVerificationPolicyResponse.model_validate(row)


@payment_router.put("/gateway-config")
async def upsert_gateway_config(
    payload: GatewayConfigUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> dict[str, Any]:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.upsert_gateway_config(
        db, context.tenant_id, context.user.id, payload
    )


@payment_router.post("/webhooks/{provider_code}")
async def handle_gateway_webhook(
    provider_code: str,
    request: Request,
    tenant_id: uuid.UUID = Query(...),
    x_webhook_signature: str = Header(..., alias="X-Webhook-Signature"),
    db: AsyncSession = Depends(get_db_session),
    _rl: Any = Depends(enforce_billing_rate_limit("webhooks")),
) -> dict[str, Any]:
    raw_body = await request.body()
    payload = GatewayWebhookPayload.model_validate_json(raw_body)
    await set_tenant_context(db, tenant_id)
    return await PaymentService.process_gateway_webhook(
        db,
        tenant_id=tenant_id,
        provider_code=provider_code,
        raw_body=raw_body,
        provided_signature=x_webhook_signature,
        payload=payload,
    )


@payment_router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(
    payment_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> PaymentResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.get_payment(db, context.tenant_id, payment_id)


@payment_router.post("/{payment_id}/verify", response_model=PaymentResponse)
async def verify_payment(
    payment_id: uuid.UUID,
    payload: PaymentVerifyDecisionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> PaymentResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.verify_payment(
        db,
        context.tenant_id,
        payment_id,
        context.user.id,
        payload.decision,
        reason=payload.reason,
        allocations=payload.allocations,
        auto_allocate_fifo=payload.auto_allocate_fifo,
    )


@payment_router.post("/{payment_id}/allocate", response_model=PaymentResponse)
async def allocate_payment(
    payment_id: uuid.UUID,
    payload: PaymentAllocateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.EDIT.value)
    ),
) -> PaymentResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.allocate_payment(
        db,
        context.tenant_id,
        payment_id,
        context.user.id,
        allocations=payload.allocations,
        auto_allocate_fifo=payload.auto_allocate_fifo,
    )


@payment_router.post("/{payment_id}/bounce", response_model=PaymentResponse)
async def mark_payment_bounced(
    payment_id: uuid.UUID,
    payload: PaymentBounceRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
    ),
) -> PaymentResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PaymentService.mark_bounced(
        db, context.tenant_id, payment_id, context.user.id, payload.reason
    )


@payment_router.get("/{payment_id}/receipt/pdf")
async def download_payment_receipt_pdf(
    payment_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.PAYMENTS.value, PermissionAction.VIEW.value)
    ),
) -> Response:
    from app.core.exceptions import NotFoundError
    from app.modules.billing.document_utils import fetch_or_render_pdf_bytes

    await set_tenant_context(db, context.tenant_id)
    pay = await PaymentService.get_payment(db, context.tenant_id, payment_id)
    if not pay.receipt:
        raise NotFoundError("Payment receipt is available only after payment verification.")
    html_str = await PaymentService.build_receipt_html(
        db,
        context.tenant_id,
        pay,
        receipt_number=pay.receipt.receipt_number,
        receipt_date_iso=pay.receipt.receipt_date.isoformat(),
    )
    pdf_bytes = await fetch_or_render_pdf_bytes(
        tenant_id=context.tenant_id,
        pdf_file_key=pay.receipt.pdf_file_key,
        html_fallback=html_str,
    )
    safe_name = f"{pay.receipt.receipt_number.replace('/', '_')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )
