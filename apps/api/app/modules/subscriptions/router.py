"""FastAPI Routers for Super Admin Subscriptions and Payment Management."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.schemas import (
    PaymentRecordRequest,
    PaymentRecordResponse,
    PaymentVerifyRequest,
    PaymentVerifyResponse,
    SubscriptionDetailResponse,
    SubscriptionListResponse,
    SubscriptionRenewRequest,
    SubscriptionRenewResponse,
)
from app.modules.subscriptions.service import SubscriptionService
from app.modules.super_admin.permissions import require_permission

subscriptions_router = APIRouter(
    prefix="/super-admin/subscriptions",
    tags=["Super Admin Subscriptions"],
)

payments_router = APIRouter(
    prefix="/super-admin/payments",
    tags=["Super Admin Payments"],
)

subscription_service = SubscriptionService()


# ------------------------------------------------------------------------------
# Subscriptions Endpoints
# ------------------------------------------------------------------------------
@subscriptions_router.get(
    "",
    response_model=SubscriptionListResponse,
    summary="List Subscriptions with Financial Balances",
    description="Returns paginated subscriptions with derived payment status and outstanding balances.",
)
async def list_subscriptions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    plan_id: uuid.UUID | None = Query(default=None),
    laboratory_id: uuid.UUID | None = Query(default=None),
    derived_payment_status: str | None = Query(default=None),
    expiring_days: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    current_admin: PlatformAdmin = Depends(require_permission("subscription:read")),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionListResponse:
    return await subscription_service.list_subscriptions(
        db=db,
        page=page,
        page_size=page_size,
        status=status,
        plan_id=plan_id,
        laboratory_id=laboratory_id,
        derived_payment_status=derived_payment_status,
        expiring_days=expiring_days,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@subscriptions_router.get(
    "/{subscription_id}",
    response_model=SubscriptionDetailResponse,
    summary="Get Subscription Detail & Lifecycle Event History",
    description="Loads complete subscription profile with full chronological event trail and ledger entries.",
)
async def get_subscription_detail(
    subscription_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(require_permission("subscription:read")),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionDetailResponse:
    return await subscription_service.get_subscription_detail(
        db=db,
        subscription_id=subscription_id,
    )


@subscriptions_router.post(
    "/{subscription_id}/payments",
    response_model=PaymentRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record Payment Transaction",
    description="Records full, partial, refund, or adjustment payments, uploads official receipt to private storage, and dispatches confirmation.",
)
async def record_subscription_payment(
    subscription_id: uuid.UUID,
    payload: PaymentRecordRequest,
    current_admin: PlatformAdmin = Depends(require_permission("payment:create")),
    db: AsyncSession = Depends(get_db_session),
) -> PaymentRecordResponse:
    return await subscription_service.record_payment(
        db=db,
        subscription_id=subscription_id,
        payload=payload,
        admin=current_admin,
    )


@subscriptions_router.post(
    "/{subscription_id}/renew",
    response_model=SubscriptionRenewResponse,
    status_code=status.HTTP_200_OK,
    summary="Renew Laboratory Subscription",
    description="Renews subscription with strict date calculation (active extends, expired resets), preserves tenant identity/data, and syncs gatekeeper cache.",
)
async def renew_subscription(
    subscription_id: uuid.UUID,
    payload: SubscriptionRenewRequest,
    current_admin: PlatformAdmin = Depends(require_permission("subscription:update")),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionRenewResponse:
    return await subscription_service.renew_subscription(
        db=db,
        subscription_id=subscription_id,
        payload=payload,
        admin=current_admin,
    )


# ------------------------------------------------------------------------------
# Payments Ledger Endpoints
# ------------------------------------------------------------------------------
@payments_router.get(
    "",
    summary="List Payment Transactions / CSV Export",
    description="Queries historical financial ledger with pagination, filters, and optional CSV export.",
)
async def list_payments(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    payment_status: str | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    transaction_type: str | None = Query(default=None),
    laboratory_id: uuid.UUID | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    export_format: str | None = Query(
        default=None, description="Set to 'csv' for raw CSV file download"
    ),
    current_admin: PlatformAdmin = Depends(require_permission("payment:read")),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    if export_format and export_format.lower() == "csv":
        csv_content = await subscription_service.export_payments_csv(
            db=db,
            payment_status=payment_status,
            payment_method=payment_method,
            transaction_type=transaction_type,
            laboratory_id=laboratory_id,
            from_date=from_date,
            to_date=to_date,
            search=search,
        )
        return Response(
            content=csv_content,
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="payments_export.csv"',
            },
        )

    res = await subscription_service.list_payments(
        db=db,
        page=page,
        page_size=page_size,
        payment_status=payment_status,
        payment_method=payment_method,
        transaction_type=transaction_type,
        laboratory_id=laboratory_id,
        from_date=from_date,
        to_date=to_date,
        search=search,
    )
    return Response(
        content=res.model_dump_json(),
        media_type="application/json",
    )


@payments_router.post(
    "/{transaction_id}/verify",
    response_model=PaymentVerifyResponse,
    summary="Verify Payment Transaction",
    description="Transitions a recorded pending payment transaction to verified paid status with audit logs.",
)
async def verify_payment(
    transaction_id: uuid.UUID,
    payload: PaymentVerifyRequest | None = None,
    current_admin: PlatformAdmin = Depends(require_permission("payment:update")),
    db: AsyncSession = Depends(get_db_session),
) -> PaymentVerifyResponse:
    if payload is None:
        payload = PaymentVerifyRequest()
    return await subscription_service.verify_payment(
        db=db,
        transaction_id=transaction_id,
        payload=payload,
        admin=current_admin,
    )


@payments_router.post(
    "/{transaction_id}/unverify",
    response_model=PaymentVerifyResponse,
    summary="Unverify Payment Transaction",
    description="Transitions a verified payment transaction back to pending status with audit logs.",
)
async def unverify_payment(
    transaction_id: uuid.UUID,
    payload: PaymentVerifyRequest | None = None,
    current_admin: PlatformAdmin = Depends(require_permission("payment:update")),
    db: AsyncSession = Depends(get_db_session),
) -> PaymentVerifyResponse:
    notes = payload.notes if payload else None
    return await subscription_service.unverify_payment(
        db=db,
        transaction_id=transaction_id,
        admin=current_admin,
        notes=notes,
    )


@payments_router.get(
    "/{transaction_id}/receipt",
    summary="Download Official Payment Receipt",
    description="Streams stored HTML receipt from object storage (Super Admin authorized only, never public).",
)
async def download_payment_receipt(
    transaction_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(require_permission("payment:read")),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    payload, content_type, filename = await subscription_service.download_receipt(
        db=db,
        transaction_id=transaction_id,
    )
    return Response(
        content=payload,
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
        },
    )
