"""FastAPI HTTP Routers for Lab Admin Customer Portal Provisioning & External Customer Portal."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_lab_admin
from app.modules.customers.portal_schemas import (
    AcceptCustomerInviteRequest,
    CustomerPortalAccessStateResponse,
    CustomerPortalInviteRequest,
    CustomerPortalInviteResponse,
    CustomerPortalLoginRequest,
    CustomerPortalLogoutRequest,
    CustomerPortalOverviewResponse,
    CustomerPortalRefreshRequest,
    CustomerPortalStatusUpdateRequest,
    CustomerPortalUserIdentity,
    CustomerTokenResponse,
    InspectCustomerInviteResponse,
)
from app.modules.customers.portal_service import (
    CustomerAuthenticatedContext,
    CustomerPortalService,
    get_current_customer_context,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

customer_portal_admin_router = APIRouter(
    prefix="/lab/customers",
    tags=["Laboratory Customer Portal Management"],
)

customer_portal_public_router = APIRouter(
    prefix="/customer-portal",
    tags=["External Customer Portal"],
)


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# =========================================================================
# 1. Lab Admin Endpoints: Send Login Request / Manage Customer Access
# =========================================================================
@customer_portal_admin_router.get(
    "/{customer_id}/portal-access",
    response_model=CustomerPortalAccessStateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Portal Access Status & Invites",
)
async def get_customer_portal_access(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(require_lab_admin),
) -> CustomerPortalAccessStateResponse:
    """Returns portal account status, invite history, and suggested email for a customer."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerPortalService.get_customer_portal_access(
        db=db,
        tenant_id=context.tenant_id,
        customer_id=customer_id,
    )


@customer_portal_admin_router.post(
    "/{customer_id}/portal-access/invite",
    response_model=CustomerPortalInviteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send Customer Portal Login Invitation Link",
)
async def send_customer_portal_invite(
    customer_id: uuid.UUID,
    payload: CustomerPortalInviteRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(require_lab_admin),
) -> CustomerPortalInviteResponse:
    """Generates a single-use cryptographic link so the customer sets their own password."""
    svc = CustomerPortalService()
    return await svc.send_customer_portal_invite(
        db=db,
        tenant_id=context.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        customer_id=customer_id,
        actor_user_id=context.user_id,
        payload=payload,
        client_ip=_get_client_ip(request),
    )


@customer_portal_admin_router.post(
    "/{customer_id}/portal-access/suspend",
    response_model=CustomerPortalAccessStateResponse,
    status_code=status.HTTP_200_OK,
    summary="Suspend Customer Portal Access",
)
async def suspend_customer_portal_access(
    customer_id: uuid.UUID,
    request: Request,
    payload: CustomerPortalStatusUpdateRequest | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(require_lab_admin),
) -> CustomerPortalAccessStateResponse:
    return await CustomerPortalService.update_portal_status(
        db=db,
        tenant_id=context.tenant_id,
        customer_id=customer_id,
        actor_user_id=context.user_id,
        target_status="SUSPENDED",
        reason=payload.reason if payload else None,
        client_ip=_get_client_ip(request),
    )


@customer_portal_admin_router.post(
    "/{customer_id}/portal-access/reactivate",
    response_model=CustomerPortalAccessStateResponse,
    status_code=status.HTTP_200_OK,
    summary="Reactivate Customer Portal Access",
)
async def reactivate_customer_portal_access(
    customer_id: uuid.UUID,
    request: Request,
    payload: CustomerPortalStatusUpdateRequest | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(require_lab_admin),
) -> CustomerPortalAccessStateResponse:
    return await CustomerPortalService.update_portal_status(
        db=db,
        tenant_id=context.tenant_id,
        customer_id=customer_id,
        actor_user_id=context.user_id,
        target_status="ACTIVE",
        reason=payload.reason if payload else None,
        client_ip=_get_client_ip(request),
    )


@customer_portal_admin_router.post(
    "/{customer_id}/portal-access/revoke",
    response_model=CustomerPortalAccessStateResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Customer Portal Access & Links",
)
async def revoke_customer_portal_access(
    customer_id: uuid.UUID,
    request: Request,
    payload: CustomerPortalStatusUpdateRequest | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(require_lab_admin),
) -> CustomerPortalAccessStateResponse:
    return await CustomerPortalService.update_portal_status(
        db=db,
        tenant_id=context.tenant_id,
        customer_id=customer_id,
        actor_user_id=context.user_id,
        target_status="REVOKED",
        reason=payload.reason if payload else None,
        client_ip=_get_client_ip(request),
    )


# =========================================================================
# 2. Public Activation & Customer Portal Auth Endpoints
# =========================================================================
@customer_portal_public_router.get(
    "/invitations/inspect",
    response_model=InspectCustomerInviteResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect Customer Portal Setup Token",
)
async def inspect_customer_invitation(
    token: str,
    db: AsyncSession = Depends(get_db_session),
) -> InspectCustomerInviteResponse:
    """Validates single-use onboarding link and returns customer/lab context."""
    return await CustomerPortalService.inspect_invitation(db=db, token=token)


