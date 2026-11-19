"""Business Service Layer for Subscription Lifecycle, Payment Recording, and Renewals."""

import csv
import io
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.infrastructure.storage.service import get_storage_service
from app.modules.common.enums import (
    ActorType,
    LaboratoryStatus,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.auth_service import LabAuthService
from app.modules.laboratories.models import Laboratory
from app.modules.notifications.email_service import get_email_service
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.billing_calculator import (
    compute_derived_payment_status,
)
from app.modules.subscriptions.date_calculator import calculate_renewal_dates
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)
from app.modules.subscriptions.schemas import (
    PaymentListItem,
    PaymentListResponse,
    PaymentRecordRequest,
    PaymentRecordResponse,
    PaymentVerifyRequest,
    PaymentVerifyResponse,
    SubscriptionDetailResponse,
    SubscriptionEventItem,
    SubscriptionListItem,
    SubscriptionListResponse,
    SubscriptionRenewRequest,
    SubscriptionRenewResponse,
    SubscriptionTransactionItem,
)
from app.modules.super_admin.confirmation import verify_admin_action_confirmation

logger = logging.getLogger("app.modules.subscriptions.service")

RECEIPT_TAG_REGEX = re.compile(r"\[receipt:([^\]]+)\]")


def extract_receipt_key(notes: str | None) -> tuple[str | None, str | None]:
    """Extracts storage object key and clean display notes from transaction notes."""
    if not notes:
        return None, None
    match = RECEIPT_TAG_REGEX.search(notes)
    if match:
        receipt_key = match.group(1).strip()
        display_notes = RECEIPT_TAG_REGEX.sub("", notes).strip() or None
        return receipt_key, display_notes
    return None, notes


class SubscriptionService:
    """Service handling Subscriptions query, ledger auditing, and renewal workflows."""

    def __init__(self) -> None:
        self.auth_service = LabAuthService()
        self.email_service = get_email_service()

    async def list_subscriptions(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        plan_id: uuid.UUID | None = None,
        laboratory_id: uuid.UUID | None = None,
        derived_payment_status: str | None = None,
        expiring_days: int | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> SubscriptionListResponse:
        """Retrieves paginated list of subscriptions enriched with real-time financial balances."""
        query = (
            select(Subscription)
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.duration_option),
                selectinload(Subscription.laboratory),
                selectinload(Subscription.transactions),
            )
            .join(Subscription.laboratory)
        )

        filters = []
        if status:
            filters.append(Subscription.status == status)
        if plan_id:
            filters.append(Subscription.plan_id == plan_id)
        if laboratory_id:
            filters.append(Subscription.laboratory_id == laboratory_id)
        if expiring_days is not None and expiring_days > 0:
            now = datetime.now(UTC)
            cutoff = now + timedelta(days=expiring_days)
            filters.append(
                and_(
                    Subscription.end_date.is_not(None),
                    Subscription.end_date >= now,
                    Subscription.end_date <= cutoff,
                )
            )
        if search:
            search_pattern = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(Laboratory.name).ilike(search_pattern),
                    func.lower(Laboratory.official_email).ilike(search_pattern),
                )
            )

        if filters:
            query = query.where(and_(*filters))

        # Order by
        order_col = getattr(Subscription, sort_by, Subscription.created_at)
        if sort_order.lower() == "asc":
            query = query.order_by(order_col.asc())
        else:
            query = query.order_by(order_col.desc())

        result = await db.execute(query)
        all_subs = result.scalars().all()

        items: list[SubscriptionListItem] = []
        for sub in all_subs:
            summary = compute_derived_payment_status(
                transactions=sub.transactions,
                due_date=sub.activation_deadline,
            )

            # Apply derived_payment_status filter if supplied
            if (
                derived_payment_status
                and summary.derived_payment_status.lower() != derived_payment_status.lower()
            ):
                continue

            items.append(
                SubscriptionListItem(
                    id=sub.id,
                    laboratory_id=sub.laboratory_id,
                    laboratory_name=sub.laboratory.name,
                    laboratory_official_email=sub.laboratory.official_email,
                    plan_id=sub.plan_id,
                    plan_name=sub.plan.name,
                    plan_code=sub.plan.code,
                    duration_option_id=sub.duration_option_id,
                    duration_name=sub.duration_option.name,
                    status=sub.status,
                    start_date=sub.start_date,
                    end_date=sub.end_date,
                    activation_deadline=sub.activation_deadline,
                    is_trial=sub.is_trial,
                    total_billed=summary.total_billed,
                    net_paid=summary.net_paid,
                    balance_due=summary.balance_due,
                    derived_payment_status=summary.derived_payment_status,
                    currency=summary.currency,
                    created_at=sub.created_at,
                )
            )

        # Apply in-memory pagination after derived status filtering
        total = len(items)
        start_idx = (page - 1) * page_size
        paginated_items = items[start_idx : start_idx + page_size]
        total_pages = max(1, (total + page_size - 1) // page_size)

        return SubscriptionListResponse(
            items=paginated_items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def get_subscription_detail(
        self,
        db: AsyncSession,
        subscription_id: uuid.UUID,
    ) -> SubscriptionDetailResponse:
        """Loads detailed subscription profile with itemized transactions and chronological events."""
        query = (
            select(Subscription)
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.duration_option),
                selectinload(Subscription.laboratory).selectinload(Laboratory.tenant),
                selectinload(Subscription.transactions),
                selectinload(Subscription.events),
            )
            .where(Subscription.id == subscription_id)
        )
        result = await db.execute(query)
        sub = result.scalar_one_or_none()
        if not sub:
            raise NotFoundError(f"Subscription '{subscription_id}' not found.")

        summary = compute_derived_payment_status(
            transactions=sub.transactions,
            due_date=sub.activation_deadline,
        )

        sorted_txs = sorted(sub.transactions, key=lambda t: t.created_at, reverse=True)
        tx_items: list[SubscriptionTransactionItem] = []
        for tx in sorted_txs:
            _, display_notes = extract_receipt_key(tx.notes)
            tx_items.append(
                SubscriptionTransactionItem(
                    id=tx.id,
                    transaction_type=tx.transaction_type,
                    amount=tx.amount,
                    tax_amount=tx.tax_amount,
                    discount_amount=tx.discount_amount,
                    total_amount=tx.total_amount,
                    currency=tx.currency,
                    payment_status=tx.payment_status,
                    payment_method=tx.payment_method,
                    payment_reference=tx.payment_reference,
                    payment_date=tx.payment_date,
                    recorded_by_admin_id=tx.recorded_by_admin_id,
                    notes=display_notes,
                    created_at=tx.created_at,
                )
            )

        sorted_events = sorted(sub.events, key=lambda e: e.effective_date, reverse=True)
        event_items = [
            SubscriptionEventItem(
                id=e.id,
                event_type=e.event_type,
                previous_status=e.previous_status,
                new_status=e.new_status,
                effective_date=e.effective_date,
                actor_type=e.actor_type,
                actor_id=e.actor_id,
                metadata_=e.metadata_,
                created_at=e.created_at,
            )
            for e in sorted_events
        ]

        tenant = sub.laboratory.tenant
        tenant_slug = tenant.slug if tenant else "unknown"

        return SubscriptionDetailResponse(
            id=sub.id,
            laboratory_id=sub.laboratory_id,
            laboratory_name=sub.laboratory.name,
            laboratory_legal_name=sub.laboratory.legal_name,
            laboratory_official_email=sub.laboratory.official_email,
            laboratory_contact_number=sub.laboratory.contact_number,
            tenant_id=sub.tenant_id,
            tenant_slug=tenant_slug,
            plan_id=sub.plan_id,
            plan_name=sub.plan.name,
            plan_code=sub.plan.code,
            duration_option_id=sub.duration_option_id,
            duration_name=sub.duration_option.name,
            duration_months=sub.duration_option.months,
            custom_duration_days=sub.custom_duration_days,
            status=sub.status,
            start_date=sub.start_date,
            end_date=sub.end_date,
            activation_deadline=sub.activation_deadline,
            is_trial=sub.is_trial,
            auto_renew=sub.auto_renew,
            internal_notes=sub.internal_notes,
            created_at=sub.created_at,
            updated_at=sub.updated_at,
            total_billed=summary.total_billed,
            total_paid=summary.total_paid,
            total_refunded=summary.total_refunded,
            net_paid=summary.net_paid,
            balance_due=summary.balance_due,
            derived_payment_status=summary.derived_payment_status,
            currency=summary.currency,
            transactions=tx_items,
            events=event_items,
        )

    async def record_payment(
        self,
        db: AsyncSession,
        subscription_id: uuid.UUID,
        payload: PaymentRecordRequest,
        admin: PlatformAdmin,
    ) -> PaymentRecordResponse:
        """Atomically enters a financial transaction, stores an official receipt, and dispatches confirmation."""
        # Additional confirmation required for payment adjustments and refunds
        if payload.transaction_type in (
            TransactionType.ADJUSTMENT.value,
            TransactionType.REFUND.value,
            "ADJUSTMENT",
            "REFUND",
        ):
            verify_admin_action_confirmation(
                admin=admin,
                confirmation_password=payload.confirmation_password,
                confirmation_mfa_code=payload.confirmation_mfa_code,
            )

        # 1. Fetch Subscription with Laboratory and Tenant
        sub_query = (
            select(Subscription)
            .options(
                selectinload(Subscription.laboratory).selectinload(Laboratory.tenant),
                selectinload(Subscription.plan),
                selectinload(Subscription.transactions),
            )
            .where(Subscription.id == subscription_id)
        )
        sub_res = await db.execute(sub_query)
        sub = sub_res.scalar_one_or_none()
        if not sub:
            raise NotFoundError(f"Subscription '{subscription_id}' not found.")

        # 2. Check duplicate payment reference if supplied
        if payload.payment_reference:
            clean_ref = payload.payment_reference.strip()
            dup_query = select(SubscriptionTransaction.id).where(
                SubscriptionTransaction.payment_reference == clean_ref
            )
            dup_res = await db.execute(dup_query)
            if dup_res.scalar_one_or_none():
                raise ConflictError(
                    message=f"Payment reference '{clean_ref}' is already recorded in the system.",
                    code="PAYMENT_REFERENCE_EXISTS",
                )
        else:
            clean_ref = None

        payment_dt = payload.payment_date or datetime.now(UTC)
        tx_id = uuid.uuid4()
        receipt_num = f"REC-{str(tx_id)[:8].upper()}"

        # 3. Render HTML Receipt
        receipt_html = self.email_service.render_payment_receipt_html(
            receipt_number=receipt_num,
            payment_date=payment_dt.strftime("%d %b %Y, %I:%M %p UTC"),
            payment_status=payload.payment_status,
            laboratory_name=sub.laboratory.name,
            legal_name=sub.laboratory.legal_name,
            gst_number=sub.laboratory.gst_number,
            pan_number=sub.laboratory.pan_number,
            official_email=sub.laboratory.official_email,
            contact_number=sub.laboratory.contact_number,
            transaction_id=str(tx_id),
            transaction_type=payload.transaction_type,
            payment_method=payload.payment_method,
            payment_reference=clean_ref,
            recorded_by_admin=admin.full_name or admin.email,
            description=f"Subscription Payment ({sub.plan.name} - {payload.transaction_type})",
            notes=payload.notes,
            currency=payload.currency,
            amount=f"{payload.amount:.2f}",
            discount_amount=f"{payload.discount_amount:.2f}",
            tax_amount=f"{payload.tax_amount:.2f}",
            total_amount=f"{payload.total_amount:.2f}",
        )

        # 4. Upload Receipt to Object Storage (Private)
        receipt_object_key = None
        try:
            storage_service = get_storage_service()
            storage_meta = await storage_service.upload_file(
                data=receipt_html.encode("utf-8"),
                tenant_id=str(sub.tenant_id),
                category="receipts",
                filename=f"receipt_{tx_id}.html",
                content_type="text/html",
                scan_malware=False,
            )
            receipt_object_key = storage_meta.object_key
        except Exception as exc:
            logger.warning("Failed uploading receipt HTML to storage: %s", exc)

        # 5. Store Notes with Embedded Receipt Object Key
        stored_notes = payload.notes
        if receipt_object_key:
            stored_notes = (
                f"{payload.notes} [receipt:{receipt_object_key}]"
                if payload.notes
                else f"[receipt:{receipt_object_key}]"
            )

        # 6. Insert Transaction Record
        transaction = SubscriptionTransaction(
            id=tx_id,
            subscription_id=sub.id,
            laboratory_id=sub.laboratory_id,
            transaction_type=payload.transaction_type,
            amount=payload.amount,
            tax_amount=payload.tax_amount,
            discount_amount=payload.discount_amount,
            total_amount=payload.total_amount,
            currency=payload.currency,
            payment_status=payload.payment_status,
            payment_method=payload.payment_method,
            payment_reference=clean_ref,
            payment_date=payment_dt,
            recorded_by_admin_id=admin.id,
            notes=stored_notes,
        )
        db.add(transaction)

        # 7. Audit Log Entry
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=admin.id,
            action="PAYMENT_RECORDED",
            entity_type="SubscriptionTransaction",
            entity_id=transaction.id,
            laboratory_id=sub.laboratory_id,
            tenant_id=sub.tenant_id,
            after_state={
                "transaction_type": payload.transaction_type,
                "total_amount": str(payload.total_amount),
                "payment_status": payload.payment_status,
                "payment_method": payload.payment_method,
                "payment_reference": clean_ref,
                "receipt_object_key": receipt_object_key,
            },
        )

        await db.flush()

        # Compute updated financial summary
        all_txs = list(sub.transactions) + [transaction]
        summary = compute_derived_payment_status(all_txs, due_date=sub.activation_deadline)

        # 8. Dispatch Confirmation Email via Celery Background Worker
        if payload.send_receipt_email and payload.payment_status == PaymentStatus.PAID.value:
            try:
                subject, html_body, txt_body = self.email_service.render_payment_confirmation_email(
                    laboratory_name=sub.laboratory.name,
                    transaction_id=str(transaction.id),
                    transaction_type=payload.transaction_type,
                    total_amount=f"{payload.total_amount:.2f}",
                    currency=payload.currency,
                    payment_method=payload.payment_method,
                    payment_reference=clean_ref,
                    payment_date=payment_dt.strftime("%d %b %Y, %I:%M %p UTC"),
                    balance_due=f"{summary.balance_due:.2f}",
                )
                email_log = await self.email_service.create_email_log(
                    session=db,
                    recipient_email=sub.laboratory.official_email,
                    template_name="PAYMENT_CONFIRMATION",
                    subject=subject,
                    laboratory_id=sub.laboratory_id,
                    tenant_id=sub.tenant_id,
                )
                await db.commit()

                # Queue worker task
                send_email_task.apply_async(
                    args=[
                        str(email_log.id),
                        sub.laboratory.official_email,
                        subject,
                        html_body,
                        txt_body,
                    ],
                    queue="notifications",
                )
            except Exception as mail_exc:
                logger.error("Failed queueing payment confirmation email: %s", mail_exc)
        else:
            await db.commit()

        return PaymentRecordResponse(
            transaction_id=transaction.id,
            subscription_id=sub.id,
            laboratory_id=sub.laboratory_id,
            transaction_type=transaction.transaction_type,
            amount=transaction.amount,
            tax_amount=transaction.tax_amount,
            discount_amount=transaction.discount_amount,
            total_amount=transaction.total_amount,
            currency=transaction.currency,
            payment_status=transaction.payment_status,
            payment_method=transaction.payment_method,
            payment_reference=transaction.payment_reference,
            payment_date=transaction.payment_date,
            receipt_object_key=receipt_object_key,
            derived_payment_status=summary.derived_payment_status,
            balance_due=summary.balance_due,
            created_at=transaction.created_at,
        )

    async def verify_payment(
        self,
        db: AsyncSession,
        transaction_id: uuid.UUID,
        payload: PaymentVerifyRequest,
        admin: PlatformAdmin,
    ) -> PaymentVerifyResponse:
        """Transitions recorded pending payment to verified paid status."""
        query = (
            select(SubscriptionTransaction)
            .options(
                selectinload(SubscriptionTransaction.laboratory).selectinload(Laboratory.tenant),
                selectinload(SubscriptionTransaction.subscription).selectinload(
                    Subscription.transactions
                ),
            )
            .where(SubscriptionTransaction.id == transaction_id)
        )
        res = await db.execute(query)
        tx = res.scalar_one_or_none()
        if not tx:
            raise NotFoundError(f"Payment transaction '{transaction_id}' not found.")

        old_status = tx.payment_status

        # If reference is provided / updated, check uniqueness
        if payload.payment_reference and payload.payment_reference != tx.payment_reference:
            clean_ref = payload.payment_reference.strip()
            dup = await db.execute(
                select(SubscriptionTransaction.id).where(
                    SubscriptionTransaction.payment_reference == clean_ref,
                    SubscriptionTransaction.id != tx.id,
                )
            )
            if dup.scalar_one_or_none():
                raise ConflictError(
                    message=f"Payment reference '{clean_ref}' is already in use.",
                    code="PAYMENT_REFERENCE_EXISTS",
                )
            tx.payment_reference = clean_ref

        verify_dt = payload.payment_date or datetime.now(UTC)
        tx.payment_status = PaymentStatus.PAID.value
        tx.payment_date = verify_dt
        if payload.notes:
            # Preserve existing receipt tag if present
            receipt_key, _ = extract_receipt_key(tx.notes)
            if receipt_key:
                tx.notes = f"{payload.notes} [receipt:{receipt_key}]"
            else:
                tx.notes = payload.notes

        # Audit Log
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=admin.id,
            action="PAYMENT_VERIFIED",
            entity_type="SubscriptionTransaction",
            entity_id=tx.id,
            laboratory_id=tx.laboratory_id,
            tenant_id=tx.subscription.tenant_id,
            before_state={"payment_status": old_status},
            after_state={
                "payment_status": PaymentStatus.PAID.value,
                "payment_reference": tx.payment_reference,
                "payment_date": verify_dt.isoformat(),
            },
        )

        sub = tx.subscription
        summary = compute_derived_payment_status(sub.transactions, due_date=sub.activation_deadline)

        # Dispatch confirmation email if requested
        if payload.send_receipt_email:
            try:
                subject, html_body, txt_body = self.email_service.render_payment_confirmation_email(
                    laboratory_name=tx.laboratory.name,
                    transaction_id=str(tx.id),
                    transaction_type=tx.transaction_type,
                    total_amount=f"{tx.total_amount:.2f}",
                    currency=tx.currency,
                    payment_method=tx.payment_method,
                    payment_reference=tx.payment_reference,
                    payment_date=verify_dt.strftime("%d %b %Y, %I:%M %p UTC"),
                    balance_due=f"{summary.balance_due:.2f}",
                )
                email_log = await self.email_service.create_email_log(
                    session=db,
                    recipient_email=tx.laboratory.official_email,
                    template_name="PAYMENT_VERIFIED",
                    subject=subject,
                    laboratory_id=tx.laboratory_id,
                    tenant_id=sub.tenant_id,
                )
                await db.commit()

                send_email_task.apply_async(
                    args=[
                        str(email_log.id),
                        tx.laboratory.official_email,
                        subject,
                        html_body,
                        txt_body,
                    ],
                    queue="notifications",
                )
            except Exception as mail_exc:
                logger.error("Failed queueing verification email: %s", mail_exc)
        else:
            await db.commit()

        return PaymentVerifyResponse(
            transaction_id=tx.id,
            subscription_id=sub.id,
            payment_status=tx.payment_status,
            payment_reference=tx.payment_reference,
            payment_date=verify_dt,
            derived_payment_status=summary.derived_payment_status,
            balance_due=summary.balance_due,
        )

    async def unverify_payment(
        self,
        db: AsyncSession,
        transaction_id: uuid.UUID,
        admin: PlatformAdmin,
        notes: str | None = None,
    ) -> PaymentVerifyResponse:
        """Transitions verified paid payment back to pending status."""
        query = (
            select(SubscriptionTransaction)
            .options(
                selectinload(SubscriptionTransaction.laboratory).selectinload(Laboratory.tenant),
                selectinload(SubscriptionTransaction.subscription).selectinload(
                    Subscription.transactions
                ),
            )
            .where(SubscriptionTransaction.id == transaction_id)
        )
        res = await db.execute(query)
        tx = res.scalar_one_or_none()
        if not tx:
            raise NotFoundError(f"Payment transaction '{transaction_id}' not found.")

        old_status = tx.payment_status
        tx.payment_status = PaymentStatus.PENDING.value
        tx.payment_date = None
        if notes:
            receipt_key, _ = extract_receipt_key(tx.notes)
            if receipt_key:
                tx.notes = f"{notes} [receipt:{receipt_key}]"
            else:
                tx.notes = notes

        # Audit Log
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=admin.id,
            action="PAYMENT_UNVERIFIED",
            entity_type="SubscriptionTransaction",
            entity_id=tx.id,
            laboratory_id=tx.laboratory_id,
            tenant_id=tx.subscription.tenant_id,
            before_state={"payment_status": old_status},
            after_state={
                "payment_status": PaymentStatus.PENDING.value,
                "payment_reference": tx.payment_reference,
            },
        )

        sub = tx.subscription
        summary = compute_derived_payment_status(sub.transactions, due_date=sub.activation_deadline)
        await db.commit()

        return PaymentVerifyResponse(
            transaction_id=tx.id,
            subscription_id=sub.id,
            payment_status=tx.payment_status,
            payment_reference=tx.payment_reference,
            payment_date=datetime.now(UTC),
            derived_payment_status=summary.derived_payment_status,
            balance_due=summary.balance_due,
        )

    async def list_payments(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        payment_status: str | None = None,
        payment_method: str | None = None,
        transaction_type: str | None = None,
        laboratory_id: uuid.UUID | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        search: str | None = None,
    ) -> PaymentListResponse:
        """Retrieves paginated ledger of payment transactions."""
        query = (
            select(SubscriptionTransaction)
            .options(
                selectinload(SubscriptionTransaction.laboratory),
            )
            .join(SubscriptionTransaction.laboratory)
        )

        filters = []
        if payment_status:
            if payment_status.upper() == "VERIFIED":
                filters.append(
                    SubscriptionTransaction.payment_status.in_(
                        [PaymentStatus.PAID.value, "VERIFIED"]
                    )
                )
            elif payment_status.upper() == "RECORDED":
                filters.append(
                    SubscriptionTransaction.payment_status.in_(
                        [PaymentStatus.PENDING.value, "RECORDED"]
                    )
                )
            else:
                filters.append(SubscriptionTransaction.payment_status == payment_status)
        if payment_method:
            filters.append(SubscriptionTransaction.payment_method == payment_method)
        if transaction_type:
            filters.append(SubscriptionTransaction.transaction_type == transaction_type)
        if laboratory_id:
            filters.append(SubscriptionTransaction.laboratory_id == laboratory_id)
        if from_date:
            filters.append(SubscriptionTransaction.created_at >= from_date)
        if to_date:
            filters.append(SubscriptionTransaction.created_at <= to_date)
        if search:
            search_pat = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(Laboratory.name).ilike(search_pat),
                    func.lower(SubscriptionTransaction.payment_reference).ilike(search_pat),
                )
            )

        if filters:
            query = query.where(and_(*filters))

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_query)).scalar_one()

        # Paginate
        query = (
            query.order_by(SubscriptionTransaction.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        res = await db.execute(query)
        records = res.scalars().all()

        items: list[PaymentListItem] = []
        for tx in records:
            receipt_key, display_notes = extract_receipt_key(tx.notes)
            items.append(
                PaymentListItem(
                    id=tx.id,
                    subscription_id=tx.subscription_id,
                    laboratory_id=tx.laboratory_id,
                    laboratory_name=tx.laboratory.name,
                    transaction_type=tx.transaction_type,
                    amount=tx.amount,
                    tax_amount=tx.tax_amount,
                    discount_amount=tx.discount_amount,
                    total_amount=tx.total_amount,
                    currency=tx.currency,
                    payment_status=tx.payment_status,
                    payment_method=tx.payment_method,
                    payment_reference=tx.payment_reference,
                    payment_date=tx.payment_date,
                    recorded_by_admin_id=tx.recorded_by_admin_id,
                    has_receipt=receipt_key is not None,
                    notes=display_notes,
                    created_at=tx.created_at,
                )
            )

        total_pages = max(1, (total + page_size - 1) // page_size)
        return PaymentListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def export_payments_csv(
        self,
        db: AsyncSession,
        payment_status: str | None = None,
        payment_method: str | None = None,
        transaction_type: str | None = None,
        laboratory_id: uuid.UUID | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        search: str | None = None,
    ) -> str:
        """Generates standard CSV export string for payment transactions ledger."""
        res = await self.list_payments(
            db=db,
            page=1,
            page_size=10000,
            payment_status=payment_status,
            payment_method=payment_method,
            transaction_type=transaction_type,
            laboratory_id=laboratory_id,
            from_date=from_date,
            to_date=to_date,
            search=search,
        )

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "Transaction ID",
                "Laboratory Name",
                "Transaction Type",
                "Base Amount",
                "Tax Amount",
                "Discount Amount",
                "Total Amount",
                "Currency",
                "Payment Status",
                "Payment Method",
                "Payment Reference",
                "Payment Date",
                "Created At",
                "Notes",
            ]
        )

        for item in res.items:
            writer.writerow(
                [
                    str(item.id),
                    item.laboratory_name,
                    item.transaction_type,
                    f"{item.amount:.2f}",
                    f"{item.tax_amount:.2f}",
                    f"{item.discount_amount:.2f}",
                    f"{item.total_amount:.2f}",
                    item.currency,
                    item.payment_status,
                    item.payment_method or "",
                    item.payment_reference or "",
                    item.payment_date.isoformat() if item.payment_date else "",
                    item.created_at.isoformat(),
                    item.notes or "",
                ]
            )

        return output.getvalue()

    async def download_receipt(
        self,
        db: AsyncSession,
        transaction_id: uuid.UUID,
    ) -> tuple[bytes, str, str]:
        """Downloads the stored receipt from private storage or generates on-the-fly.

        Returns:
            tuple[bytes, content_type, filename]
        """
        query = (
            select(SubscriptionTransaction)
            .options(
                selectinload(SubscriptionTransaction.laboratory).selectinload(Laboratory.tenant),
                selectinload(SubscriptionTransaction.subscription).selectinload(Subscription.plan),
            )
            .where(SubscriptionTransaction.id == transaction_id)
        )
        res = await db.execute(query)
        tx = res.scalar_one_or_none()
        if not tx:
            raise NotFoundError(f"Transaction '{transaction_id}' not found.")

        receipt_key, _ = extract_receipt_key(tx.notes)
        tenant_id_str = str(tx.laboratory.tenant.id)

        if receipt_key:
            try:
                storage = get_storage_service()
                payload, meta = storage.download_file(
                    tenant_id=tenant_id_str, object_key=receipt_key
                )
                return payload, meta.content_type, f"receipt_{tx.id}.html"
            except Exception as exc:
                logger.warning("Stored receipt download failed, generating dynamically: %s", exc)

        # Fallback dynamic receipt generation
        receipt_num = f"REC-{str(tx.id)[:8].upper()}"
        payment_dt = tx.payment_date or tx.created_at
        receipt_html = self.email_service.render_payment_receipt_html(
            receipt_number=receipt_num,
            payment_date=payment_dt.strftime("%d %b %Y, %I:%M %p UTC"),
            payment_status=tx.payment_status,
            laboratory_name=tx.laboratory.name,
            legal_name=tx.laboratory.legal_name,
            gst_number=tx.laboratory.gst_number,
            pan_number=tx.laboratory.pan_number,
            official_email=tx.laboratory.official_email,
            contact_number=tx.laboratory.contact_number,
            transaction_id=str(tx.id),
            transaction_type=tx.transaction_type,
            payment_method=tx.payment_method,
            payment_reference=tx.payment_reference,
            recorded_by_admin="Administrator",
            description=f"Subscription Payment ({tx.subscription.plan.name} - {tx.transaction_type})",
            notes=tx.notes,
            currency=tx.currency,
            amount=f"{tx.amount:.2f}",
            discount_amount=f"{tx.discount_amount:.2f}",
            tax_amount=f"{tx.tax_amount:.2f}",
            total_amount=f"{tx.total_amount:.2f}",
        )
        return receipt_html.encode("utf-8"), "text/html", f"receipt_{tx.id}.html"

    async def renew_subscription(
        self,
        db: AsyncSession,
        subscription_id: uuid.UUID,
        payload: SubscriptionRenewRequest,
        admin: PlatformAdmin,
    ) -> SubscriptionRenewResponse:
        """Processes subscription renewal with exact date arithmetic, payment verification, and gatekeeper cache sync."""
        # 1. Fetch Subscription with row locking
        query = (
            select(Subscription)
            .options(
                selectinload(Subscription.laboratory).selectinload(Laboratory.tenant),
                selectinload(Subscription.plan),
                selectinload(Subscription.duration_option),
                selectinload(Subscription.transactions),
            )
            .where(Subscription.id == subscription_id)
            .with_for_update()
        )
        res = await db.execute(query)
        sub = res.scalar_one_or_none()
        if not sub:
            raise NotFoundError(f"Subscription '{subscription_id}' not found.")

        old_status = sub.status
        old_end_date = sub.end_date

        # 2. Resolve Plan & Duration Option
        if payload.plan_id:
            plan = await db.get(SubscriptionPlan, payload.plan_id)
            if not plan or not plan.is_active:
                raise NotFoundError("Specified subscription plan not found or is inactive.")
        else:
            plan = sub.plan

        if payload.duration_option_id:
            duration = await db.get(SubscriptionDurationOption, payload.duration_option_id)
            if not duration or not duration.is_active:
                raise NotFoundError(
                    "Specified subscription duration option not found or is inactive."
                )
        else:
            duration = sub.duration_option

        # 3. Process optional simultaneous payment
        recorded_tx_response = None
        if payload.payment:
            recorded_tx_response = await self.record_payment(
                db=db,
                subscription_id=sub.id,
                payload=payload.payment,
                admin=admin,
            )

        # 4. Enforce Default Rule: Full & Verified Payment OR Audited Credit Terms Override
        refreshed_txs_res = await db.execute(
            select(SubscriptionTransaction).where(SubscriptionTransaction.subscription_id == sub.id)
        )
        current_txs = refreshed_txs_res.scalars().all()
        summary = compute_derived_payment_status(current_txs, due_date=sub.activation_deadline)

        has_credit_override = (
            payload.credit_override is not None
            and payload.credit_override.allow_credit_override is True
        )

        is_fully_paid = summary.net_paid >= summary.total_billed

        if not is_fully_paid and not has_credit_override:
            raise BadRequestError(
                message=(
                    f"Subscription renewal requires full and verified payment (Net Paid: {summary.net_paid}, "
                    f"Billed: {summary.total_billed}). Provide a verified payment or an audited credit terms override."
                ),
                code="PAYMENT_VERIFICATION_REQUIRED",
            )

        # If credit override is authorized, log explicit audit entry
        if has_credit_override and payload.credit_override is not None:
            await record_audit_log(
                session=db,
                actor_type=ActorType.PLATFORM_ADMIN,
                actor_id=admin.id,
                action="RENEWAL_CREDIT_OVERRIDE",
                entity_type="Subscription",
                entity_id=sub.id,
                laboratory_id=sub.laboratory_id,
                tenant_id=sub.tenant_id,
                details={
                    "justification": payload.credit_override.justification,
                    "approved_by": payload.credit_override.approved_by,
                    "credit_validity_days": payload.credit_override.credit_validity_days,
                    "total_billed": str(summary.total_billed),
                    "net_paid": str(summary.net_paid),
                    "balance_due": str(summary.balance_due),
                },
            )

        # 5. Exact Renewal Date Calculation
        new_start_date, new_end_date, was_reactivated = calculate_renewal_dates(
            current_status=sub.status,
            current_start_date=sub.start_date,
            current_end_date=sub.end_date,
            duration_months=duration.months,
            custom_days=payload.custom_duration_days or sub.custom_duration_days,
            effective_date=payload.effective_date,
        )

        # 6. Apply Subscription State Changes
        sub.start_date = new_start_date
        sub.end_date = new_end_date
        sub.status = SubscriptionStatus.ACTIVE.value
        sub.plan_id = plan.id
        sub.duration_option_id = duration.id
        if payload.custom_duration_days is not None:
            sub.custom_duration_days = payload.custom_duration_days
        if payload.internal_notes:
            sub.internal_notes = payload.internal_notes

        # 7. Reactivate Tenant and Laboratory if previously inactive or expired
        lab = sub.laboratory
        tenant = lab.tenant
        if was_reactivated or not tenant.is_active:
            tenant.is_active = True
        if was_reactivated or lab.status in (
            LaboratoryStatus.PENDING_ACTIVATION.value,
            LaboratoryStatus.DEACTIVATED.value,
        ):
            lab.status = LaboratoryStatus.ACTIVE.value

        # 8. Record SubscriptionEvent
        event = SubscriptionEvent(
            subscription_id=sub.id,
            laboratory_id=sub.laboratory_id,
            event_type=SubscriptionEventType.RENEWED.value,
            previous_status=old_status,
            new_status=SubscriptionStatus.ACTIVE.value,
            effective_date=datetime.now(UTC),
            actor_type=ActorType.PLATFORM_ADMIN.value,
            actor_id=admin.id,
            metadata_={
                "previous_end_date": old_end_date.isoformat() if old_end_date else None,
                "new_end_date": new_end_date.isoformat(),
                "duration_months": duration.months,
                "was_reactivated": was_reactivated,
                "plan": plan.name,
                "credit_override": payload.credit_override.model_dump()
                if payload.credit_override
                else None,
            },
        )
        db.add(event)

        # 9. Invalidate Dual-State Gatekeeper Cache Immediately (0ms revocation/restoration)
        await self.auth_service.invalidate_tenant_gatekeeper_cache(sub.tenant_id)

        # 10. Audit Log Entry
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=admin.id,
            action="SUBSCRIPTION_RENEWED",
            entity_type="Subscription",
            entity_id=sub.id,
            laboratory_id=sub.laboratory_id,
            tenant_id=sub.tenant_id,
            before_state={
                "status": old_status,
                "end_date": old_end_date.isoformat() if old_end_date else None,
            },
            after_state={
                "status": SubscriptionStatus.ACTIVE.value,
                "start_date": new_start_date.isoformat(),
                "end_date": new_end_date.isoformat(),
                "was_reactivated": was_reactivated,
                "plan": plan.name,
                "duration": duration.name,
            },
        )

        await db.commit()

        # 11. Dispatch Renewal Confirmation Email via Background Worker
        if payload.send_renewal_email:
            try:
                subject, html_b, txt_b = self.email_service.render_renewal_confirmation_email(
                    laboratory_name=lab.name,
                    plan_name=plan.name,
                    duration_label=duration.name,
                    new_end_date=new_end_date.strftime("%d %b %Y, %I:%M %p UTC"),
                    reactivated=was_reactivated,
                )
                async with db.begin():
                    email_log = await self.email_service.create_email_log(
                        session=db,
                        recipient_email=lab.official_email,
                        template_name="RENEWAL_CONFIRMATION",
                        subject=subject,
                        laboratory_id=lab.id,
                        tenant_id=tenant.id,
                    )
                send_email_task.apply_async(
                    args=[str(email_log.id), lab.official_email, subject, html_b, txt_b],
                    queue="notifications",
                )
            except Exception as mail_exc:
                logger.error("Failed queueing renewal confirmation email: %s", mail_exc)

        return SubscriptionRenewResponse(
            subscription_id=sub.id,
            laboratory_id=sub.laboratory_id,
            laboratory_name=lab.name,
            status=sub.status,
            start_date=sub.start_date,
            end_date=sub.end_date,
            was_reactivated=was_reactivated,
            plan_name=plan.name,
            duration_name=duration.name,
            transaction=recorded_tx_response,
            derived_payment_status=summary.derived_payment_status,
            balance_due=summary.balance_due,
        )
