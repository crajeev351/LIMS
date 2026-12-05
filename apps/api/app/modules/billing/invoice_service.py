"""Module 9 Part L9.7 — GST Tax Invoices, Atomic Idempotent Issuance & Derived Statuses."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.billing.document_utils import (
    get_document_defaults,
    get_document_label,
    get_tenant_local_today_and_currency,
    record_billing_document_delivery,
    render_and_store_financial_pdf,
    render_financial_document_html,
    resolve_customer_and_state,
    validate_workflow_transition,
)
from app.modules.billing.einvoice_adapter import MockEInvoiceAdapter
from app.modules.billing.invoice_schemas import (
    InvoiceCreateDraftRequest,
    InvoiceDraftUpdateRequest,
    InvoiceLineInput,
    InvoiceResponse,
)
from app.modules.billing.models_config import ServicePricingSnapshot
from app.modules.billing.models_ledger import (
    BillingLink,
    CreditNote,
    CustomerLedgerEntry,
    DebitNote,
    Invoice,
    InvoiceItem,
    PaymentAllocation,
)
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.billing.pricing_schemas import PricingPreviewRequest, PricingQuoteLineInput
from app.modules.billing.pricing_service import PricingEngineService
from app.modules.billing.quote_proforma_service import _extract_component_amounts
from app.modules.billing.tax_schemas import (
    EInvoiceIrnRequest,
    TaxCalculationLineInput,
    TaxCalculationRequest,
)
from app.modules.billing.tax_service import TaxEngineService
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService, compute_financial_year
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, PaymentTermMaster
from app.modules.laboratories.models import Laboratory, Tenant

_ZERO = Decimal("0.00")
_Q2 = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_Q2, rounding=ROUND_HALF_UP)


class InvoiceService:
    """Draft assembly, atomic gapless issuance, immutability, derived statuses & delivery."""

    @staticmethod
    async def enrich_invoices(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoices: list[Invoice],
    ) -> list[InvoiceResponse]:
        if not invoices:
            return []
        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        inv_ids = [inv.id for inv in invoices]

        # Preload Invoice.items safely in async context for callers that omit selectinload(Invoice.items)
        unloaded_ids = [inv.id for inv in invoices if "items" in sa_inspect(inv).unloaded]
        if unloaded_ids:
            loaded_items = list(
                (
                    await db.scalars(
                        select(InvoiceItem)
                        .where(
                            InvoiceItem.tenant_id == tenant_id,
                            InvoiceItem.invoice_id.in_(unloaded_ids),
                        )
                        .order_by(InvoiceItem.line_index.asc())
                    )
                ).all()
            )
            items_by_inv: dict[uuid.UUID, list[InvoiceItem]] = {}
            for item_row in loaded_items:
                items_by_inv.setdefault(item_row.invoice_id, []).append(item_row)
            for inv in invoices:
                if "items" in sa_inspect(inv).unloaded:
                    set_committed_value(inv, "items", items_by_inv.get(inv.id, []))

        alloc_rows = (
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
        paid_map = {r[0]: Decimal(str(r[1])) for r in alloc_rows}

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

        results: list[InvoiceResponse] = []
        for inv in invoices:
            paid = _q2(paid_map.get(inv.id, _ZERO))
            credited = _q2(cn_map.get(inv.id, _ZERO))
            debited = _q2(dn_map.get(inv.id, _ZERO))
            if inv.cancelled_at is not None or inv.status == "CANCELLED":
                outstanding = _ZERO
                derived = "CANCELLED"
            elif inv.status == "DRAFT":
                outstanding = inv.total_amount
                derived = "DRAFT"
            else:
                outstanding = max(_ZERO, _q2(inv.total_amount + debited - paid - credited))
                if outstanding == _ZERO:
                    derived = "PAID"
                elif paid + credited > _ZERO:
                    derived = "PARTIALLY_PAID"
                elif inv.due_date < local_today:
                    derived = "OVERDUE"
                else:
                    derived = "UNPAID"

            resp = InvoiceResponse.model_validate(inv)
            resp.paid_amount = paid
            resp.credited_amount = credited
            resp.debited_amount = debited
            resp.outstanding_amount = outstanding
            resp.derived_payment_status = derived
            results.append(resp)
        return results

    @staticmethod
    async def list_invoices(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        status: str | None = None,
        derived_status: str | None = None,
        search: str | None = None,
    ) -> list[InvoiceResponse]:
        stmt = (
            select(Invoice)
            .where(Invoice.tenant_id == tenant_id)
            .options(selectinload(Invoice.items))
            .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc())
        )
        if customer_id:
            stmt = stmt.where(Invoice.customer_id == customer_id)
        if status:
            stmt = stmt.where(Invoice.status == status.strip().upper())
        if search:
            q = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Invoice.invoice_number.ilike(q),
                    Invoice.draft_reference.ilike(q),
                    Invoice.purchase_order_number.ilike(q),
                    Invoice.customer_reference.ilike(q),
                )
            )
        rows = list((await db.execute(stmt)).scalars().all())
        enriched = await InvoiceService.enrich_invoices(db, tenant_id, rows)
        if derived_status:
            want = derived_status.strip().upper()
            enriched = [e for e in enriched if e.derived_payment_status == want]
        return enriched

    @staticmethod
    async def get_invoice_model(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> Invoice:
        stmt = (
            select(Invoice)
            .where(Invoice.tenant_id == tenant_id, Invoice.id == invoice_id)
            .options(selectinload(Invoice.items))
        )
        if lock:
            stmt = stmt.with_for_update()
        inv = (await db.execute(stmt)).scalar_one_or_none()
        if not inv:
            raise NotFoundError(f"Invoice '{invoice_id}' was not found.")
        return inv

    @staticmethod
    async def get_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
    ) -> InvoiceResponse:
        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id)
        return (await InvoiceService.enrich_invoices(db, tenant_id, [inv]))[0]

    @staticmethod
    async def create_draft_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: InvoiceCreateDraftRequest,
    ) -> InvoiceResponse:
        if payload.idempotency_key:
            existing = await db.scalar(
                select(Invoice)
                .where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.idempotency_key == payload.idempotency_key.strip(),
                )
                .options(selectinload(Invoice.items))
            )
            if existing:
                return (await InvoiceService.enrich_invoices(db, tenant_id, [existing]))[0]

        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        defaults = await get_document_defaults(db, tenant_id)
        inv_date = payload.invoice_date or local_today
        customer, billing_snap, pos_state = await resolve_customer_and_state(
            db, tenant_id, payload.customer_id, payload.place_of_supply_state_code
        )

        # Compute due_date: explicit due_date > payload.due_days > customer override > payment_term > fallback
        if payload.due_date is not None:
            due_dt = payload.due_date
        else:
            d_days = payload.due_days
            if d_days is None and customer.credit_period_days_override is not None:
                d_days = customer.credit_period_days_override
            if d_days is None and customer.payment_term_id is not None:
                term_days = await db.scalar(
                    select(PaymentTermMaster.credit_days).where(
                        PaymentTermMaster.id == customer.payment_term_id
                    )
                )
                if term_days is not None:
                    d_days = int(term_days)
            if d_days is None:
                d_days = int(defaults.get("invoice_due_days_fallback", 30))
            due_dt = inv_date + timedelta(days=d_days)
        if due_dt < inv_date:
            raise ValidationError("due_date cannot precede invoice_date.")

        lines_to_price = list(payload.lines)
        if not lines_to_price:
            # Auto-assemble eligible items from BillingTriggerPolicy & BillingLink
            billable = await PricingEngineService.list_billable_items(
                db,
                tenant_id,
                customer_id=customer.id,
                inward_entry_id=payload.inward_entry_id,
            )
            by_source_id = {b.source_id: b for b in billable.items}
            if payload.source_ids:
                # Explicitly check if any requested source ID is already billed cleanly -> 409
                already = list(
                    (
                        await db.scalars(
                            select(BillingLink.source_id).where(
                                BillingLink.tenant_id == tenant_id,
                                BillingLink.source_id.in_(payload.source_ids),
                                BillingLink.is_active_invoice_bill.is_(True),
                                BillingLink.invoice_item_id.is_not(None),
                            )
                        )
                    ).all()
                )
                if already:
                    raise ConflictError(
                        f"Source test item(s) {[str(x) for x in already]} are already billed on an active invoice."
                    )
                selected = []
                for sid in payload.source_ids:
                    if sid not in by_source_id:
                        raise ValidationError(
                            f"Source item '{sid}' is not currently eligible under laboratory billing trigger policy."
                        )
                    selected.append(by_source_id[sid])
            else:
                selected = billable.items
            if not selected:
                raise ValidationError(
                    "No eligible billable tests found for invoice assembly under current billing trigger policy."
                )
            lines_to_price = [
                InvoiceLineInput(
                    lab_test_id=item.lab_test_id,
                    description=item.test_name,
                    test_reference_code=item.test_code,
                    section_id=item.section_id,
                    quantity=item.quantity,
                    material_category_code=item.material_category_code,
                    source_type=item.source_type,
                    source_id=item.source_id,
                )
                for item in selected
            ]
        else:
            # Verify no explicit source_ids on lines are already billed
            explicit_sids = [ln.source_id for ln in lines_to_price if ln.source_id is not None]
            if explicit_sids:
                already = list(
                    (
                        await db.scalars(
                            select(BillingLink.source_id).where(
                                BillingLink.tenant_id == tenant_id,
                                BillingLink.source_id.in_(explicit_sids),
                                BillingLink.is_active_invoice_bill.is_(True),
                                BillingLink.invoice_item_id.is_not(None),
                            )
                        )
                    ).all()
                )
                if already:
                    raise ConflictError(
                        f"Source item(s) {[str(x) for x in already]} are already billed on an active invoice."
                    )

        # Calculate 8-step pricing + GST & freeze immutable snapshots
        priced_items: list[dict[str, Any]] = []
        subtotal_acc = _ZERO
        discount_acc = _ZERO
        taxable_acc = _ZERO
        cgst_acc = _ZERO
        sgst_acc = _ZERO
        igst_acc = _ZERO
        cess_acc = _ZERO
        line_total_acc = _ZERO
        first_supply_category: str | None = (
            "EXEMPT" if not payload.gst_applicable else payload.override_supply_category
        )
        eff_supply_fallback = (
            "EXEMPT"
            if not payload.gst_applicable
            else (
                payload.override_supply_category or ("INTRA_STATE" if pos_state is None else None)
            )
        )

        for idx, line in enumerate(lines_to_price, start=1):
            if line.lab_test_id is not None or line.master_test_id is not None:
                preview = await PricingEngineService.calculate_pricing(
                    db,
                    tenant_id,
                    PricingPreviewRequest(
                        customer_id=customer.id,
                        as_of_date=inv_date,
                        contract_code=line.contract_code,
                        place_of_supply_state_code=pos_state,
                        override_supply_category=eff_supply_fallback,
                        gst_applicable=payload.gst_applicable,
                        is_reverse_charge=payload.is_reverse_charge,
                        rounding_rule_code=payload.rounding_rule_code,
                        lines=[
                            PricingQuoteLineInput(
                                lab_test_id=line.lab_test_id,
                                master_test_id=line.master_test_id,
                                quantity=line.quantity,
                                section_id=line.section_id,
                                material_category_code=line.material_category_code,
                                contract_code=line.contract_code,
                                charge_rule_codes=line.charge_rule_codes,
                                override_tax_configuration_id=(
                                    line.tax_configuration_id or payload.tax_configuration_id
                                ),
                                override_supply_category=eff_supply_fallback,
                            )
                        ],
                    ),
                    persist_snapshot=True,
                    user_id=user_id,
                )
                pl = preview.lines[0]
                if first_supply_category is None:
                    first_supply_category = pl.supply_category
                comps = _extract_component_amounts(pl.tax_breakdown_json or {})
                l_cgst = comps.get("CGST", _ZERO)
                l_sgst = comps.get("SGST", _ZERO)
                l_igst = comps.get("IGST", _ZERO)
                l_cess = comps.get("CESS", _ZERO)
                l_rate_pct = Decimal(
                    str((pl.tax_breakdown_json or {}).get("total_rate_percent", "0.00"))
                )
                desc = line.description
                if not desc:
                    desc = (
                        await db.scalar(
                            select(MasterTest.name)
                            .join(
                                LaboratoryEnabledTest,
                                LaboratoryEnabledTest.master_test_id == MasterTest.id,
                            )
                            .where(LaboratoryEnabledTest.id == pl.lab_test_id)
                        )
                    ) or "Laboratory Testing Service"

                eff_gross = _q2(pl.applied_unit_rate * line.quantity + pl.additional_charges_amount)
                priced_items.append(
                    {
                        "line_index": idx,
                        "description": desc,
                        "hsn_sac_code": line.hsn_sac_code or pl.hsn_sac_code,
                        "test_reference_code": line.test_reference_code,
                        "section_id": line.section_id,
                        "quantity": line.quantity,
                        "unit_rate": pl.applied_unit_rate,
                        "discount_amount": pl.discount_amount,
                        "taxable_value": pl.taxable_value,
                        "gst_rate_percent": l_rate_pct,
                        "cgst_amount": l_cgst,
                        "sgst_amount": l_sgst,
                        "igst_amount": l_igst,
                        "cess_amount": l_cess,
                        "line_total": pl.line_total,
                        "tax_snapshot_json": pl.tax_breakdown_json or {},
                        "pricing_snapshot_id": pl.pricing_snapshot_id,
                        "source_type": line.source_type,
                        "source_id": line.source_id,
                    }
                )
                subtotal_acc += eff_gross
                discount_acc += pl.discount_amount
                taxable_acc += pl.taxable_value
                cgst_acc += l_cgst
                sgst_acc += l_sgst
                igst_acc += l_igst
                cess_acc += l_cess
                line_total_acc += pl.line_total
            else:
                assert line.unit_rate is not None and line.description is not None
                gross = _q2(line.unit_rate * line.quantity)
                disc = _q2(gross * line.discount_percent / Decimal("100.00"))
                taxable = max(_ZERO, _q2(gross - disc))
                l_cgst = _ZERO
                l_sgst = _ZERO
                l_igst = _ZERO
                l_cess = _ZERO
                l_tax_amt = _ZERO
                l_rate_pct = _ZERO
                tax_snap: dict[str, Any] = {}
                supply_cat = "EXEMPT" if not payload.gst_applicable else eff_supply_fallback
                eff_line_tax_cfg_id = (
                    (
                        line.tax_configuration_id
                        or payload.tax_configuration_id
                        or await TaxEngineService.resolve_default_tax_config_id(
                            db,
                            tenant_id,
                            as_of_date=inv_date,
                            hsn_sac_code=line.hsn_sac_code,
                        )
                    )
                    if payload.gst_applicable
                    else None
                )

                if payload.gst_applicable and eff_line_tax_cfg_id is not None:
                    t_res = await TaxEngineService.calculate_tax(
                        db,
                        tenant_id,
                        TaxCalculationRequest(
                            customer_id=customer.id,
                            as_of_date=inv_date,
                            place_of_supply_state_code=pos_state,
                            override_supply_category=eff_supply_fallback,
                            is_reverse_charge=payload.is_reverse_charge,
                            rounding_rule_code=payload.rounding_rule_code,
                            lines=[
                                TaxCalculationLineInput(
                                    line_reference=f"INV-LINE-{idx}",
                                    taxable_value=taxable,
                                    tax_configuration_id=eff_line_tax_cfg_id,
                                    override_supply_category=eff_supply_fallback,
                                )
                            ],
                        ),
                    )
                    tl = t_res.lines[0]
                    l_cgst = tl.cgst_amount
                    l_sgst = tl.sgst_amount
                    l_igst = tl.igst_amount
                    l_cess = tl.cess_amount
                    l_tax_amt = tl.tax_amount
                    l_rate_pct = tl.total_tax_rate_percent
                    supply_cat = t_res.supply_category
                    if first_supply_category is None:
                        first_supply_category = supply_cat
                    tax_snap = {
                        "gst_applicable": True,
                        "tax_configuration_id": str(tl.tax_configuration_id),
                        "supply_category": supply_cat,
                        "total_rate_percent": str(l_rate_pct),
                        "components": [
                            {
                                "component_code": c.component_code,
                                "rate_percent": str(c.rate_percent),
                                "tax_amount": str(c.tax_amount),
                            }
                            for c in tl.components
                        ],
                    }
                else:
                    tax_snap = {
                        "gst_applicable": False,
                        "supply_category": "EXEMPT",
                        "total_rate_percent": "0.00",
                        "components": [],
                    }

                l_total = _q2(taxable + l_tax_amt)
                snap = ServicePricingSnapshot(
                    tenant_id=tenant_id,
                    master_test_id=None,
                    lab_test_id=None,
                    customer_id=customer.id,
                    pricing_source="CUSTOM_LINE",
                    currency_code=currency,
                    base_unit_rate=line.unit_rate,
                    applied_unit_rate=line.unit_rate,
                    quantity=line.quantity,
                    discount_percent=line.discount_percent,
                    discount_amount=disc,
                    additional_charges_amount=_ZERO,
                    surcharges_breakdown_json=[],
                    minimum_charge_applied=False,
                    taxable_value=taxable,
                    tax_configuration_id=eff_line_tax_cfg_id,
                    hsn_sac_code=line.hsn_sac_code,
                    supply_category=supply_cat,
                    tax_breakdown_json=tax_snap,
                    tax_amount=l_tax_amt,
                    line_total=l_total,
                    effective_date_used=inv_date,
                    created_by=user_id,
                    updated_by=user_id,
                )
                db.add(snap)
                await db.flush()

                priced_items.append(
                    {
                        "line_index": idx,
                        "description": line.description.strip(),
                        "hsn_sac_code": line.hsn_sac_code,
                        "test_reference_code": line.test_reference_code,
                        "section_id": line.section_id,
                        "quantity": line.quantity,
                        "unit_rate": line.unit_rate,
                        "discount_amount": disc,
                        "taxable_value": taxable,
                        "gst_rate_percent": l_rate_pct,
                        "cgst_amount": l_cgst,
                        "sgst_amount": l_sgst,
                        "igst_amount": l_igst,
                        "cess_amount": l_cess,
                        "line_total": l_total,
                        "tax_snapshot_json": tax_snap,
                        "pricing_snapshot_id": snap.id,
                        "source_type": line.source_type,
                        "source_id": line.source_id,
                    }
                )
                subtotal_acc += gross
                discount_acc += disc
                taxable_acc += taxable
                cgst_acc += l_cgst
                sgst_acc += l_sgst
                igst_acc += l_igst
                cess_acc += l_cess
                line_total_acc += l_total

        total_tax_sum = _q2(cgst_acc + sgst_acc + igst_acc + cess_acc)
        round_off = _q2(line_total_acc - (taxable_acc + total_tax_sum))

        inv = Invoice(
            tenant_id=tenant_id,
            invoice_number=None,
            draft_reference=f"DRF-{uuid.uuid4().hex[:10].upper()}",
            invoice_date=inv_date,
            due_date=due_dt,
            customer_id=customer.id,
            inward_entry_id=payload.inward_entry_id,
            customer_reference=payload.customer_reference,
            purchase_order_number=payload.purchase_order_number,
            customer_snapshot_json={
                "name": customer.billing_name or customer.name,
                "address": billing_snap,
                "state_code": pos_state,
            },
            place_of_supply_state_code=pos_state,
            supply_category=first_supply_category,
            is_reverse_charge=payload.is_reverse_charge,
            currency_code=currency,
            subtotal_amount=_q2(subtotal_acc),
            discount_amount=_q2(discount_acc),
            taxable_amount=_q2(taxable_acc),
            cgst_amount=_q2(cgst_acc),
            sgst_amount=_q2(sgst_acc),
            igst_amount=_q2(igst_acc),
            cess_amount=_q2(cess_acc),
            round_off_amount=round_off,
            total_amount=_q2(line_total_acc),
            tax_breakup_json={
                "CGST": str(_q2(cgst_acc)),
                "SGST": str(_q2(sgst_acc)),
                "IGST": str(_q2(igst_acc)),
                "CESS": str(_q2(cess_acc)),
            },
            status="DRAFT",
            is_locked=False,
            idempotency_key=payload.idempotency_key.strip() if payload.idempotency_key else None,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(inv)
        await db.flush()

        for pi in priced_items:
            inv_item = InvoiceItem(
                tenant_id=tenant_id,
                invoice_id=inv.id,
                line_index=pi["line_index"],
                description=pi["description"],
                hsn_sac_code=pi["hsn_sac_code"],
                test_reference_code=pi["test_reference_code"],
                section_id=pi["section_id"],
                quantity=pi["quantity"],
                unit_rate=pi["unit_rate"],
                discount_amount=pi["discount_amount"],
                taxable_value=pi["taxable_value"],
                gst_rate_percent=pi["gst_rate_percent"],
                cgst_amount=pi["cgst_amount"],
                sgst_amount=pi["sgst_amount"],
                igst_amount=pi["igst_amount"],
                cess_amount=pi["cess_amount"],
                line_total=pi["line_total"],
                tax_snapshot_json=pi["tax_snapshot_json"],
                pricing_snapshot_id=pi["pricing_snapshot_id"],
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(inv_item)
            await db.flush()

            if pi.get("source_type") and pi.get("source_id"):
                try:
                    db.add(
                        BillingLink(
                            tenant_id=tenant_id,
                            source_type=pi["source_type"],
                            source_id=pi["source_id"],
                            invoice_item_id=inv_item.id,
                            is_active_invoice_bill=True,
                            created_by=user_id,
                            updated_by=user_id,
                        )
                    )
                    await db.flush()
                except IntegrityError as exc:
                    raise ConflictError(
                        f"Source item '{pi['source_id']}' is already actively billed on another invoice."
                    ) from exc

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="INVOICE",
            entity_id=inv.id,
            action="CREATE_DRAFT",
            changed_by_user_id=user_id,
            after_state={
                "draft_reference": inv.draft_reference,
                "total_amount": str(inv.total_amount),
            },
        )
        return await InvoiceService.get_invoice(db, tenant_id, inv.id)

    @staticmethod
    async def update_draft_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: InvoiceDraftUpdateRequest,
    ) -> InvoiceResponse:
        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id, lock=True)
        if inv.is_locked or inv.status != "DRAFT":
            raise ForbiddenError(
                f"Invoice '{inv.invoice_number or inv.draft_reference}' is locked and immutable."
            )
        if payload.due_date is not None:
            if payload.due_date < inv.invoice_date:
                raise ValidationError("due_date cannot precede invoice_date.")
            inv.due_date = payload.due_date
        if payload.customer_reference is not None:
            inv.customer_reference = payload.customer_reference
        if payload.purchase_order_number is not None:
            inv.purchase_order_number = payload.purchase_order_number
        if payload.place_of_supply_state_code is not None:
            inv.place_of_supply_state_code = payload.place_of_supply_state_code.strip() or None
        inv.updated_by = user_id
        await db.flush()
        return await InvoiceService.get_invoice(db, tenant_id, inv.id)

    @staticmethod
    async def delete_draft_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
    ) -> dict[str, str]:
        """Delete an unlocked DRAFT tax invoice and unlink any draft billing_links."""
        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id, lock=True)
        if inv.is_locked or inv.status != "DRAFT":
            raise ForbiddenError("Only DRAFT unlocked invoices may be deleted.")
        item_ids = [it.id for it in inv.items]
        if item_ids:
            links = list(
                (
                    await db.scalars(
                        select(BillingLink).where(
                            BillingLink.tenant_id == tenant_id,
                            BillingLink.invoice_item_id.in_(item_ids),
                        )
                    )
                ).all()
            )
            for lk in links:
                lk.invoice_item_id = None
                lk.is_active_invoice_bill = False
        for it in list(inv.items):
            await db.delete(it)
        await db.delete(inv)
        await db.flush()
        return {"deleted_id": str(invoice_id)}

    @staticmethod
    async def issue_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        invoice_date: date | None = None,
        idempotency_key: str | None = None,
        section_id: uuid.UUID | None = None,
        generate_e_invoice: bool = False,
    ) -> InvoiceResponse:
        """Atomically issue a Tax Invoice: gapless number + lock + PDF/S3 + ledger DEBIT."""
        clean_idem = idempotency_key.strip() if idempotency_key else None
        if clean_idem:
            already_issued = await db.scalar(
                select(Invoice)
                .where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.idempotency_key == clean_idem,
                    Invoice.is_locked.is_(True),
                )
                .options(selectinload(Invoice.items))
            )
            if already_issued:
                return (await InvoiceService.enrich_invoices(db, tenant_id, [already_issued]))[0]

        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id, lock=True)
        if inv.is_locked or inv.status != "DRAFT":
            if clean_idem and inv.idempotency_key == clean_idem and inv.is_locked:
                return (await InvoiceService.enrich_invoices(db, tenant_id, [inv]))[0]
            raise ConflictError(
                f"Invoice '{inv.invoice_number or inv.draft_reference}' has already been issued or locked."
            )

        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        eff_date = invoice_date or inv.invoice_date or local_today
        if inv.due_date < eff_date:
            inv.due_date = eff_date

        # Enforce Period Control (L9.5)
        await FinancialPeriodService.ensure_date_in_open_period(db, tenant_id, eff_date, "INVOICE")

        # Validate workflow transition DRAFT -> ISSUED
        await validate_workflow_transition(db, tenant_id, "TAX_INVOICE", inv.status, "ISSUED")

        # Allocate gapless invoice number cleanly inside transaction
        _, fy_start_month = await NumberingService._get_tenant_calendar_context(
            db, tenant_id, as_of_date=eff_date
        )
        _fy_start, _fy_short, fy_long = compute_financial_year(
            eff_date, fy_start_month=fy_start_month
        )
        alloc = await NumberingService.allocate_next_number(
            db,
            tenant_id,
            NumberingEntityType.INVOICE.value,
            section_id=section_id,
            as_of_date=eff_date,
        )

        # Freeze authoritative Lab & Customer snapshots
        tenant_row = await db.scalar(select(Tenant).where(Tenant.id == tenant_id))
        lab = (
            await db.scalar(select(Laboratory).where(Laboratory.id == tenant_row.laboratory_id))
            if tenant_row
            else None
        )
        customer = await db.scalar(
            select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == inv.customer_id)
        )
        inv.lab_snapshot_json = {
            "legal_name": lab.legal_name if lab else "",
            "name": lab.name if lab else "",
            "state_code": lab.state_code if lab else None,
            "address": lab.address_line1 if lab else "",
            "city": lab.city if lab else "",
            "state": lab.state if lab else "",
        }
        dec_gstin = CustomerCrypto.decrypt_field(customer.encrypted_gstin) if customer else None
        dec_pan = CustomerCrypto.decrypt_field(customer.encrypted_pan) if customer else None
        inv.customer_snapshot_json = {
            **dict(inv.customer_snapshot_json or {}),
            "masked_gstin": CustomerCrypto.mask_field(dec_gstin, "GSTIN") if dec_gstin else None,
            "masked_pan": CustomerCrypto.mask_field(dec_pan, "PAN") if dec_pan else None,
            "state_code": customer.state_code if customer else inv.place_of_supply_state_code,
        }

        inv.invoice_number = alloc.formatted_number
        inv.financial_year_label = fy_long
        inv.invoice_date = eff_date

        # Generate immutable PDF & S3 SHA-256 prior to locking row
        html_str = await InvoiceService.build_invoice_html(db, tenant_id, inv)
        pdf_key, pdf_sha, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="invoices",
            filename=f"{inv.invoice_number.replace('/', '_')}.pdf",
            html_content=html_str,
        )
        inv.pdf_file_key = pdf_key
        inv.pdf_hash_sha256 = pdf_sha

        if generate_e_invoice:
            irn_res = await MockEInvoiceAdapter().generate_irn(
                tenant_id=tenant_id,
                payload=EInvoiceIrnRequest(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    invoice_date=inv.invoice_date,
                    supplier_state_code=lab.state_code if lab else None,
                    recipient_gstin=dec_gstin,
                    total_taxable_value=inv.taxable_amount,
                    total_invoice_value=inv.total_amount,
                ),
            )
            inv.e_invoice_irn = irn_res.irn
            inv.e_invoice_ack_no = irn_res.ack_number

        if clean_idem:
            inv.idempotency_key = clean_idem
        inv.status = "ISSUED"
        inv.is_locked = True
        inv.issued_by_user_id = user_id
        inv.issued_at = datetime.now(UTC)
        inv.updated_by = user_id
        await db.flush()

        # Post immutable single DEBIT entry into append-only customer_ledger_entries
        if inv.total_amount > _ZERO:
            db.add(
                CustomerLedgerEntry(
                    tenant_id=tenant_id,
                    customer_id=inv.customer_id,
                    transaction_date=inv.invoice_date,
                    entry_type="INVOICE",
                    source_entity_type="INVOICE",
                    source_entity_id=inv.id,
                    source_document_number=inv.invoice_number,
                    particulars=f"Tax Invoice {inv.invoice_number}",
                    currency_code=inv.currency_code,
                    debit_amount=inv.total_amount,
                    credit_amount=_ZERO,
                    posted_by_user_id=user_id,
                )
            )
            await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="INVOICE",
            entity_id=inv.id,
            action="ISSUE",
            changed_by_user_id=user_id,
            after_state={
                "invoice_number": inv.invoice_number,
                "total_amount": str(inv.total_amount),
                "pdf_hash_sha256": inv.pdf_hash_sha256,
            },
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="INVOICE_ISSUED",
            entity_type="TAX_INVOICE",
            entity_id=inv.id,
            customer_id=inv.customer_id,
            actor_user_id=user_id,
            context_data={
                "document_number": inv.invoice_number or inv.draft_reference,
                "document_date": inv.invoice_date.isoformat(),
                "due_date": inv.due_date.isoformat(),
                "currency_code": inv.currency_code,
                "total_amount": str(inv.total_amount),
            },
        )
        return await InvoiceService.get_invoice(db, tenant_id, inv.id)

    @staticmethod
    async def cancel_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
        user_id: uuid.UUID,
        reason: str,
    ) -> InvoiceResponse:
        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id, lock=True)
        if inv.cancelled_at is not None or inv.status == "CANCELLED":
            raise ConflictError("Invoice is already cancelled.")

        enriched = (await InvoiceService.enrich_invoices(db, tenant_id, [inv]))[0]
        if (
            enriched.paid_amount > _ZERO
            or enriched.credited_amount > _ZERO
            or enriched.debited_amount > _ZERO
        ):
            raise ValidationError(
                "Cannot cancel an invoice that has existing payments, credit notes, or debit notes; use a Credit Note instead."
            )

        await validate_workflow_transition(
            db, tenant_id, "TAX_INVOICE", inv.status, "CANCELLED", reason=reason
        )
        was_locked = inv.is_locked
        inv.status = "CANCELLED"
        inv.cancellation_reason = reason.strip()
        inv.cancelled_at = datetime.now(UTC)
        inv.updated_by = user_id
        await db.flush()

        # Release BillingLinks so source tests become eligible for corrected invoicing
        item_ids = [it.id for it in inv.items]
        if item_ids:
            links = list(
                (
                    await db.scalars(
                        select(BillingLink).where(
                            BillingLink.tenant_id == tenant_id,
                            BillingLink.invoice_item_id.in_(item_ids),
                        )
                    )
                ).all()
            )
            for lk in links:
                lk.is_active_invoice_bill = False

        # Append-only reversal ledger entry if original invoice was posted
        if was_locked and inv.total_amount > _ZERO:
            orig_entry = await db.scalar(
                select(CustomerLedgerEntry).where(
                    and_(
                        CustomerLedgerEntry.tenant_id == tenant_id,
                        CustomerLedgerEntry.source_entity_type == "INVOICE",
                        CustomerLedgerEntry.source_entity_id == inv.id,
                    )
                )
            )
            local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
            await FinancialPeriodService.ensure_date_in_open_period(
                db, tenant_id, local_today, "INVOICE_CANCELLATION"
            )
            db.add(
                CustomerLedgerEntry(
                    tenant_id=tenant_id,
                    customer_id=inv.customer_id,
                    transaction_date=local_today,
                    entry_type="ADJUSTMENT",
                    source_entity_type="INVOICE_CANCEL",
                    source_entity_id=inv.id,
                    source_document_number=inv.invoice_number,
                    particulars=f"Reversal for cancelled Invoice {inv.invoice_number}: {reason.strip()}",
                    currency_code=inv.currency_code,
                    debit_amount=_ZERO,
                    credit_amount=inv.total_amount,
                    reversal_of_entry_id=orig_entry.id if orig_entry else None,
                    posted_by_user_id=user_id,
                )
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="INVOICE",
            entity_id=inv.id,
            action="CANCEL",
            changed_by_user_id=user_id,
            after_state={"status": "CANCELLED"},
            change_reason=reason,
        )
        return await InvoiceService.get_invoice(db, tenant_id, inv.id)

    @staticmethod
    async def build_invoice_html(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inv: Any,
    ) -> str:
        title_lbl = await get_document_label(db, tenant_id, "TAX_INVOICE_TITLE")
        tax_total = _q2(
            Decimal(str(inv.cgst_amount))
            + Decimal(str(inv.sgst_amount))
            + Decimal(str(inv.igst_amount))
            + Decimal(str(inv.cess_amount))
        )
        doc_no = inv.invoice_number or inv.draft_reference
        return render_financial_document_html(
            document_title=title_lbl.label_text,
            mandatory_notice="REVERSE CHARGE APPLICABLE" if inv.is_reverse_charge else None,
            doc_number=doc_no,
            doc_date=inv.invoice_date.isoformat(),
            secondary_date_label="Due Date",
            secondary_date_value=inv.due_date.isoformat(),
            customer_name=str(inv.customer_snapshot_json.get("name") or ""),
            customer_address=str(inv.customer_snapshot_json.get("address") or ""),
            currency_code=inv.currency_code,
            items=[
                {
                    "description": it.description,
                    "hsn_sac_code": it.hsn_sac_code,
                    "quantity": it.quantity,
                    "unit_rate": it.unit_rate,
                    "discount_amount": it.discount_amount,
                    "taxable_value": it.taxable_value,
                    "tax_amount": _q2(
                        Decimal(str(it.cgst_amount))
                        + Decimal(str(it.sgst_amount))
                        + Decimal(str(it.igst_amount))
                        + Decimal(str(it.cess_amount))
                    ),
                    "line_total": it.line_total,
                }
                for it in inv.items
            ],
            subtotal_amount=inv.subtotal_amount,
            discount_amount=inv.discount_amount,
            taxable_amount=inv.taxable_amount,
            tax_amount=tax_total,
            total_amount=inv.total_amount,
        )

    @staticmethod
    async def send_invoice(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invoice_id: uuid.UUID,
        user_id: uuid.UUID,
        recipient_email: str,
        message: str | None = None,
    ) -> InvoiceResponse:
        inv = await InvoiceService.get_invoice_model(db, tenant_id, invoice_id)
        if not inv.is_locked or inv.status == "DRAFT":
            raise ValidationError("Only issued tax invoices can be delivered to customers.")
        doc_no = inv.invoice_number or inv.draft_reference
        html_str = await InvoiceService.build_invoice_html(db, tenant_id, inv)
        await record_billing_document_delivery(
            db,
            tenant_id=tenant_id,
            entity_type="TAX_INVOICE",
            entity_id=inv.id,
            document_number=doc_no,
            recipient_email=recipient_email,
            actor_user_id=user_id,
            message=message,
            pdf_file_key=inv.pdf_file_key,
            attachment_filename=f"{doc_no.replace('/', '_')}.pdf",
            html_fallback=html_str,
        )
        return (await InvoiceService.enrich_invoices(db, tenant_id, [inv]))[0]

    @staticmethod
    async def auto_assemble_for_trigger(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        trigger_stage: str,
        inward_entry_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None,
    ) -> list[InvoiceResponse]:
        """Automatically assemble (and optionally issue) invoices when operational trigger stage matches policy."""
        from app.modules.billing.automation_service import BillingAutomationService
        from app.modules.billing.models_config import BillingTriggerPolicy

        policy = await db.scalar(
            select(BillingTriggerPolicy).where(BillingTriggerPolicy.tenant_id == tenant_id)
        )
        if not policy or not policy.is_active:
            return []
        if policy.trigger_mode == "MANUAL_SELECTION" or policy.trigger_mode != trigger_stage:
            return []

        auto_cfg = await BillingAutomationService.get_automation_policy(db, tenant_id)
        if not auto_cfg.auto_create_invoice_on_trigger:
            return []

        return await InvoiceService.auto_assemble_pending_invoices(
            db,
            tenant_id,
            user_id,
            inward_entry_id=inward_entry_id,
            customer_id=customer_id,
            auto_issue=auto_cfg.auto_issue_invoice_on_trigger,
            gst_applicable=auto_cfg.default_gst_applicable,
        )

    @staticmethod
    async def auto_assemble_pending_invoices(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        inward_entry_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None,
        auto_issue: bool = False,
        gst_applicable: bool = True,
    ) -> list[InvoiceResponse]:
        """Group eligible unbilled items by (customer_id, inward_entry_id) and generate invoices idempotently."""
        billable = await PricingEngineService.list_billable_items(
            db,
            tenant_id,
            customer_id=customer_id,
            inward_entry_id=inward_entry_id,
        )
        if not billable.items:
            return []

        grouped: dict[tuple[uuid.UUID, uuid.UUID], list[uuid.UUID]] = {}
        for item in billable.items:
            grouped.setdefault((item.customer_id, item.inward_entry_id), []).append(item.source_id)

        created: list[InvoiceResponse] = []
        for (cust_id, inw_id), source_ids in grouped.items():
            # Skip if an uncancelled DRAFT invoice already holds items for this inward consignment
            existing_draft = await db.scalar(
                select(Invoice.id).where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.customer_id == cust_id,
                    Invoice.inward_entry_id == inw_id,
                    Invoice.status == "DRAFT",
                )
            )
            if existing_draft is not None:
                continue

            draft = await InvoiceService.create_draft_invoice(
                db,
                tenant_id,
                user_id,
                InvoiceCreateDraftRequest(
                    customer_id=cust_id,
                    inward_entry_id=inw_id,
                    source_ids=source_ids,
                    gst_applicable=gst_applicable,
                ),
            )
            if auto_issue:
                try:
                    async with db.begin_nested():
                        issued = await InvoiceService.issue_invoice(
                            db,
                            tenant_id,
                            draft.id,
                            user_id,
                            idempotency_key=f"AUTO-{inw_id}-{billable.trigger_mode}",
                        )
                        created.append(issued)
                        continue
                except Exception as exc:
                    # Leave as assembled Draft if period lock / numbering needs review
                    logging.getLogger(__name__).warning(
                        "Non-fatal auto-issue error on draft %s: %s", draft.id, exc
                    )
            created.append(draft)
        return created