@customer_portal_public_router.post(
    "/invitations/accept",
    response_model=CustomerTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Create Password & Activate Customer Login",
)
async def accept_customer_invitation(
    payload: AcceptCustomerInviteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> CustomerTokenResponse:
    """Redeems setup token, sets customer-chosen Argon2id password, and signs in."""
    svc = CustomerPortalService()
    return await svc.accept_invitation(
        db=db,
        payload=payload,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@customer_portal_public_router.post(
    "/auth/login",
    response_model=CustomerTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Customer Portal Login",
)
async def login_customer_portal(
    payload: CustomerPortalLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> CustomerTokenResponse:
    svc = CustomerPortalService()
    return await svc.login(
        db=db,
        email=payload.email,
        password=payload.password,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@customer_portal_public_router.post(
    "/auth/refresh",
    response_model=CustomerTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate Customer Portal Refresh Token",
)
async def refresh_customer_portal_token(
    payload: CustomerPortalRefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> CustomerTokenResponse:
    svc = CustomerPortalService()
    return await svc.refresh_token(
        db=db,
        refresh_token=payload.refresh_token,
        client_ip=_get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@customer_portal_public_router.post(
    "/auth/logout",
    status_code=status.HTTP_200_OK,
    summary="Logout Customer Portal Session",
)
async def logout_customer_portal(
    payload: CustomerPortalLogoutRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await CustomerPortalService.logout(
        db=db,
        refresh_token=payload.refresh_token if payload else None,
    )
    return {"status": "LOGGED_OUT"}


# =========================================================================
# 3. Authenticated Customer Portal Workspace Endpoints (AUDIENCE_CUSTOMER)
# =========================================================================
@customer_portal_public_router.get(
    "/me",
    response_model=CustomerPortalUserIdentity,
    status_code=status.HTTP_200_OK,
    summary="Get Authenticated Customer Profile",
)
async def get_customer_me(
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
) -> CustomerPortalUserIdentity:
    return CustomerPortalService._build_user_identity(
        ctx.account,
        ctx.customer,
        ctx.laboratory,
    )


@customer_portal_public_router.get(
    "/overview",
    response_model=CustomerPortalOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Portal Consignment & Sample Tracker",
)
async def get_customer_overview(
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerPortalOverviewResponse:
    """Returns real-time consignments, samples, and test tracking scoped to the customer."""
    return await CustomerPortalService.get_customer_overview(db=db, ctx=ctx)


@customer_portal_public_router.get(
    "/invoices",
    status_code=status.HTTP_200_OK,
    summary="List Customer GST Tax Invoices",
)
async def list_customer_invoices(
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List issued/locked GST Tax Invoices strictly scoped to the authenticated customer."""
    from app.modules.billing.invoice_service import InvoiceService

    await set_tenant_context(db, ctx.tenant_id)
    rows = await InvoiceService.list_invoices(db, ctx.tenant_id, customer_id=ctx.customer.id)
    return [r.model_dump(mode="json") for r in rows if r.is_locked and r.status != "DRAFT"]


@customer_portal_public_router.get(
    "/invoices/{invoice_id}/pdf",
    status_code=status.HTTP_200_OK,
    summary="Download Customer GST Tax Invoice PDF",
)
async def download_customer_invoice_pdf(
    invoice_id: uuid.UUID,
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    from app.core.exceptions import NotFoundError
    from app.modules.billing.document_utils import fetch_or_render_pdf_bytes
    from app.modules.billing.invoice_service import InvoiceService

    await set_tenant_context(db, ctx.tenant_id)
    inv = await InvoiceService.get_invoice(db, ctx.tenant_id, invoice_id)
    if inv.customer_id != ctx.customer.id or not inv.is_locked or inv.status == "DRAFT":
        raise NotFoundError("Tax invoice not found for this customer account.")
    doc_no = inv.invoice_number or inv.draft_reference
    html_str = await InvoiceService.build_invoice_html(db, ctx.tenant_id, inv)
    pdf_bytes = await fetch_or_render_pdf_bytes(
        tenant_id=ctx.tenant_id,
        pdf_file_key=inv.pdf_file_key,
        html_fallback=html_str,
    )
    safe_name = f"{doc_no.replace('/', '_')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )


@customer_portal_public_router.get(
    "/receipts",
    status_code=status.HTTP_200_OK,
    summary="List Customer Payment Receipts",
)
async def list_customer_receipts(
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List verified payments and issued receipts strictly scoped to the authenticated customer."""
    from app.modules.billing.payment_service import PaymentService

    await set_tenant_context(db, ctx.tenant_id)
    rows = await PaymentService.list_payments(db, ctx.tenant_id, customer_id=ctx.customer.id)
    return [
        r.model_dump(mode="json")
        for r in rows
        if r.receipt is not None and r.status in {"VERIFIED", "PARTIALLY_REFUNDED"}
    ]


@customer_portal_public_router.get(
    "/receipts/{payment_id}/pdf",
    status_code=status.HTTP_200_OK,
    summary="Download Customer Payment Receipt PDF",
)
async def download_customer_receipt_pdf(
    payment_id: uuid.UUID,
    ctx: CustomerAuthenticatedContext = Depends(get_current_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    from app.core.exceptions import NotFoundError
    from app.modules.billing.document_utils import fetch_or_render_pdf_bytes
    from app.modules.billing.payment_service import PaymentService

    await set_tenant_context(db, ctx.tenant_id)
    pay = await PaymentService.get_payment(db, ctx.tenant_id, payment_id)
    if (
        pay.customer_id != ctx.customer.id
        or not pay.receipt
        or pay.status not in {"VERIFIED", "PARTIALLY_REFUNDED"}
    ):
        raise NotFoundError("Payment receipt not found for this customer account.")
    html_str = await PaymentService.build_receipt_html(
        db,
        ctx.tenant_id,
        pay,
        receipt_number=pay.receipt.receipt_number,
        receipt_date_iso=pay.receipt.receipt_date.isoformat(),
    )
    pdf_bytes = await fetch_or_render_pdf_bytes(
        tenant_id=ctx.tenant_id,
        pdf_file_key=pay.receipt.pdf_file_key,
        html_fallback=html_str,
    )
    safe_name = f"{pay.receipt.receipt_number.replace('/', '_')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )
