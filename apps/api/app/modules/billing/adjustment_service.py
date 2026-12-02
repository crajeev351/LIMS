"""Module 9 Part L9.10 — Credit Notes, Debit Notes & Refunds Service."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.billing.adjustment_schemas import (
    CreditDebitNoteCreateRequest,
    CreditNoteResponse,
    DebitNoteResponse,
    NoteLineInput,
    RefundCreateRequest,
    RefundResponse,
)
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.document_utils import (
    generate_pdf_bytes_from_html,
    get_document_label,
    get_tenant_local_today_and_currency,
    render_and_store_financial_pdf,
    render_financial_document_html,
    resolve_customer_and_state,
    validate_workflow_transition,
)
from app.modules.billing.models_config import PaymentMethodConfig, ServicePricingSnapshot
from app.modules.billing.models_ledger import (
    CreditNote,
    CreditNoteItem,
    CustomerLedgerEntry,
    DebitNote,
    DebitNoteItem,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
    Refund,
)
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.billing.tax_schemas import TaxCalculationLineInput, TaxCalculationRequest
from app.modules.billing.tax_service import TaxEngineService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.scheduling.models import ReasonCatalogue

_ZERO = Decimal("0.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class AdjustmentAndRefundService:
    """Controlled Credit Notes, Debit Notes & Payment Refunds with GST & Approval Engine."""

    # ------------------------------------------------------------------
    # Shared Internal Helpers (Zero Duplication)
    # ------------------------------------------------------------------
    @staticmethod
    async def _validate_reason(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        category: str,
        reason_id: uuid.UUID | None,
        reason_text: str,
    ) -> None:
        if reason_id is None:
            return
        reason = await db.scalar(
            select(ReasonCatalogue).where(
                ReasonCatalogue.id == reason_id,
                ReasonCatalogue.is_active.is_(True),
                or_(ReasonCatalogue.tenant_id == tenant_id, ReasonCatalogue.tenant_id.is_(None)),
            )
        )
        if not reason:
            raise ValidationError(f"Configured reason '{reason_id}' was not found or is inactive.")
        if reason.category.strip().upper() != category.strip().upper():
            raise ValidationError(
                f"Reason '{reason.code}' belongs to category '{reason.category}', expected '{category}'."
            )
        if reason.requires_explanation and len(reason_text.strip()) < 3:
            raise ValidationError(
                f"Reason '{reason.code}' requires an explicit written explanation."
            )

    @staticmethod
    async def _get_locked_active_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
    ) -> Invoice:
        inv = (
            await db.execute(
                select(Invoice)
                .options(selectinload(Invoice.items))
                .where(Invoice.tenant_id == tenant_id, Invoice.id == invoice_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not inv:
            raise NotFoundError(f"Original invoice '{invoice_id}' was not found.")
        if not inv.is_locked or inv.cancelled_at is not None:
            raise ValidationError(
                "Credit and debit notes can only be linked to active issued (non-cancelled) tax invoices."
            )
        return inv

    @staticmethod
    async def _compute_note_tax_and_lines(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        orig_invoice: Invoice,
        as_of_date: date,
        lines_in: list[NoteLineInput],
    ) -> tuple[Decimal, Decimal, Decimal, dict[str, Any], list[dict[str, Any]]]:
        orig_item_map: dict[uuid.UUID, InvoiceItem] = {it.id: it for it in orig_invoice.items}
        snap_ids = [it.pricing_snapshot_id for it in orig_invoice.items if it.pricing_snapshot_id]
        snap_tax_map: dict[uuid.UUID, uuid.UUID] = {}
        if snap_ids:
            snap_rows = (
                await db.execute(
                    select(
                        ServicePricingSnapshot.id, ServicePricingSnapshot.tax_configuration_id
                    ).where(
                        ServicePricingSnapshot.tenant_id == tenant_id,
                        ServicePricingSnapshot.id.in_(snap_ids),
                    )
                )
            ).all()
            for sid, tid in snap_rows:
                if tid is not None:
                    snap_tax_map[sid] = tid

        default_tax_cfg_id: uuid.UUID | None = None
        for orig_it in orig_invoice.items:
            raw_tid = (orig_it.tax_snapshot_json or {}).get("tax_configuration_id")
            if raw_tid:
                default_tax_cfg_id = uuid.UUID(str(raw_tid))
                break
            if orig_it.pricing_snapshot_id and orig_it.pricing_snapshot_id in snap_tax_map:
                default_tax_cfg_id = snap_tax_map[orig_it.pricing_snapshot_id]
                break

        tax_inputs: list[TaxCalculationLineInput] = []
        prepared_meta: list[dict[str, Any]] = []
        for idx, line in enumerate(lines_in):
            orig_item: InvoiceItem | None = None
            if line.original_invoice_item_id is not None:
                orig_item = orig_item_map.get(line.original_invoice_item_id)
                if orig_item is None:
                    raise ValidationError(
                        f"Invoice item '{line.original_invoice_item_id}' does not belong to invoice '{orig_invoice.invoice_number or orig_invoice.id}'."
                    )
            tax_cfg_id = line.tax_configuration_id
            if tax_cfg_id is None and orig_item is not None:
                raw_cfg = (orig_item.tax_snapshot_json or {}).get("tax_configuration_id")
                if raw_cfg:
                    tax_cfg_id = uuid.UUID(str(raw_cfg))
                elif (
                    orig_item.pricing_snapshot_id and orig_item.pricing_snapshot_id in snap_tax_map
                ):
                    tax_cfg_id = snap_tax_map[orig_item.pricing_snapshot_id]
            if tax_cfg_id is None:
                tax_cfg_id = default_tax_cfg_id

            hsn_sac_id = line.hsn_sac_id
            if hsn_sac_id is None and orig_item is not None:
                raw_hsn = (orig_item.tax_snapshot_json or {}).get("hsn_sac_id")
                if raw_hsn:
                    hsn_sac_id = uuid.UUID(str(raw_hsn))

            line_taxable = _q2(line.quantity * line.unit_rate)
            tax_inputs.append(
                TaxCalculationLineInput(
                    line_reference=f"NOTE-{idx + 1}",
                    taxable_value=line_taxable,
                    tax_configuration_id=tax_cfg_id,
                    hsn_sac_id=hsn_sac_id,
                    override_supply_category=orig_invoice.supply_category,
                )
            )
            prepared_meta.append(
                {
                    "original_invoice_item_id": line.original_invoice_item_id,
                    "description": line.description.strip(),
                    "quantity": line.quantity,
                    "unit_rate": _q2(line.unit_rate),
                }
            )

        tax_res = await TaxEngineService.calculate_tax(
            db,
            tenant_id,
            TaxCalculationRequest(
                customer_id=orig_invoice.customer_id,
                as_of_date=as_of_date,
                place_of_supply_state_code=orig_invoice.place_of_supply_state_code,
                override_supply_category=orig_invoice.supply_category,
                is_reverse_charge=orig_invoice.is_reverse_charge,
                lines=tax_inputs,
            ),
        )

        merged_lines: list[dict[str, Any]] = []
        for meta, calc_line in zip(prepared_meta, tax_res.lines, strict=True):
            merged_lines.append(
                {
                    **meta,
                    "hsn_sac_code": calc_line.hsn_sac_code,
                    "taxable_value": calc_line.taxable_value,
                    "tax_amount": calc_line.tax_amount,
                    "line_total": calc_line.line_total,
                }
            )

        breakup_json: dict[str, Any] = {
            "supply_category": tax_res.supply_category,
            "is_reverse_charge": tax_res.is_reverse_charge,
            "cgst_amount": str(tax_res.cgst_amount),
            "sgst_amount": str(tax_res.sgst_amount),
            "igst_amount": str(tax_res.igst_amount),
            "cess_amount": str(tax_res.cess_amount),
            "round_off_amount": str(tax_res.round_off_amount),
            "component_totals": {k: str(v) for k, v in tax_res.component_totals.items()},
        }
        return (
            tax_res.taxable_subtotal,
            tax_res.total_tax_amount,
            tax_res.grand_total,
            breakup_json,
            merged_lines,
        )

    @staticmethod
    async def _remaining_creditable_balance_locked(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        orig_invoice: Invoice,
        *,
        exclude_credit_note_id: uuid.UUID | None = None,
    ) -> Decimal:
        issued_debits = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(DebitNote.total_amount), _ZERO)).where(
                        DebitNote.tenant_id == tenant_id,
                        DebitNote.original_invoice_id == orig_invoice.id,
                        DebitNote.is_locked.is_(True),
                    )
                )
            )
        )
        paid_allocs = Decimal(
            str(
                await db.scalar(
                    select(
                        func.coalesce(func.sum(PaymentAllocation.allocated_amount), _ZERO)
                    ).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.invoice_id == orig_invoice.id,
                        PaymentAllocation.is_reversed.is_(False),
                    )
                )
            )
        )
        cn_filters = [
            CreditNote.tenant_id == tenant_id,
            CreditNote.original_invoice_id == orig_invoice.id,
            CreditNote.status != "REJECTED",
        ]
        if exclude_credit_note_id is not None:
            cn_filters.append(CreditNote.id != exclude_credit_note_id)

        non_rejected_credits = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(CreditNote.total_amount), _ZERO)).where(
                        *cn_filters
                    )
                )
            )
        )
        return _q2(
            max(
                _ZERO,
                orig_invoice.total_amount + issued_debits - paid_allocs - non_rejected_credits,
            )
        )

    @staticmethod
    async def _render_note_pdf_internal(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        label_code: str,
        doc_number: str,
        note_date: date,
        orig_invoice_number: str,
        customer_id: uuid.UUID,
        currency_code: str,
        taxable_amount: Decimal,
        tax_amount: Decimal,
        total_amount: Decimal,
        items: list[CreditNoteItem] | list[DebitNoteItem],
        category: str,
        upload: bool = True,
    ) -> tuple[str | None, bytes]:
        title_lbl = await get_document_label(db, tenant_id, label_code)
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, customer_id)
        html_str = render_financial_document_html(
            document_title=title_lbl.label_text,
            mandatory_notice=f"Adjustment against Tax Invoice {orig_invoice_number}",
            doc_number=doc_number,
            doc_date=note_date.isoformat(),
            secondary_date_label="Original Invoice",
            secondary_date_value=orig_invoice_number,
            customer_name=customer.billing_name or customer.name,
            customer_address=customer.billing_address,
            currency_code=currency_code,
            items=[
                {
                    "description": it.description,
                    "hsn_sac_code": None,
                    "quantity": it.quantity,
                    "unit_rate": it.unit_rate,
                    "taxable_value": it.taxable_value,
                    "tax_amount": it.tax_amount,
                    "line_total": it.line_total,
                }
                for it in items
            ],
            subtotal_amount=taxable_amount,
            discount_amount=_ZERO,
            taxable_amount=taxable_amount,
            tax_amount=tax_amount,
            total_amount=total_amount,
        )
        pdf_bytes = generate_pdf_bytes_from_html(html_str)
        if not upload:
            return None, pdf_bytes
        key, _, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category=category,
            filename=f"{doc_number.replace('/', '_')}.pdf",
            html_content=html_str,
        )
        return key, pdf_bytes

    # ------------------------------------------------------------------
    # Credit Notes (Downward Adjustments)
    # ------------------------------------------------------------------
    @staticmethod
    async def create_credit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CreditDebitNoteCreateRequest,
    ) -> CreditNoteResponse:
        orig_inv = await AdjustmentAndRefundService._get_locked_active_invoice(
            db, tenant_id, payload.original_invoice_id
        )
        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        note_date = payload.note_date or local_today
        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, note_date, "CREDIT_NOTE"
        )
        await AdjustmentAndRefundService._validate_reason(
            db, tenant_id, "CREDIT_NOTE", payload.reason_id, payload.reason_text
        )

        (
            taxable_amt,
            tax_amt,
            total_amt,
            breakup_json,
            line_rows,
        ) = await AdjustmentAndRefundService._compute_note_tax_and_lines(
            db, tenant_id, orig_inv, note_date, payload.lines
        )
        if total_amt <= _ZERO:
            raise ValidationError("Credit note total_amount must be greater than zero.")

        rem_cap = await AdjustmentAndRefundService._remaining_creditable_balance_locked(
            db, tenant_id, orig_inv
        )
        if total_amt > rem_cap:
            raise ConflictError(
                f"Credit note amount ({total_amt}) exceeds invoice remaining creditable balance ({rem_cap})."
            )

        note = CreditNote(
            tenant_id=tenant_id,
            credit_note_date=note_date,
            original_invoice_id=orig_inv.id,
            customer_id=orig_inv.customer_id,
            reason_id=payload.reason_id,
            reason_text=payload.reason_text.strip(),
            currency_code=orig_inv.currency_code,
            taxable_amount=taxable_amt,
            tax_amount=tax_amt,
            total_amount=total_amt,
            tax_breakup_json=breakup_json,
            status="DRAFT",
            is_locked=False,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(note)
        await db.flush()

        for row in line_rows:
            db.add(
                CreditNoteItem(
                    tenant_id=tenant_id,
                    credit_note_id=note.id,
                    original_invoice_item_id=row["original_invoice_item_id"],
                    description=row["description"],
                    quantity=row["quantity"],
                    unit_rate=row["unit_rate"],
                    taxable_value=row["taxable_value"],
                    tax_amount=row["tax_amount"],
                    line_total=row["line_total"],
                    created_by=user_id,
                    updated_by=user_id,
                )
            )
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CREDIT_NOTE",
            entity_id=note.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"total_amount": str(note.total_amount), "status": note.status},
            change_reason=note.reason_text,
        )

        if payload.submit_for_approval:
            return await AdjustmentAndRefundService.submit_credit_note(
                db, tenant_id, note.id, user_id
            )
        return await AdjustmentAndRefundService.get_credit_note(db, tenant_id, note.id)

    @staticmethod
    async def submit_credit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        credit_note_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> CreditNoteResponse:
        note = (
            await db.execute(
                select(CreditNote)
                .options(selectinload(CreditNote.items))
                .where(CreditNote.tenant_id == tenant_id, CreditNote.id == credit_note_id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Credit note '{credit_note_id}' was not found.")

        await validate_workflow_transition(
            db, tenant_id, "CREDIT_NOTE", note.status, "PENDING_APPROVAL"
        )
        orig_inv = await AdjustmentAndRefundService._get_locked_active_invoice(
            db, tenant_id, note.original_invoice_id
        )
        rem_cap = await AdjustmentAndRefundService._remaining_creditable_balance_locked(
            db, tenant_id, orig_inv, exclude_credit_note_id=note.id
        )
        if note.total_amount > rem_cap:
            raise ConflictError(
                f"Credit note amount ({note.total_amount}) exceeds remaining creditable balance ({rem_cap})."
            )

        req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="CREDIT_NOTE",
            subject_id=note.id,
            requested_by_user_id=user_id,
            amount=note.total_amount,
            reason=note.reason_text,
        )
        note.status = "PENDING_APPROVAL"
        note.approval_request_id = req.id
        note.updated_by = user_id
        await db.flush()
        return await AdjustmentAndRefundService.get_credit_note(db, tenant_id, note.id)

    @staticmethod
    async def decide_credit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        credit_note_id: uuid.UUID,
        approver_user_id: uuid.UUID,
        decision: str,
        reason: str | None = None,
    ) -> CreditNoteResponse:
        note = (
            await db.execute(
                select(CreditNote)
                .options(selectinload(CreditNote.items))
                .where(CreditNote.tenant_id == tenant_id, CreditNote.id == credit_note_id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Credit note '{credit_note_id}' was not found.")
        if note.is_locked:
            raise ForbiddenError("Issued or rejected credit note is immutable.")
        if note.approval_request_id is None:
            raise ValidationError("Credit note must be submitted for approval before decision.")

        normalized = "APPROVED" if decision.strip().upper() == "APPROVE" else "REJECTED"
        req = await BillingApprovalService.decide_approval(
            db,
            tenant_id,
            approval_request_id=note.approval_request_id,
            actor_user_id=approver_user_id,
            decision=normalized,
            remarks=reason,
        )

        if req.status == "REJECTED":
            await validate_workflow_transition(
                db,
                tenant_id,
                "CREDIT_NOTE",
                note.status,
                "REJECTED",
                reason=reason or note.reason_text,
            )
            note.status = "REJECTED"
            note.updated_by = approver_user_id
            await db.flush()
        elif req.status == "APPROVED":
            await validate_workflow_transition(db, tenant_id, "CREDIT_NOTE", note.status, "ISSUED")
            await FinancialPeriodService.ensure_date_in_open_period(
                db, tenant_id, note.credit_note_date, "CREDIT_NOTE"
            )
            orig_inv = await AdjustmentAndRefundService._get_locked_active_invoice(
                db, tenant_id, note.original_invoice_id
            )
            rem_cap = await AdjustmentAndRefundService._remaining_creditable_balance_locked(
                db, tenant_id, orig_inv, exclude_credit_note_id=note.id
            )
            if note.total_amount > rem_cap:
                raise ConflictError(
                    f"Credit note amount ({note.total_amount}) exceeds remaining creditable balance ({rem_cap})."
                )

            alloc = await NumberingService.allocate_next_number(
                db,
                tenant_id,
                NumberingEntityType.CREDIT_NOTE.value,
                as_of_date=note.credit_note_date,
            )
            pdf_key, _ = await AdjustmentAndRefundService._render_note_pdf_internal(
                db,
                tenant_id,
                label_code="CREDIT_NOTE_TITLE",
                doc_number=alloc.formatted_number,
                note_date=note.credit_note_date,
                orig_invoice_number=orig_inv.invoice_number or orig_inv.draft_reference,
                customer_id=note.customer_id,
                currency_code=note.currency_code,
                taxable_amount=note.taxable_amount,
                tax_amount=note.tax_amount,
                total_amount=note.total_amount,
                items=note.items,
                category="credit-notes",
            )
            note.credit_note_number = alloc.formatted_number
            note.pdf_file_key = pdf_key
            note.status = "ISSUED"
            note.issued_at = datetime.now(UTC)
            note.is_locked = True
            note.updated_by = approver_user_id
            await db.flush()

            db.add(
                CustomerLedgerEntry(
                    tenant_id=tenant_id,
                    customer_id=note.customer_id,
                    transaction_date=note.credit_note_date,
                    entry_type="CREDIT_NOTE",
                    source_entity_type="CREDIT_NOTE",
                    source_entity_id=note.id,
                    source_document_number=note.credit_note_number,
                    particulars=f"Credit Note {note.credit_note_number} against {orig_inv.invoice_number or orig_inv.draft_reference}: {note.reason_text}",
                    currency_code=note.currency_code,
                    debit_amount=_ZERO,
                    credit_amount=note.total_amount,
                    posted_by_user_id=approver_user_id,
                )
            )
            await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="CREDIT_NOTE",
            entity_id=note.id,
            action=normalized,
            changed_by_user_id=approver_user_id,
            after_state={
                "status": note.status,
                "credit_note_number": note.credit_note_number,
                "total_amount": str(note.total_amount),
            },
            change_reason=reason,
        )
        if note.status == "ISSUED":
            from app.modules.billing.document_utils import emit_billing_lifecycle_event

            await emit_billing_lifecycle_event(
                db,
                tenant_id,
                event_code="CREDIT_DEBIT_NOTE_APPROVED",
                entity_type="CREDIT_NOTE",
                entity_id=note.id,
                customer_id=note.customer_id,
                actor_user_id=approver_user_id,
                context_data={
                    "document_type": "Credit Note",
                    "document_number": note.credit_note_number or "",
                    "currency_code": note.currency_code,
                    "total_amount": str(note.total_amount),
                    "invoice_number": orig_inv.invoice_number or orig_inv.draft_reference,
                    "internal_notes": reason or "",
                },
            )
        return await AdjustmentAndRefundService.get_credit_note(db, tenant_id, note.id)

    @staticmethod
    async def get_credit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        credit_note_id: uuid.UUID,
    ) -> CreditNoteResponse:
        note = (
            await db.execute(
                select(CreditNote)
                .options(selectinload(CreditNote.items))
                .where(CreditNote.tenant_id == tenant_id, CreditNote.id == credit_note_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Credit note '{credit_note_id}' was not found.")
        return CreditNoteResponse.model_validate(note)

    @staticmethod
    async def list_credit_notes(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        original_invoice_id: uuid.UUID | None = None,
    ) -> list[CreditNoteResponse]:
        stmt = (
            select(CreditNote)
            .options(selectinload(CreditNote.items))
            .where(CreditNote.tenant_id == tenant_id)
        )
        if customer_id is not None:
            stmt = stmt.where(CreditNote.customer_id == customer_id)
        if original_invoice_id is not None:
            stmt = stmt.where(CreditNote.original_invoice_id == original_invoice_id)
        rows = list((await db.scalars(stmt.order_by(CreditNote.created_at.desc()))).all())
        return [CreditNoteResponse.model_validate(r) for r in rows]

    @staticmethod
    async def download_credit_note_pdf(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        credit_note_id: uuid.UUID,
    ) -> tuple[bytes, str]:
        note = (
            await db.execute(
                select(CreditNote)
                .options(selectinload(CreditNote.items))
                .where(CreditNote.tenant_id == tenant_id, CreditNote.id == credit_note_id)
            )
        ).scalar_one_or_none()
        if not note or not note.credit_note_number:
            raise NotFoundError("Issued credit note PDF is not available.")
        orig_inv = await db.scalar(
            select(Invoice).where(
                Invoice.tenant_id == tenant_id, Invoice.id == note.original_invoice_id
            )
        )
        _, pdf_bytes = await AdjustmentAndRefundService._render_note_pdf_internal(
            db,
            tenant_id,
            label_code="CREDIT_NOTE_TITLE",
            doc_number=note.credit_note_number,
            note_date=note.credit_note_date,
            orig_invoice_number=(
                (orig_inv.invoice_number or orig_inv.draft_reference) if orig_inv else "-"
            ),
            customer_id=note.customer_id,
            currency_code=note.currency_code,
            taxable_amount=note.taxable_amount,
            tax_amount=note.tax_amount,
            total_amount=note.total_amount,
            items=note.items,
            category="credit-notes",
            upload=False,
        )
        return pdf_bytes, f"{note.credit_note_number.replace('/', '_')}.pdf"

    # ------------------------------------------------------------------
    # Debit Notes (Upward Adjustments)
    # ------------------------------------------------------------------
    @staticmethod
    async def create_debit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: CreditDebitNoteCreateRequest,
    ) -> DebitNoteResponse:
        orig_inv = await AdjustmentAndRefundService._get_locked_active_invoice(
            db, tenant_id, payload.original_invoice_id
        )
        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        note_date = payload.note_date or local_today
        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, note_date, "DEBIT_NOTE"
        )
        await AdjustmentAndRefundService._validate_reason(
            db, tenant_id, "DEBIT_NOTE", payload.reason_id, payload.reason_text
        )

        (
            taxable_amt,
            tax_amt,
            total_amt,
            breakup_json,
            line_rows,
        ) = await AdjustmentAndRefundService._compute_note_tax_and_lines(
            db, tenant_id, orig_inv, note_date, payload.lines
        )
        if total_amt <= _ZERO:
            raise ValidationError("Debit note total_amount must be greater than zero.")

        note = DebitNote(
            tenant_id=tenant_id,
            debit_note_date=note_date,
            original_invoice_id=orig_inv.id,
            customer_id=orig_inv.customer_id,
            reason_id=payload.reason_id,
            reason_text=payload.reason_text.strip(),
            currency_code=orig_inv.currency_code,
            taxable_amount=taxable_amt,
            tax_amount=tax_amt,
            total_amount=total_amt,
            tax_breakup_json=breakup_json,
            status="DRAFT",
            is_locked=False,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(note)
        await db.flush()

        for row in line_rows:
            db.add(
                DebitNoteItem(
                    tenant_id=tenant_id,
                    debit_note_id=note.id,
                    original_invoice_item_id=row["original_invoice_item_id"],
                    description=row["description"],
                    quantity=row["quantity"],
                    unit_rate=row["unit_rate"],
                    taxable_value=row["taxable_value"],
                    tax_amount=row["tax_amount"],
                    line_total=row["line_total"],
                    created_by=user_id,
                    updated_by=user_id,
                )
            )
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DEBIT_NOTE",
            entity_id=note.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"total_amount": str(note.total_amount), "status": note.status},
            change_reason=note.reason_text,
        )

        if payload.submit_for_approval:
            return await AdjustmentAndRefundService.submit_debit_note(
                db, tenant_id, note.id, user_id
            )
        return await AdjustmentAndRefundService.get_debit_note(db, tenant_id, note.id)

    @staticmethod
    async def submit_debit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        debit_note_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> DebitNoteResponse:
        note = (
            await db.execute(
                select(DebitNote)
                .options(selectinload(DebitNote.items))
                .where(DebitNote.tenant_id == tenant_id, DebitNote.id == debit_note_id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Debit note '{debit_note_id}' was not found.")

        await validate_workflow_transition(
            db, tenant_id, "DEBIT_NOTE", note.status, "PENDING_APPROVAL"
        )
        req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="DEBIT_NOTE",
            subject_id=note.id,
            requested_by_user_id=user_id,
            amount=note.total_amount,
            reason=note.reason_text,
        )
        note.status = "PENDING_APPROVAL"
        note.approval_request_id = req.id
        note.updated_by = user_id
        await db.flush()
        return await AdjustmentAndRefundService.get_debit_note(db, tenant_id, note.id)

    @staticmethod
    async def decide_debit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        debit_note_id: uuid.UUID,
        approver_user_id: uuid.UUID,
        decision: str,
        reason: str | None = None,
    ) -> DebitNoteResponse:
        note = (
            await db.execute(
                select(DebitNote)
                .options(selectinload(DebitNote.items))
                .where(DebitNote.tenant_id == tenant_id, DebitNote.id == debit_note_id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Debit note '{debit_note_id}' was not found.")
        if note.is_locked:
            raise ForbiddenError("Issued or rejected debit note is immutable.")
        if note.approval_request_id is None:
            raise ValidationError("Debit note must be submitted for approval before decision.")

        normalized = "APPROVED" if decision.strip().upper() == "APPROVE" else "REJECTED"
        req = await BillingApprovalService.decide_approval(
            db,
            tenant_id,
            approval_request_id=note.approval_request_id,
            actor_user_id=approver_user_id,
            decision=normalized,
            remarks=reason,
        )

        if req.status == "REJECTED":
            await validate_workflow_transition(
                db,
                tenant_id,
                "DEBIT_NOTE",
                note.status,
                "REJECTED",
                reason=reason or note.reason_text,
            )
            note.status = "REJECTED"
            note.updated_by = approver_user_id
            await db.flush()
        elif req.status == "APPROVED":
            await validate_workflow_transition(db, tenant_id, "DEBIT_NOTE", note.status, "ISSUED")
            await FinancialPeriodService.ensure_date_in_open_period(
                db, tenant_id, note.debit_note_date, "DEBIT_NOTE"
            )
            orig_inv = await AdjustmentAndRefundService._get_locked_active_invoice(
                db, tenant_id, note.original_invoice_id
            )
            alloc = await NumberingService.allocate_next_number(
                db,
                tenant_id,
                NumberingEntityType.DEBIT_NOTE.value,
                as_of_date=note.debit_note_date,
            )
            pdf_key, _ = await AdjustmentAndRefundService._render_note_pdf_internal(
                db,
                tenant_id,
                label_code="DEBIT_NOTE_TITLE",
                doc_number=alloc.formatted_number,
                note_date=note.debit_note_date,
                orig_invoice_number=orig_inv.invoice_number or orig_inv.draft_reference,
                customer_id=note.customer_id,
                currency_code=note.currency_code,
                taxable_amount=note.taxable_amount,
                tax_amount=note.tax_amount,
                total_amount=note.total_amount,
                items=note.items,
                category="debit-notes",
            )
            note.debit_note_number = alloc.formatted_number
            note.pdf_file_key = pdf_key
            note.status = "ISSUED"
            note.issued_at = datetime.now(UTC)
            note.is_locked = True
            note.updated_by = approver_user_id
            await db.flush()

            db.add(
                CustomerLedgerEntry(
                    tenant_id=tenant_id,
                    customer_id=note.customer_id,
                    transaction_date=note.debit_note_date,
                    entry_type="DEBIT_NOTE",
                    source_entity_type="DEBIT_NOTE",
                    source_entity_id=note.id,
                    source_document_number=note.debit_note_number,
                    particulars=f"Debit Note {note.debit_note_number} against {orig_inv.invoice_number or orig_inv.draft_reference}: {note.reason_text}",
                    currency_code=note.currency_code,
                    debit_amount=note.total_amount,
                    credit_amount=_ZERO,
                    posted_by_user_id=approver_user_id,
                )
            )
            await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="DEBIT_NOTE",
            entity_id=note.id,
            action=normalized,
            changed_by_user_id=approver_user_id,
            after_state={
                "status": note.status,
                "debit_note_number": note.debit_note_number,
                "total_amount": str(note.total_amount),
            },
            change_reason=reason,
        )
        if note.status == "ISSUED":
            from app.modules.billing.document_utils import emit_billing_lifecycle_event

            await emit_billing_lifecycle_event(
                db,
                tenant_id,
                event_code="CREDIT_DEBIT_NOTE_APPROVED",
                entity_type="DEBIT_NOTE",
                entity_id=note.id,
                customer_id=note.customer_id,
                actor_user_id=approver_user_id,
                context_data={
                    "document_type": "Debit Note",
                    "document_number": note.debit_note_number or "",
                    "currency_code": note.currency_code,
                    "total_amount": str(note.total_amount),
                    "invoice_number": orig_inv.invoice_number or orig_inv.draft_reference,
                    "internal_notes": reason or "",
                },
            )
        return await AdjustmentAndRefundService.get_debit_note(db, tenant_id, note.id)

    @staticmethod
    async def get_debit_note(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        debit_note_id: uuid.UUID,
    ) -> DebitNoteResponse:
        note = (
            await db.execute(
                select(DebitNote)
                .options(selectinload(DebitNote.items))
                .where(DebitNote.tenant_id == tenant_id, DebitNote.id == debit_note_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if not note:
            raise NotFoundError(f"Debit note '{debit_note_id}' was not found.")
        return DebitNoteResponse.model_validate(note)

    @staticmethod
    async def list_debit_notes(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        original_invoice_id: uuid.UUID | None = None,
    ) -> list[DebitNoteResponse]:
        stmt = (
            select(DebitNote)
            .options(selectinload(DebitNote.items))
            .where(DebitNote.tenant_id == tenant_id)
        )
        if customer_id is not None:
            stmt = stmt.where(DebitNote.customer_id == customer_id)
        if original_invoice_id is not None:
            stmt = stmt.where(DebitNote.original_invoice_id == original_invoice_id)
        rows = list((await db.scalars(stmt.order_by(DebitNote.created_at.desc()))).all())
        return [DebitNoteResponse.model_validate(r) for r in rows]

    @staticmethod
    async def download_debit_note_pdf(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        debit_note_id: uuid.UUID,
    ) -> tuple[bytes, str]:
        note = (
            await db.execute(
                select(DebitNote)
                .options(selectinload(DebitNote.items))
                .where(DebitNote.tenant_id == tenant_id, DebitNote.id == debit_note_id)
            )
        ).scalar_one_or_none()
        if not note or not note.debit_note_number:
            raise NotFoundError("Issued debit note PDF is not available.")
        orig_inv = await db.scalar(
            select(Invoice).where(
                Invoice.tenant_id == tenant_id, Invoice.id == note.original_invoice_id
            )
        )
        _, pdf_bytes = await AdjustmentAndRefundService._render_note_pdf_internal(
            db,
            tenant_id,
            label_code="DEBIT_NOTE_TITLE",
            doc_number=note.debit_note_number,
            note_date=note.debit_note_date,
            orig_invoice_number=(
                (orig_inv.invoice_number or orig_inv.draft_reference) if orig_inv else "-"
            ),
            customer_id=note.customer_id,
            currency_code=note.currency_code,
            taxable_amount=note.taxable_amount,
            tax_amount=note.tax_amount,
            total_amount=note.total_amount,
            items=note.items,
            category="debit-notes",
            upload=False,
        )
        return pdf_bytes, f"{note.debit_note_number.replace('/', '_')}.pdf"

    # ------------------------------------------------------------------
    # Refunds (Linked to Verified Payments + Approval Engine + SoD)
    # ------------------------------------------------------------------
    @staticmethod
    async def _refundable_payment_balance_locked(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        pay: Payment,
        *,
        exclude_refund_id: uuid.UUID | None = None,
    ) -> Decimal:
        allocated_sum = Decimal(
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
        ref_filters = [
            Refund.tenant_id == tenant_id,
            Refund.original_payment_id == pay.id,
            Refund.status != "REJECTED",
        ]
        if exclude_refund_id is not None:
            ref_filters.append(Refund.id != exclude_refund_id)
        existing_refs = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(Refund.refund_amount), _ZERO)).where(*ref_filters)
                )
            )
        )
        return _q2(max(_ZERO, pay.amount - allocated_sum - existing_refs))

    @staticmethod
    async def create_refund(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: RefundCreateRequest,
    ) -> RefundResponse:
        clean_idem = payload.idempotency_key.strip() if payload.idempotency_key else None
        if clean_idem:
            existing = await db.scalar(
                select(Refund).where(
                    Refund.tenant_id == tenant_id,
                    Refund.idempotency_key == clean_idem,
                )
            )
            if existing:
                return RefundResponse.model_validate(existing)

        pay = (
            await db.execute(
                select(Payment)
                .where(Payment.tenant_id == tenant_id, Payment.id == payload.original_payment_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not pay:
            raise NotFoundError(f"Payment '{payload.original_payment_id}' was not found.")
        if pay.status not in ("VERIFIED", "PARTIALLY_REFUNDED"):
            raise ValidationError(
                f"Refunds are allowed only on VERIFIED or PARTIALLY_REFUNDED payments (current: '{pay.status}')."
            )

        method_code = payload.refund_method_code.strip().upper()
        method_cfg = await db.scalar(
            select(PaymentMethodConfig).where(
                PaymentMethodConfig.code == method_code,
                PaymentMethodConfig.is_active.is_(True),
                or_(
                    PaymentMethodConfig.tenant_id == tenant_id,
                    PaymentMethodConfig.tenant_id.is_(None),
                ),
            )
        )
        if not method_cfg:
            raise ValidationError(f"Refund method '{method_code}' is not configured or active.")

        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        ref_date = payload.refund_date or local_today
        await FinancialPeriodService.ensure_date_in_open_period(db, tenant_id, ref_date, "REFUND")
        await AdjustmentAndRefundService._validate_reason(
            db, tenant_id, "REFUND", payload.reason_id, payload.reason_text
        )

        refundable_cap = await AdjustmentAndRefundService._refundable_payment_balance_locked(
            db, tenant_id, pay
        )
        req_amt = _q2(payload.refund_amount)
        if req_amt > refundable_cap:
            raise ConflictError(
                f"Refund amount ({req_amt}) exceeds unallocated refundable payment balance ({refundable_cap})."
            )

        refund = Refund(
            tenant_id=tenant_id,
            customer_id=pay.customer_id,
            original_payment_id=pay.id,
            refund_date=ref_date,
            refund_amount=req_amt,
            refund_method_code=method_code,
            reason_id=payload.reason_id,
            reason_text=payload.reason_text.strip(),
            convert_to_customer_credit=payload.convert_to_customer_credit,
            supporting_attachment_key=payload.supporting_attachment_key,
            status="REQUESTED",
            idempotency_key=clean_idem,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(refund)
        await db.flush()

        approval_req = await BillingApprovalService.submit_approval(
            db,
            tenant_id,
            subject_type="REFUND",
            subject_id=refund.id,
            requested_by_user_id=user_id,
            amount=refund.refund_amount,
            reason=refund.reason_text,
        )
        refund.approval_request_id = approval_req.id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REFUND",
            entity_id=refund.id,
            action="REQUEST",
            changed_by_user_id=user_id,
            after_state={
                "refund_amount": str(refund.refund_amount),
                "convert_to_customer_credit": refund.convert_to_customer_credit,
                "status": refund.status,
            },
            change_reason=refund.reason_text,
        )
        return RefundResponse.model_validate(refund)

    @staticmethod
    async def decide_refund(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        refund_id: uuid.UUID,
        approver_user_id: uuid.UUID,
        decision: str,
        *,
        reason: str | None = None,
        auto_process: bool = False,
    ) -> RefundResponse:
        refund = (
            await db.execute(
                select(Refund)
                .where(Refund.tenant_id == tenant_id, Refund.id == refund_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not refund:
            raise NotFoundError(f"Refund '{refund_id}' was not found.")
        if refund.status != "REQUESTED":
            raise ConflictError(f"Refund is already '{refund.status}' and cannot be decided again.")
        if refund.approval_request_id is None:
            raise ValidationError("Refund is missing an active approval request.")

        normalized = "APPROVED" if decision.strip().upper() == "APPROVE" else "REJECTED"
        req = await BillingApprovalService.decide_approval(
            db,
            tenant_id,
            approval_request_id=refund.approval_request_id,
            actor_user_id=approver_user_id,
            decision=normalized,
            remarks=reason,
        )

        if req.status == "REJECTED":
            await validate_workflow_transition(
                db,
                tenant_id,
                "REFUND",
                refund.status,
                "REJECTED",
                reason=reason or refund.reason_text,
            )
            refund.status = "REJECTED"
            refund.updated_by = approver_user_id
            await db.flush()
        elif req.status == "APPROVED":
            await validate_workflow_transition(db, tenant_id, "REFUND", refund.status, "APPROVED")
            refund.status = "APPROVED"
            refund.updated_by = approver_user_id
            await db.flush()
            if auto_process:
                return await AdjustmentAndRefundService.process_refund(
                    db, tenant_id, refund.id, approver_user_id
                )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REFUND",
            entity_id=refund.id,
            action=normalized,
            changed_by_user_id=approver_user_id,
            after_state={"status": refund.status},
            change_reason=reason,
        )
        return RefundResponse.model_validate(refund)

    @staticmethod
    async def process_refund(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        refund_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        *,
        supporting_attachment_key: str | None = None,
        remarks: str | None = None,
    ) -> RefundResponse:
        refund = (
            await db.execute(
                select(Refund)
                .where(Refund.tenant_id == tenant_id, Refund.id == refund_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not refund:
            raise NotFoundError(f"Refund '{refund_id}' was not found.")

        await validate_workflow_transition(db, tenant_id, "REFUND", refund.status, "PROCESSED")
        await FinancialPeriodService.ensure_date_in_open_period(
            db, tenant_id, refund.refund_date, "REFUND"
        )

        pay = (
            await db.execute(
                select(Payment)
                .where(Payment.tenant_id == tenant_id, Payment.id == refund.original_payment_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not pay:
            raise NotFoundError("Original payment for refund was not found.")

        refundable_cap = await AdjustmentAndRefundService._refundable_payment_balance_locked(
            db, tenant_id, pay, exclude_refund_id=refund.id
        )
        if refund.refund_amount > refundable_cap:
            raise ConflictError(
                f"Refund amount ({refund.refund_amount}) exceeds unallocated refundable balance ({refundable_cap})."
            )

        # Compute cumulative processed refunds against this payment
        prior_processed = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(Refund.refund_amount), _ZERO)).where(
                        Refund.tenant_id == tenant_id,
                        Refund.original_payment_id == pay.id,
                        Refund.status == "PROCESSED",
                    )
                )
            )
        )
        total_processed = _q2(prior_processed + refund.refund_amount)
        target_payment_status = (
            "REFUNDED" if total_processed >= pay.amount else "PARTIALLY_REFUNDED"
        )
        await validate_workflow_transition(
            db,
            tenant_id,
            "PAYMENT",
            pay.status,
            target_payment_status,
            reason=refund.reason_text,
        )
        pay.status = target_payment_status
        pay.updated_by = actor_user_id

        if refund.convert_to_customer_credit:
            pay.is_advance = True
        else:
            db.add(
                CustomerLedgerEntry(
                    tenant_id=tenant_id,
                    customer_id=refund.customer_id,
                    transaction_date=refund.refund_date,
                    entry_type="REFUND",
                    source_entity_type="REFUND",
                    source_entity_id=refund.id,
                    source_document_number=f"REF-{refund.id.hex[:8].upper()}",
                    particulars=f"Refund ({refund.refund_method_code}): {refund.reason_text}",
                    currency_code=pay.currency_code,
                    debit_amount=refund.refund_amount,
                    credit_amount=_ZERO,
                    posted_by_user_id=actor_user_id,
                )
            )

        voucher_no = f"REF-{refund.id.hex[:8].upper()}"
        title_lbl = await get_document_label(db, tenant_id, "REFUND_VOUCHER_TITLE")
        customer, _, _ = await resolve_customer_and_state(db, tenant_id, refund.customer_id)
        html_str = render_financial_document_html(
            document_title=title_lbl.label_text,
            mandatory_notice=(
                "CONVERTED TO CUSTOMER ADVANCE CREDIT"
                if refund.convert_to_customer_credit
                else None
            ),
            doc_number=voucher_no,
            doc_date=refund.refund_date.isoformat(),
            secondary_date_label="Method",
            secondary_date_value=refund.refund_method_code,
            customer_name=customer.billing_name or customer.name,
            customer_address=customer.billing_address,
            currency_code=pay.currency_code,
            items=[
                {
                    "description": refund.reason_text,
                    "hsn_sac_code": None,
                    "quantity": Decimal("1.000"),
                    "unit_rate": refund.refund_amount,
                    "taxable_value": refund.refund_amount,
                    "tax_amount": _ZERO,
                    "line_total": refund.refund_amount,
                }
            ],
            subtotal_amount=refund.refund_amount,
            discount_amount=_ZERO,
            taxable_amount=refund.refund_amount,
            tax_amount=_ZERO,
            total_amount=refund.refund_amount,
        )
        pdf_key, pdf_sha, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="refunds",
            filename=f"{voucher_no}.pdf",
            html_content=html_str,
        )
        refund.supporting_attachment_key = (
            supporting_attachment_key or refund.supporting_attachment_key or pdf_key
        )
        refund.status = "PROCESSED"
        refund.processed_at = datetime.now(UTC)
        refund.updated_by = actor_user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REFUND",
            entity_id=refund.id,
            action="PROCESS",
            changed_by_user_id=actor_user_id,
            after_state={
                "status": refund.status,
                "payment_status": pay.status,
                "voucher_sha256": pdf_sha,
            },
            change_reason=remarks or refund.reason_text,
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="REFUND_PROCESSED",
            entity_type="REFUND",
            entity_id=refund.id,
            customer_id=refund.customer_id,
            actor_user_id=actor_user_id,
            context_data={
                "document_number": voucher_no,
                "currency_code": pay.currency_code,
                "amount": str(refund.refund_amount),
                "remarks": remarks or "",
            },
        )
        return RefundResponse.model_validate(refund)

    @staticmethod
    async def list_refunds(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
    ) -> list[RefundResponse]:
        stmt = select(Refund).where(Refund.tenant_id == tenant_id)
        if customer_id is not None:
            stmt = stmt.where(Refund.customer_id == customer_id)
        rows = list((await db.scalars(stmt.order_by(Refund.created_at.desc()))).all())
        return [RefundResponse.model_validate(r) for r in rows]
