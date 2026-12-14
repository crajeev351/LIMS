"""Module 9 Part L9.8 — Payments, Verification, Concurrency-Safe Allocation, Advances & Receipts."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.access_control.dependencies import is_tenant_lab_admin
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.document_utils import (
    get_document_label,
    get_tenant_local_today_and_currency,
    render_and_store_financial_pdf,
    render_financial_document_html,
    resolve_customer_and_state,
    validate_workflow_transition,
)
from app.modules.billing.models_config import PaymentMethodConfig, PaymentVerificationPolicy
from app.modules.billing.models_ledger import (
    CreditNote,
    CustomerLedgerEntry,
    DebitNote,
    Invoice,
    Payment,
    PaymentAllocation,
    PaymentGatewayConfig,
    PaymentReceipt,
    PaymentWebhookEvent,
)
from app.modules.billing.payment_gateway import MockPaymentGatewayAdapter
from app.modules.billing.payment_schemas import (
    GatewayConfigUpsertRequest,
    GatewayWebhookPayload,
    PaymentAllocationInput,
    PaymentCreateRequest,
    PaymentResponse,
    PaymentVerificationPolicyUpsertRequest,
)
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer

_ZERO = Decimal("0.00")
_Q2 = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_Q2, rounding=ROUND_HALF_UP)


class PaymentService:
    """Multi-method payment capture, verification, row-locked allocation, advances & receipts."""

    @staticmethod
    def _enrich_payment(pay: Payment) -> PaymentResponse:
        alloc_sum = sum(
            (a.allocated_amount for a in pay.allocations if not a.is_reversed),
            _ZERO,
        )
        unalloc = (
            max(_ZERO, _q2(pay.amount - alloc_sum))
            if pay.status in ("VERIFIED", "PARTIALLY_REFUNDED")
            else _ZERO
        )
        resp = PaymentResponse.model_validate(pay)
        resp.allocated_amount = _q2(alloc_sum)
        resp.unallocated_amount = unalloc
        return resp

    @staticmethod
    async def _enrich_payments_with_context(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payments: list[Payment],
    ) -> list[PaymentResponse]:
        if not payments:
            return []

        cust_ids = list({p.customer_id for p in payments})
        inv_ids = list({p.primary_invoice_id for p in payments if p.primary_invoice_id is not None})

        cust_rows = list(
            (
                await db.scalars(
                    select(Customer).where(
                        Customer.tenant_id == tenant_id, Customer.id.in_(cust_ids)
                    )
                )
            ).all()
        )
        cust_map: dict[uuid.UUID, tuple[str, str]] = {}
        for c in cust_rows:
            name = (
                c.billing_name
                or CustomerCrypto.decrypt_field(getattr(c, "encrypted_company_name", None))
                or c.name
                or c.customer_code
            )
            cust_map[c.id] = (c.customer_code, name)

        # Compute customer net outstanding from ledger entries
        ledger_rows = (
            await db.execute(
                select(
                    CustomerLedgerEntry.customer_id,
                    func.coalesce(func.sum(CustomerLedgerEntry.debit_amount), _ZERO),
                    func.coalesce(func.sum(CustomerLedgerEntry.credit_amount), _ZERO),
                )
                .where(
                    CustomerLedgerEntry.tenant_id == tenant_id,
                    CustomerLedgerEntry.customer_id.in_(cust_ids),
                )
                .group_by(CustomerLedgerEntry.customer_id)
            )
        ).all()
        cust_net_map: dict[uuid.UUID, Decimal] = {
            cid: max(_ZERO, _q2(Decimal(str(d)) - Decimal(str(c)))) for cid, d, c in ledger_rows
        }

        inv_map: dict[uuid.UUID, Invoice] = {}
        inv_out_map: dict[uuid.UUID, Decimal] = {}
        if inv_ids:
            invs = list(
                (
                    await db.scalars(
                        select(Invoice).where(
                            Invoice.tenant_id == tenant_id, Invoice.id.in_(inv_ids)
                        )
                    )
                ).all()
            )
            inv_map = {inv.id: inv for inv in invs}
            paid_rows = (
                await db.execute(
                    select(
                        PaymentAllocation.invoice_id,
                        func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO),
                    )
                    .where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.invoice_id.in_(inv_ids),
                        PaymentAllocation.is_reversed.is_(False),
                    )
                    .group_by(PaymentAllocation.invoice_id)
                )
            ).all()
            paid_map = {r[0]: Decimal(str(r[1])) for r in paid_rows}
            cn_rows = (
                await db.execute(
                    select(
                        CreditNote.original_invoice_id,
                        func.coalesce(func.sum(CreditNote.total_amount), _ZERO),
                    )
                    .where(
                        CreditNote.tenant_id == tenant_id,
                        CreditNote.original_invoice_id.in_(inv_ids),
                        CreditNote.is_locked.is_(True),
                    )
                    .group_by(CreditNote.original_invoice_id)
                )
            ).all()
            cn_map = {r[0]: Decimal(str(r[1])) for r in cn_rows}
            dn_rows = (
                await db.execute(
                    select(
                        DebitNote.original_invoice_id,
                        func.coalesce(func.sum(DebitNote.total_amount), _ZERO),
                    )
                    .where(
                        DebitNote.tenant_id == tenant_id,
                        DebitNote.original_invoice_id.in_(inv_ids),
                        DebitNote.is_locked.is_(True),
                    )
                    .group_by(DebitNote.original_invoice_id)
                )
            ).all()
            dn_map = {r[0]: Decimal(str(r[1])) for r in dn_rows}
            for inv in invs:
                if inv.cancelled_at is not None or inv.status == "CANCELLED":
                    inv_out_map[inv.id] = _ZERO
                else:
                    out = max(
                        _ZERO,
                        _q2(
                            inv.total_amount
                            + dn_map.get(inv.id, _ZERO)
                            - paid_map.get(inv.id, _ZERO)
                            - cn_map.get(inv.id, _ZERO)
                        ),
                    )
                    inv_out_map[inv.id] = out

        results: list[PaymentResponse] = []
        for p in payments:
            resp = PaymentService._enrich_payment(p)
            c_info = cust_map.get(p.customer_id)
            if c_info:
                resp.customer_code, resp.customer_name = c_info
            resp.customer_net_outstanding = cust_net_map.get(p.customer_id, _ZERO)
            if p.primary_invoice_id and p.primary_invoice_id in inv_map:
                inv_obj = inv_map[p.primary_invoice_id]
                resp.primary_invoice_number = inv_obj.invoice_number or inv_obj.draft_reference
                resp.primary_invoice_total = _q2(inv_obj.total_amount)
                resp.primary_invoice_outstanding = inv_out_map.get(p.primary_invoice_id, _ZERO)
            results.append(resp)
        return results

    @staticmethod
    async def list_payments(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[PaymentResponse]:
        stmt = (
            select(Payment)
            .where(Payment.tenant_id == tenant_id)
            .options(selectinload(Payment.allocations), selectinload(Payment.receipt))
            .order_by(Payment.payment_date.desc(), Payment.created_at.desc())
        )
        if customer_id:
            stmt = stmt.where(Payment.customer_id == customer_id)
        if status:
            stmt = stmt.where(Payment.status == status.strip().upper())
        rows = list((await db.execute(stmt)).scalars().all())
        return await PaymentService._enrich_payments_with_context(db, tenant_id, rows)

    @staticmethod
    async def get_payment_model(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payment_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> Payment:
        stmt = (
            select(Payment)
            .where(Payment.tenant_id == tenant_id, Payment.id == payment_id)
            .options(selectinload(Payment.allocations), selectinload(Payment.receipt))
            .execution_options(populate_existing=True)
        )
        if lock:
            stmt = stmt.with_for_update()
        pay = (await db.execute(stmt)).scalar_one_or_none()
        if not pay:
            raise NotFoundError(f"Payment '{payment_id}' was not found.")
        return pay

    @staticmethod
    async def get_payment(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payment_id: uuid.UUID,
    ) -> PaymentResponse:
        pay = await PaymentService.get_payment_model(db, tenant_id, payment_id)
        return (await PaymentService._enrich_payments_with_context(db, tenant_id, [pay]))[0]

    @staticmethod
    async def upsert_verification_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: PaymentVerificationPolicyUpsertRequest,
    ) -> PaymentVerificationPolicy:
        code = payload.payment_method_code.strip().upper()
        row = await db.scalar(
            select(PaymentVerificationPolicy).where(
                PaymentVerificationPolicy.tenant_id == tenant_id,
                PaymentVerificationPolicy.payment_method_code == code,
            )
        )
        if not row:
            row = PaymentVerificationPolicy(
                tenant_id=tenant_id,
                payment_method_code=code,
                auto_verify_up_to_amount=payload.auto_verify_up_to_amount,
                require_second_person_verification=payload.require_second_person_verification,
                require_gateway_webhook=payload.require_gateway_webhook,
                allowed_verifier_roles_json=[
                    r.strip().upper() for r in payload.allowed_verifier_roles_json if r.strip()
                ],
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(row)
        else:
            row.auto_verify_up_to_amount = payload.auto_verify_up_to_amount
            row.require_second_person_verification = payload.require_second_person_verification
            row.require_gateway_webhook = payload.require_gateway_webhook
            row.allowed_verifier_roles_json = [
                r.strip().upper() for r in payload.allowed_verifier_roles_json if r.strip()
            ]
            row.is_active = payload.is_active
            row.updated_by = user_id
        await db.flush()
        return row

    @staticmethod
    async def record_payment(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: PaymentCreateRequest,
        *,
        from_gateway_webhook: bool = False,
    ) -> PaymentResponse:
        clean_idem = payload.idempotency_key.strip() if payload.idempotency_key else None
        if clean_idem:
            existing = await db.scalar(
                select(Payment)
                .where(Payment.tenant_id == tenant_id, Payment.idempotency_key == clean_idem)
                .options(selectinload(Payment.allocations), selectinload(Payment.receipt))
            )
            if existing:
                return PaymentService._enrich_payment(existing)

        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        pay_date = payload.payment_date or local_today
        await FinancialPeriodService.ensure_date_in_open_period(db, tenant_id, pay_date, "PAYMENT")

        customer, _billing_snap, _pos_state = await resolve_customer_and_state(
            db, tenant_id, payload.customer_id
        )

        # Validate PaymentMethodConfig dynamically from DB
        method_code = payload.payment_method_code.strip().upper()
        method = await db.scalar(
            select(PaymentMethodConfig)
            .where(
                PaymentMethodConfig.code == method_code,
                PaymentMethodConfig.is_active.is_(True),
                or_(
                    PaymentMethodConfig.tenant_id == tenant_id,
                    PaymentMethodConfig.tenant_id.is_(None),
                ),
            )
            .order_by(PaymentMethodConfig.tenant_id.desc().nullslast())
            .limit(1)
        )
        if not method:
            raise ValidationError(f"Payment method '{method_code}' is not configured or active.")

        clean_ref = payload.payment_reference.strip() if payload.payment_reference else None
        if method.requires_reference and not clean_ref:
            raise ValidationError(f"Payment method '{method_code}' requires a payment_reference.")
        if (
            method.requires_bank_details
            and not payload.bank_details_json
            and not from_gateway_webhook
        ):
            raise ValidationError(f"Payment method '{method_code}' requires bank_details_json.")
        if method.requires_cheque_details and (
            not payload.cheque_number or not payload.cheque_date
        ):
            raise ValidationError(
                f"Payment method '{method_code}' requires cheque_number and cheque_date."
            )

        # Duplicate reference check
        if clean_ref:
            dup_ref = await db.scalar(
                select(Payment.id).where(
                    Payment.tenant_id == tenant_id,
                    Payment.payment_method_code == method_code,
                    Payment.payment_reference == clean_ref,
                )
            )
            if dup_ref:
                raise ConflictError(
                    f"Duplicate payment reference '{clean_ref}' already exists for method '{method_code}'."
                )

        if payload.primary_invoice_id is not None:
            inv = await db.scalar(
                select(Invoice).where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.id == payload.primary_invoice_id,
                    Invoice.customer_id == customer.id,
                )
            )
            if not inv or not inv.is_locked or inv.cancelled_at is not None:
                raise ValidationError(
                    "primary_invoice_id must refer to an active issued invoice for this customer."
                )

        # Determine initial verification disposition per PaymentVerificationPolicy
        ver_policy = await db.scalar(
            select(PaymentVerificationPolicy).where(
                PaymentVerificationPolicy.tenant_id == tenant_id,
                PaymentVerificationPolicy.payment_method_code == method_code,
                PaymentVerificationPolicy.is_active.is_(True),
            )
        )
        auto_verify = from_gateway_webhook
        if not from_gateway_webhook:
            if ver_policy is not None and not ver_policy.require_gateway_webhook:
                if payload.amount <= ver_policy.auto_verify_up_to_amount:
                    auto_verify = True

        pay = Payment(
            tenant_id=tenant_id,
            customer_id=customer.id,
            primary_invoice_id=payload.primary_invoice_id,
            payment_date=pay_date,
            amount=payload.amount,
            currency_code=currency,
            payment_method_code=method_code,
            payment_reference=clean_ref,
            bank_details_json=payload.bank_details_json,
            cheque_number=payload.cheque_number.strip() if payload.cheque_number else None,
            cheque_date=payload.cheque_date,
            attachment_file_key=payload.attachment_file_key,
            received_by_user_id=user_id,
            is_advance=payload.is_advance,
            status="PENDING",
            remarks=payload.remarks,
            idempotency_key=clean_idem,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(pay)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise ConflictError("Duplicate payment reference or idempotency key.") from exc

        if auto_verify:
            await PaymentService._finalize_verified_payment(
                db,
                tenant_id,
                pay,
                verifier_user_id=user_id,
                allocations=payload.allocations,
                auto_allocate_fifo=payload.auto_allocate_fifo,
            )
        elif payload.allocations:
            raise ValidationError(
                "Payment verification is required before allocating funds to invoices; submit payment without allocations and allocate upon verification."
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PAYMENT",
            entity_id=pay.id,
            action="RECORD",
            changed_by_user_id=user_id,
            after_state={
                "amount": str(pay.amount),
                "status": pay.status,
                "payment_method_code": pay.payment_method_code,
                "is_advance": pay.is_advance,
            },
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="PAYMENT_RECORDED",
            entity_type="PAYMENT",
            entity_id=pay.id,
            customer_id=pay.customer_id,
            actor_user_id=user_id,
            context_data={
                "document_number": pay.payment_reference or str(pay.id)[:8].upper(),
                "payment_date": pay.payment_date.isoformat(),
                "currency_code": pay.currency_code,
                "amount": str(pay.amount),
                "status": pay.status,
                "remarks": pay.remarks or "",
            },
        )
        return await PaymentService.get_payment(db, tenant_id, pay.id)

    @staticmethod
    async def verify_payment(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payment_id: uuid.UUID,
        verifier_user_id: uuid.UUID,
        decision: str,
        *,
        reason: str | None = None,
        allocations: list[PaymentAllocationInput] | None = None,
        auto_allocate_fifo: bool = False,
    ) -> PaymentResponse:
        pay = await PaymentService.get_payment_model(db, tenant_id, payment_id, lock=True)
        target_state = decision.strip().upper()
        await validate_workflow_transition(
            db, tenant_id, "PAYMENT", pay.status, target_state, reason=reason
        )

        ver_policy = await db.scalar(
            select(PaymentVerificationPolicy).where(
                PaymentVerificationPolicy.tenant_id == tenant_id,
                PaymentVerificationPolicy.payment_method_code == pay.payment_method_code,
                PaymentVerificationPolicy.is_active.is_(True),
            )
        )
        is_lab_admin = await is_tenant_lab_admin(db, tenant_id, verifier_user_id)
        enforce_second = ver_policy.require_second_person_verification if ver_policy else True
        if enforce_second and pay.received_by_user_id == verifier_user_id and not is_lab_admin:
            raise ForbiddenError(
                "Second-person payment verification control: the staff member who recorded this payment cannot verify it."
            )
        if not is_lab_admin and ver_policy and ver_policy.allowed_verifier_roles_json:
            user_roles = await BillingApprovalService.get_user_role_codes(
                db, tenant_id, verifier_user_id
            )
            if not BillingApprovalService._matches_role_requirements(
                user_roles, ver_policy.allowed_verifier_roles_json
            ):
                raise ForbiddenError(
                    f"Authorization denied: payment verification requires role in {ver_policy.allowed_verifier_roles_json}."
                )

        if target_state == "FAILED":
            pay.status = "FAILED"
            pay.verified_by_user_id = verifier_user_id
            pay.verified_at = datetime.now(UTC)
            if reason:
                pay.remarks = reason.strip()
            pay.updated_by = verifier_user_id
            await db.flush()
            from app.modules.billing.document_utils import emit_billing_lifecycle_event

            await emit_billing_lifecycle_event(
                db,
                tenant_id,
                event_code="PAYMENT_FAILED_OR_BOUNCED",
                entity_type="PAYMENT",
                entity_id=pay.id,
                customer_id=pay.customer_id,
                actor_user_id=verifier_user_id,
                context_data={
                    "document_number": pay.payment_reference or str(pay.id)[:8].upper(),
                    "currency_code": pay.currency_code,
                    "amount": str(pay.amount),
                    "status": pay.status,
                    "rejection_reason": reason or "",
                },
            )
            return await PaymentService.get_payment(db, tenant_id, pay.id)

        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, pay.payment_date, "PAYMENT"
        )
        await PaymentService._finalize_verified_payment(
            db,
            tenant_id,
            pay,
            verifier_user_id=verifier_user_id,
            allocations=allocations or [],
            auto_allocate_fifo=auto_allocate_fifo,
        )
        return await PaymentService.get_payment(db, tenant_id, pay.id)

    @staticmethod
    async def build_receipt_html(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        pay: Any,
        receipt_number: str,
        receipt_date_iso: str,
    ) -> str:
        title_lbl = await get_document_label(db, tenant_id, "PAYMENT_RECEIPT_TITLE")
        _, cust_name, _ = await resolve_customer_and_state(db, tenant_id, pay.customer_id)
        return render_financial_document_html(
            document_title=title_lbl.label_text,
            mandatory_notice="ADVANCE PAYMENT RECEIPT" if pay.is_advance else None,
            doc_number=receipt_number,
            doc_date=receipt_date_iso,
            secondary_date_label="Method / Ref",
            secondary_date_value=f"{pay.payment_method_code} / {pay.payment_reference or '-'}",
            customer_name=cust_name or "",
            customer_address=None,
            currency_code=pay.currency_code,
            items=[
                {
                    "description": f"Payment received via {pay.payment_method_code}"
                    + (" (Advance)" if pay.is_advance else ""),
                    "hsn_sac_code": None,
                    "quantity": Decimal("1.000"),
                    "unit_rate": pay.amount,
                    "taxable_value": pay.amount,
                    "tax_amount": _ZERO,
                    "line_total": pay.amount,
                }
            ],
            subtotal_amount=pay.amount,
            discount_amount=_ZERO,
            taxable_amount=pay.amount,
            tax_amount=_ZERO,
            total_amount=pay.amount,
        )

    @staticmethod
    async def _finalize_verified_payment(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        pay: Payment,
        *,
        verifier_user_id: uuid.UUID,
        allocations: list[PaymentAllocationInput],
        auto_allocate_fifo: bool,
    ) -> None:
        pay.status = "VERIFIED"
        pay.verified_by_user_id = verifier_user_id
        pay.verified_at = datetime.now(UTC)
        pay.updated_by = verifier_user_id
        await db.flush()

        # Issue gapless immutable PaymentReceipt
        rcp_alloc = await NumberingService.allocate_next_number(
            db, tenant_id, NumberingEntityType.PAYMENT_RECEIPT.value, as_of_date=pay.payment_date
        )
        html_str = await PaymentService.build_receipt_html(
            db,
            tenant_id,
            pay,
            receipt_number=rcp_alloc.formatted_number,
            receipt_date_iso=pay.payment_date.isoformat(),
        )
        pdf_key, pdf_sha, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="payment-receipts",
            filename=f"{rcp_alloc.formatted_number.replace('/', '_')}.pdf",
            html_content=html_str,
        )
        receipt = PaymentReceipt(
            tenant_id=tenant_id,
            payment_id=pay.id,
            receipt_number=rcp_alloc.formatted_number,
            receipt_date=pay.payment_date,
            is_advance_receipt=pay.is_advance,
            pdf_file_key=pdf_key,
            pdf_hash_sha256=pdf_sha,
            is_locked=True,
            created_by=verifier_user_id,
            updated_by=verifier_user_id,
        )
        db.add(receipt)
        await db.flush()

        # Post CREDIT entry into append-only customer_ledger_entries
        entry_type = "ADVANCE_RECEIPT" if pay.is_advance else "PAYMENT"
        db.add(
            CustomerLedgerEntry(
                tenant_id=tenant_id,
                customer_id=pay.customer_id,
                transaction_date=pay.payment_date,
                entry_type=entry_type,
                source_entity_type="PAYMENT",
                source_entity_id=pay.id,
                source_document_number=rcp_alloc.formatted_number,
                particulars=f"{'Advance' if pay.is_advance else 'Payment'} {pay.payment_method_code} ({pay.payment_reference or rcp_alloc.formatted_number})",
                currency_code=pay.currency_code,
                debit_amount=_ZERO,
                credit_amount=pay.amount,
                posted_by_user_id=verifier_user_id,
            )
        )
        await db.flush()

        # Optional initial allocations or FIFO allocation
        if allocations or auto_allocate_fifo:
            await PaymentService._apply_allocations_locked(
                db,
                tenant_id,
                pay,
                actor_user_id=verifier_user_id,
                allocations=allocations,
                auto_allocate_fifo=auto_allocate_fifo,
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PAYMENT",
            entity_id=pay.id,
            action="VERIFY",
            changed_by_user_id=verifier_user_id,
            after_state={"receipt_number": receipt.receipt_number, "amount": str(pay.amount)},
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="PAYMENT_VERIFIED",
            entity_type="PAYMENT",
            entity_id=pay.id,
            customer_id=pay.customer_id,
            actor_user_id=verifier_user_id,
            context_data={
                "document_number": pay.payment_reference or receipt.receipt_number,
                "receipt_number": receipt.receipt_number,
                "currency_code": pay.currency_code,
                "amount": str(pay.amount),
                "remarks": pay.remarks or "",
            },
        )

    @staticmethod
    async def allocate_payment(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payment_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        allocations: list[PaymentAllocationInput],
        auto_allocate_fifo: bool = False,
    ) -> PaymentResponse:
        pay = await PaymentService.get_payment_model(db, tenant_id, payment_id, lock=True)
        if pay.status != "VERIFIED":
            raise ValidationError(
                f"Only VERIFIED payments can be allocated (current status: '{pay.status}')."
            )
        await PaymentService._apply_allocations_locked(
            db,
            tenant_id,
            pay,
            actor_user_id=user_id,
            allocations=allocations,
            auto_allocate_fifo=auto_allocate_fifo,
        )
        return await PaymentService.get_payment(db, tenant_id, pay.id)

    @staticmethod
    async def _invoice_remaining_balance_locked(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inv: Invoice,
    ) -> Decimal:
        paid = Decimal(
            str(
                await db.scalar(
                    select(
                        func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO)
                    ).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.invoice_id == inv.id,
                        PaymentAllocation.is_reversed.is_(False),
                    )
                )
            )
        )
        credited = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(CreditNote.total_amount), _ZERO)).where(
                        CreditNote.tenant_id == tenant_id,
                        CreditNote.original_invoice_id == inv.id,
                        CreditNote.is_locked.is_(True),
                    )
                )
            )
        )
        debited = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(DebitNote.total_amount), _ZERO)).where(
                        DebitNote.tenant_id == tenant_id,
                        DebitNote.original_invoice_id == inv.id,
                        DebitNote.is_locked.is_(True),
                    )
                )
            )
        )
        return max(_ZERO, _q2(inv.total_amount + debited - paid - credited))

    @staticmethod
    async def _apply_allocations_locked(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        pay: Payment,
        *,
        actor_user_id: uuid.UUID,
        allocations: list[PaymentAllocationInput],
        auto_allocate_fifo: bool,
    ) -> None:
        used = Decimal(
            str(
                await db.scalar(
                    select(
                        func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO)
                    ).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.payment_id == pay.id,
                        PaymentAllocation.is_reversed.is_(False),
                    )
                )
            )
        )
        available = max(_ZERO, _q2(pay.amount - used))
        if available <= _ZERO:
            raise ConflictError("No unallocated payment balance remains for allocation.")

        if auto_allocate_fifo and not allocations:
            invs = list(
                (
                    await db.scalars(
                        select(Invoice)
                        .where(
                            Invoice.tenant_id == tenant_id,
                            Invoice.customer_id == pay.customer_id,
                            Invoice.is_locked.is_(True),
                            Invoice.cancelled_at.is_(None),
                        )
                        .order_by(
                            Invoice.invoice_date.asc(), Invoice.created_at.asc(), Invoice.id.asc()
                        )
                        .with_for_update()
                    )
                ).all()
            )
            if pay.primary_invoice_id is not None:
                invs.sort(key=lambda row: 0 if row.id == pay.primary_invoice_id else 1)
            remaining_fund = available
            for inv in invs:
                if remaining_fund <= _ZERO:
                    break
                inv_bal = await PaymentService._invoice_remaining_balance_locked(db, tenant_id, inv)
                if inv_bal <= _ZERO:
                    continue
                to_apply = min(remaining_fund, inv_bal)
                db.add(
                    PaymentAllocation(
                        tenant_id=tenant_id,
                        payment_id=pay.id,
                        invoice_id=inv.id,
                        allocated_amount=to_apply,
                        allocated_by_user_id=actor_user_id,
                        created_by=actor_user_id,
                        updated_by=actor_user_id,
                    )
                )
                remaining_fund = _q2(remaining_fund - to_apply)
            await db.flush()
            return

        if not allocations:
            raise ValidationError("Provide explicit allocations or set auto_allocate_fifo=true.")

        req_total = sum((a.allocated_amount for a in allocations), _ZERO)
        if req_total > available:
            raise ConflictError(
                f"Requested allocation ({req_total}) exceeds available unallocated balance ({available})."
            )

        # Deterministic UUID ordering prevents deadlocks across concurrent workers
        sorted_allocs = sorted(allocations, key=lambda x: str(x.invoice_id))
        inv_ids = [a.invoice_id for a in sorted_allocs]
        locked_invs = list(
            (
                await db.scalars(
                    select(Invoice)
                    .where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.customer_id == pay.customer_id,
                        Invoice.id.in_(inv_ids),
                    )
                    .order_by(Invoice.id.asc())
                    .with_for_update()
                )
            ).all()
        )
        inv_map = {i.id: i for i in locked_invs}

        for item in sorted_allocs:
            target_inv = inv_map.get(item.invoice_id)
            if not target_inv or not target_inv.is_locked or target_inv.cancelled_at is not None:
                raise ValidationError(
                    f"Invoice '{item.invoice_id}' is missing, draft, or cancelled and cannot receive allocations."
                )
            inv_rem = await PaymentService._invoice_remaining_balance_locked(
                db, tenant_id, target_inv
            )
            if item.allocated_amount > inv_rem:
                raise ConflictError(
                    f"Allocation ({item.allocated_amount}) exceeds remaining unpaid balance ({inv_rem}) on invoice '{target_inv.invoice_number}'."
                )
            db.add(
                PaymentAllocation(
                    tenant_id=tenant_id,
                    payment_id=pay.id,
                    invoice_id=target_inv.id,
                    allocated_amount=item.allocated_amount,
                    allocated_by_user_id=actor_user_id,
                    created_by=actor_user_id,
                    updated_by=actor_user_id,
                )
            )
        await db.flush()

    @staticmethod
    async def mark_bounced(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payment_id: uuid.UUID,
        user_id: uuid.UUID,
        reason: str,
    ) -> PaymentResponse:
        pay = await PaymentService.get_payment_model(db, tenant_id, payment_id, lock=True)
        await validate_workflow_transition(
            db, tenant_id, "PAYMENT", pay.status, "BOUNCED", reason=reason
        )
        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, local_today, "PAYMENT_REVERSAL"
        )

        # Reverse active allocations atomically so open invoices immediately return to UNPAID/OVERDUE
        for alloc in pay.allocations:
            if not alloc.is_reversed:
                alloc.is_reversed = True
                alloc.updated_by = user_id

        pay.status = "BOUNCED"
        pay.remarks = f"BOUNCED: {reason.strip()}"
        pay.updated_by = user_id

        orig_entry = await db.scalar(
            select(CustomerLedgerEntry).where(
                and_(
                    CustomerLedgerEntry.tenant_id == tenant_id,
                    CustomerLedgerEntry.source_entity_type == "PAYMENT",
                    CustomerLedgerEntry.source_entity_id == pay.id,
                )
            )
        )
        db.add(
            CustomerLedgerEntry(
                tenant_id=tenant_id,
                customer_id=pay.customer_id,
                transaction_date=local_today,
                entry_type="PAYMENT_REVERSAL",
                source_entity_type="PAYMENT_BOUNCE",
                source_entity_id=pay.id,
                source_document_number=pay.receipt.receipt_number
                if pay.receipt
                else pay.payment_reference,
                particulars=f"Payment reversal / bounce ({pay.payment_method_code}): {reason.strip()}",
                currency_code=pay.currency_code,
                debit_amount=pay.amount,
                credit_amount=_ZERO,
                reversal_of_entry_id=orig_entry.id if orig_entry else None,
                posted_by_user_id=user_id,
            )
        )
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PAYMENT",
            entity_id=pay.id,
            action="BOUNCE_REVERSAL",
            changed_by_user_id=user_id,
            after_state={"status": "BOUNCED"},
            change_reason=reason,
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="PAYMENT_FAILED_OR_BOUNCED",
            entity_type="PAYMENT",
            entity_id=pay.id,
            customer_id=pay.customer_id,
            actor_user_id=user_id,
            context_data={
                "document_number": pay.payment_reference or str(pay.id)[:8].upper(),
                "currency_code": pay.currency_code,
                "amount": str(pay.amount),
                "status": pay.status,
                "internal_notes": reason,
            },
        )
        return await PaymentService.get_payment(db, tenant_id, pay.id)

    @staticmethod
    async def upsert_gateway_config(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: GatewayConfigUpsertRequest,
    ) -> dict[str, Any]:
        code = payload.provider_code.strip().upper()
        enc_creds = (
            CustomerCrypto.encrypt_field(json.dumps({"api_key": payload.api_key}))
            or payload.api_key
        )
        enc_secret = CustomerCrypto.encrypt_field(payload.webhook_secret) or payload.webhook_secret
        row = await db.scalar(
            select(PaymentGatewayConfig).where(
                PaymentGatewayConfig.tenant_id == tenant_id,
                PaymentGatewayConfig.provider_code == code,
            )
        )
        if not row:
            row = PaymentGatewayConfig(
                tenant_id=tenant_id,
                provider_code=code,
                encrypted_credentials=enc_creds,
                encrypted_webhook_secret=enc_secret,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(row)
        else:
            row.encrypted_credentials = enc_creds
            row.encrypted_webhook_secret = enc_secret
            row.is_active = payload.is_active
            row.updated_by = user_id
        await db.flush()
        return {"id": str(row.id), "provider_code": row.provider_code, "is_active": row.is_active}

    @staticmethod
    async def process_gateway_webhook(
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        provider_code: str,
        raw_body: bytes,
        provided_signature: str,
        payload: GatewayWebhookPayload,
    ) -> dict[str, Any]:
        code = provider_code.strip().upper()
        cfg = await db.scalar(
            select(PaymentGatewayConfig).where(
                PaymentGatewayConfig.tenant_id == tenant_id,
                PaymentGatewayConfig.provider_code == code,
                PaymentGatewayConfig.is_active.is_(True),
            )
        )
        if not cfg:
            raise NotFoundError(f"Active payment gateway '{code}' is not configured.")

        secret = (
            CustomerCrypto.decrypt_field(cfg.encrypted_webhook_secret)
            or cfg.encrypted_webhook_secret
        )
        if not MockPaymentGatewayAdapter().verify_webhook_signature(
            raw_body=raw_body,
            provided_signature=provided_signature,
            webhook_secret=secret,
        ):
            raise ForbiddenError("Invalid payment gateway webhook signature.")

        existing_evt = await db.scalar(
            select(PaymentWebhookEvent).where(
                PaymentWebhookEvent.tenant_id == tenant_id,
                PaymentWebhookEvent.provider_code == code,
                PaymentWebhookEvent.provider_event_id == payload.provider_event_id,
            )
        )
        if existing_evt:
            return {
                "status": "REPLAY_IGNORED",
                "provider_event_id": existing_evt.provider_event_id,
                "payment_id": str(existing_evt.payment_id) if existing_evt.payment_id else None,
            }

        actor_id = cfg.created_by
        if actor_id is None:
            raise ValidationError("Gateway configuration missing responsible actor reference.")

        allocs = (
            [PaymentAllocationInput(invoice_id=payload.invoice_id, allocated_amount=payload.amount)]
            if payload.invoice_id
            else []
        )
        pay_res = await PaymentService.record_payment(
            db,
            tenant_id,
            actor_id,
            PaymentCreateRequest(
                customer_id=payload.customer_id,
                primary_invoice_id=payload.invoice_id,
                amount=payload.amount,
                payment_method_code=payload.payment_method_code,
                payment_reference=payload.payment_reference,
                is_advance=payload.invoice_id is None,
                allocations=allocs,
                idempotency_key=f"GW:{code}:{payload.provider_event_id}",
            ),
            from_gateway_webhook=True,
        )

        evt = PaymentWebhookEvent(
            tenant_id=tenant_id,
            provider_code=code,
            provider_event_id=payload.provider_event_id,
            signature_verified=True,
            payload_hash_sha256=hashlib.sha256(raw_body).hexdigest(),
            processing_status="PROCESSED",
            payment_id=pay_res.id,
        )
        db.add(evt)
        await db.flush()
        return {
            "status": "PROCESSED",
            "provider_event_id": evt.provider_event_id,
            "payment_id": str(pay_res.id),
            "receipt_number": pay_res.receipt.receipt_number if pay_res.receipt else None,
        }
