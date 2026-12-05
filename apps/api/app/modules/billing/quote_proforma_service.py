"""Module 9 Part L9.6 — Quotations, Proforma Invoices, Templates & Non-Tax Pre-Billing Lifecycle."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.document_utils import (
    get_default_payment_instructions,
    get_default_terms_text,
    get_document_defaults,
    get_document_label,
    get_tenant_local_today_and_currency,
    get_workflow_state,
    record_billing_document_delivery,
    render_and_store_financial_pdf,
    render_financial_document_html,
    resolve_customer_and_state,
    validate_workflow_transition,
)
from app.modules.billing.models_config import (
    ApprovalRequest,
    BankAccount,
    DocumentLabel,
    ServicePricingSnapshot,
)
from app.modules.billing.models_ledger import (
    BillingLink,
    Invoice,
    InvoiceItem,
    ProformaInvoice,
    ProformaInvoiceItem,
    Quotation,
    QuotationItem,
)
from app.modules.billing.pricing_schemas import PricingPreviewRequest, PricingQuoteLineInput
from app.modules.billing.pricing_service import PricingEngineService
from app.modules.billing.quote_proforma_schemas import (
    BankAccountCreateRequest,
    ConversionResultResponse,
    DocumentLabelUpdateRequest,
    FinancialDocumentLineInput,
    ProformaConvertToInvoiceRequest,
    ProformaCreateRequest,
    QuotationConvertRequest,
    QuotationCreateRequest,
)
from app.modules.billing.tax_schemas import TaxCalculationLineInput, TaxCalculationRequest
from app.modules.billing.tax_service import TaxEngineService
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.crypto import CustomerCrypto

_ZERO = Decimal("0.00")
_Q2 = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_Q2, rounding=ROUND_HALF_UP)


def _extract_component_amounts(tax_breakup: dict[str, Any]) -> dict[str, Decimal]:
    """Read component totals uniformly whether stored as list of component dicts or mapping."""
    out: dict[str, Decimal] = {}
    comps = tax_breakup.get("components")
    if isinstance(comps, list):
        for item in comps:
            if isinstance(item, dict) and item.get("component_code"):
                code = str(item["component_code"]).upper()
                out[code] = out.get(code, _ZERO) + Decimal(str(item.get("tax_amount", "0.00")))
    elif isinstance(comps, dict):
        for code, amt in comps.items():
            out[str(code).upper()] = out.get(str(code).upper(), _ZERO) + Decimal(str(amt))
    return out


async def _price_document_lines(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    customer_id: uuid.UUID,
    as_of_date: date,
    currency_code: str,
    place_of_supply_state_code: str | None,
    lines: list[FinancialDocumentLineInput],
    gst_applicable: bool = True,
    default_tax_configuration_id: uuid.UUID | None = None,
    override_supply_category: str | None = None,
) -> tuple[
    list[dict[str, Any]], Decimal, Decimal, Decimal, Decimal, Decimal, dict[str, Decimal], bool
]:
    """Price mixed catalogue + custom lines via shared PricingEngineService & TaxEngineService."""
    defaults = await get_document_defaults(db, tenant_id)
    max_disc_pct = Decimal(str(defaults.get("excessive_discount_threshold_percent", "15.00")))

    resolved_lines: list[dict[str, Any]] = []
    subtotal = _ZERO
    total_discount = _ZERO
    total_taxable = _ZERO
    total_tax = _ZERO
    total_payable = _ZERO
    aggregated_tax: dict[str, Decimal] = {}
    requires_discount_approval = False
    eff_supply_fallback = override_supply_category or (
        "INTRA_STATE" if place_of_supply_state_code is None else None
    )

    for idx, line in enumerate(lines, start=1):
        if line.discount_percent > max_disc_pct:
            requires_discount_approval = True

        if line.lab_test_id is not None or line.master_test_id is not None:
            preview = await PricingEngineService.calculate_pricing(
                db,
                tenant_id,
                PricingPreviewRequest(
                    customer_id=customer_id,
                    as_of_date=as_of_date,
                    contract_code=line.contract_code,
                    place_of_supply_state_code=place_of_supply_state_code,
                    override_supply_category=eff_supply_fallback,
                    gst_applicable=gst_applicable,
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
                                line.tax_configuration_id or default_tax_configuration_id
                            ),
                            override_supply_category=eff_supply_fallback,
                        )
                    ],
                ),
                persist_snapshot=True,
                user_id=user_id,
            )
            pl = preview.lines[0]
            if pl.discount_percent > max_disc_pct:
                requires_discount_approval = True
            # Extra explicit quote discount if requested above automated pricing rules
            extra_disc = _ZERO
            if line.discount_percent > _ZERO and pl.discount_percent == _ZERO:
                extra_disc = _q2(pl.taxable_value * line.discount_percent / Decimal("100.00"))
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

            eff_unit = pl.applied_unit_rate
            eff_gross = _q2(eff_unit * line.quantity + pl.additional_charges_amount)
            eff_disc = _q2(pl.discount_amount + extra_disc)
            eff_taxable = max(_ZERO, _q2(pl.taxable_value - extra_disc))
            eff_tax = pl.tax_amount
            tax_breakup = dict(pl.tax_breakdown_json or {})
            if extra_disc > _ZERO and gst_applicable and pl.tax_configuration_id is not None:
                re_tax = await TaxEngineService.calculate_tax(
                    db,
                    tenant_id,
                    TaxCalculationRequest(
                        customer_id=customer_id,
                        as_of_date=as_of_date,
                        place_of_supply_state_code=place_of_supply_state_code,
                        override_supply_category=eff_supply_fallback,
                        lines=[
                            TaxCalculationLineInput(
                                line_reference=f"LINE-{idx}",
                                taxable_value=eff_taxable,
                                tax_configuration_id=pl.tax_configuration_id,
                                override_supply_category=eff_supply_fallback,
                            )
                        ],
                    ),
                )
                re_tl = re_tax.lines[0]
                eff_tax = re_tl.tax_amount
                tax_breakup = {
                    "gst_applicable": True,
                    "tax_configuration_id": str(re_tl.tax_configuration_id),
                    "supply_category": re_tax.supply_category,
                    "total_rate_percent": str(re_tl.total_tax_rate_percent),
                    "components": [
                        {
                            "component_code": c.component_code,
                            "rate_percent": str(c.rate_percent),
                            "tax_amount": str(c.tax_amount),
                        }
                        for c in re_tl.components
                    ],
                }
            eff_line_total = _q2(eff_taxable + eff_tax)
            for comp_code, comp_amt in _extract_component_amounts(tax_breakup).items():
                aggregated_tax[comp_code] = aggregated_tax.get(comp_code, _ZERO) + comp_amt

            resolved_lines.append(
                {
                    "line_index": idx,
                    "description": desc,
                    "hsn_sac_code": line.hsn_sac_code or pl.hsn_sac_code,
                    "quantity": line.quantity,
                    "unit_rate": eff_unit,
                    "discount_amount": eff_disc,
                    "taxable_value": eff_taxable,
                    "tax_amount": eff_tax,
                    "tax_breakup_json": tax_breakup,
                    "line_total": eff_line_total,
                    "pricing_snapshot_id": pl.pricing_snapshot_id,
                    "inward_requested_test_id": line.inward_requested_test_id,
                    "test_request_item_id": line.test_request_item_id,
                }
            )
            subtotal += eff_gross
            total_discount += eff_disc
            total_taxable += eff_taxable
            total_tax += eff_tax
            total_payable += eff_line_total
        else:
            # Custom non-catalogue service line
            assert line.unit_rate is not None and line.description is not None
            gross = _q2(line.unit_rate * line.quantity)
            disc_amt = _q2(gross * line.discount_percent / Decimal("100.00"))
            taxable = max(_ZERO, _q2(gross - disc_amt))
            tax_amt = _ZERO
            custom_tax_breakup: dict[str, Any] = {}
            supply_cat = "EXEMPT" if not gst_applicable else eff_supply_fallback
            eff_line_tax_cfg_id = (
                (
                    line.tax_configuration_id
                    or default_tax_configuration_id
                    or await TaxEngineService.resolve_default_tax_config_id(
                        db,
                        tenant_id,
                        as_of_date=as_of_date,
                        hsn_sac_code=line.hsn_sac_code,
                    )
                )
                if gst_applicable
                else None
            )

            if gst_applicable and eff_line_tax_cfg_id is not None:
                tax_res = await TaxEngineService.calculate_tax(
                    db,
                    tenant_id,
                    TaxCalculationRequest(
                        customer_id=customer_id,
                        as_of_date=as_of_date,
                        place_of_supply_state_code=place_of_supply_state_code,
                        override_supply_category=eff_supply_fallback,
                        lines=[
                            TaxCalculationLineInput(
                                line_reference=f"LINE-{idx}",
                                taxable_value=taxable,
                                tax_configuration_id=eff_line_tax_cfg_id,
                                override_supply_category=eff_supply_fallback,
                            )
                        ],
                    ),
                )
                tl = tax_res.lines[0]
                tax_amt = tl.tax_amount
                supply_cat = tax_res.supply_category
                custom_tax_breakup = {
                    "gst_applicable": True,
                    "tax_configuration_id": str(tl.tax_configuration_id),
                    "supply_category": tax_res.supply_category,
                    "total_rate_percent": str(tl.total_tax_rate_percent),
                    "components": [
                        {
                            "component_code": c.component_code,
                            "rate_percent": str(c.rate_percent),
                            "tax_amount": str(c.tax_amount),
                        }
                        for c in tl.components
                    ],
                }
                for c in tl.components:
                    aggregated_tax[c.component_code] = (
                        aggregated_tax.get(c.component_code, _ZERO) + c.tax_amount
                    )
            else:
                custom_tax_breakup = {
                    "gst_applicable": False,
                    "supply_category": "EXEMPT",
                    "total_rate_percent": "0.00",
                    "components": [],
                }

            line_total = _q2(taxable + tax_amt)
            snap = ServicePricingSnapshot(
                tenant_id=tenant_id,
                master_test_id=None,
                lab_test_id=None,
                customer_id=customer_id,
                pricing_source="CUSTOM_LINE",
                currency_code=currency_code,
                base_unit_rate=line.unit_rate,
                applied_unit_rate=line.unit_rate,
                quantity=line.quantity,
                discount_percent=line.discount_percent,
                discount_amount=disc_amt,
                additional_charges_amount=_ZERO,
                surcharges_breakdown_json=[],
                minimum_charge_applied=False,
                taxable_value=taxable,
                tax_configuration_id=eff_line_tax_cfg_id,
                hsn_sac_code=line.hsn_sac_code,
                supply_category=supply_cat,
                tax_breakdown_json=custom_tax_breakup,
                tax_amount=tax_amt,
                line_total=line_total,
                effective_date_used=as_of_date,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(snap)
            await db.flush()

            resolved_lines.append(
                {
                    "line_index": idx,
                    "description": line.description.strip(),
                    "hsn_sac_code": line.hsn_sac_code,
                    "quantity": line.quantity,
                    "unit_rate": line.unit_rate,
                    "discount_amount": disc_amt,
                    "taxable_value": taxable,
                    "tax_amount": tax_amt,
                    "tax_breakup_json": custom_tax_breakup,
                    "line_total": line_total,
                    "pricing_snapshot_id": snap.id,
                    "inward_requested_test_id": line.inward_requested_test_id,
                    "test_request_item_id": line.test_request_item_id,
                }
            )
            subtotal += gross
            total_discount += disc_amt
            total_taxable += taxable
            total_tax += tax_amt
            total_payable += line_total

    return (
        resolved_lines,
        _q2(subtotal),
        _q2(total_discount),
        _q2(total_taxable),
        _q2(total_tax),
        _q2(total_payable),
        aggregated_tax,
        requires_discount_approval,
    )


class QuotationService:
    """Lifecycle management for non-posting Quotations (L9.6)."""

    @staticmethod
    async def list_quotations(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[Quotation]:
        stmt = (
            select(Quotation)
            .where(Quotation.tenant_id == tenant_id)
            .options(selectinload(Quotation.items))
            .order_by(Quotation.quotation_date.desc(), Quotation.created_at.desc())
        )
        if customer_id:
            stmt = stmt.where(Quotation.customer_id == customer_id)
        if status:
            stmt = stmt.where(Quotation.status == status.strip().upper())
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def get_quotation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> Quotation:
        stmt = (
            select(Quotation)
            .where(Quotation.tenant_id == tenant_id, Quotation.id == quotation_id)
            .options(selectinload(Quotation.items))
        )
        if lock:
            stmt = stmt.with_for_update()
        quote = (await db.execute(stmt)).scalar_one_or_none()
        if not quote:
            raise NotFoundError(f"Quotation '{quotation_id}' was not found.")
        return quote

    @staticmethod
    async def create_quotation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: QuotationCreateRequest,
    ) -> tuple[Quotation, bool]:
        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        defaults = await get_document_defaults(db, tenant_id)
        q_date = payload.quotation_date or local_today
        val_days = payload.validity_days or int(defaults.get("quotation_validity_days", 30))
        v_date = payload.validity_date or (q_date + timedelta(days=val_days))
        if v_date < q_date:
            raise ValidationError("validity_date cannot precede quotation_date.")

        customer, billing_snap, pos_state = await resolve_customer_and_state(
            db, tenant_id, payload.customer_id, payload.place_of_supply_state_code
        )
        (
            resolved_lines,
            subtotal,
            discount_amt,
            taxable_amt,
            tax_amt,
            total_amt,
            agg_tax,
            requires_disc_approval,
        ) = await _price_document_lines(
            db,
            tenant_id,
            user_id,
            customer_id=customer.id,
            as_of_date=q_date,
            currency_code=currency,
            place_of_supply_state_code=pos_state,
            lines=payload.lines,
            gst_applicable=payload.gst_applicable,
            default_tax_configuration_id=payload.tax_configuration_id,
            override_supply_category=payload.override_supply_category,
        )

        alloc = await NumberingService.allocate_next_number(
            db, tenant_id, NumberingEntityType.QUOTATION.value, as_of_date=q_date
        )
        terms = payload.terms_and_conditions or await get_default_terms_text(
            db, tenant_id, "QUOTATION"
        )

        quote = Quotation(
            tenant_id=tenant_id,
            quotation_number=alloc.formatted_number,
            quotation_date=q_date,
            validity_date=v_date,
            customer_id=customer.id,
            inward_entry_id=payload.inward_entry_id,
            test_request_id=payload.test_request_id,
            billing_address_snapshot=billing_snap,
            site_address_snapshot=payload.site_address_snapshot,
            currency_code=currency,
            subtotal_amount=subtotal,
            discount_amount=discount_amt,
            taxable_amount=taxable_amt,
            tax_amount=tax_amt,
            tax_breakup_json={k: str(v) for k, v in agg_tax.items()},
            total_payable_amount=total_amt,
            terms_and_conditions=terms,
            prepared_by_user_id=user_id,
            authorized_by_user_id=None if requires_disc_approval else user_id,
            status="DRAFT",
            is_locked=False,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(quote)
        await db.flush()

        for line in resolved_lines:
            q_item = QuotationItem(
                tenant_id=tenant_id,
                quotation_id=quote.id,
                line_index=line["line_index"],
                description=line["description"],
                hsn_sac_code=line["hsn_sac_code"],
                quantity=line["quantity"],
                unit_rate=line["unit_rate"],
                discount_amount=line["discount_amount"],
                taxable_value=line["taxable_value"],
                tax_amount=line["tax_amount"],
                tax_breakup_json=line["tax_breakup_json"],
                line_total=line["line_total"],
                pricing_snapshot_id=line["pricing_snapshot_id"],
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(q_item)
            await db.flush()

            if line["inward_requested_test_id"]:
                db.add(
                    BillingLink(
                        tenant_id=tenant_id,
                        source_type="INWARD_REQUESTED_TEST",
                        source_id=line["inward_requested_test_id"],
                        quotation_item_id=q_item.id,
                        is_active_invoice_bill=False,
                    )
                )
            elif line["test_request_item_id"]:
                db.add(
                    BillingLink(
                        tenant_id=tenant_id,
                        source_type="TEST_REQUEST_ITEM",
                        source_id=line["test_request_item_id"],
                        quotation_item_id=q_item.id,
                        is_active_invoice_bill=False,
                    )
                )

        if requires_disc_approval:
            await BillingApprovalService.submit_approval(
                db,
                tenant_id,
                subject_type="QUOTATION_DISCOUNT",
                subject_id=quote.id,
                requested_by_user_id=user_id,
                amount=discount_amt,
                reason="Quotation discount exceeds laboratory threshold and requires authorization.",
                metadata={"quotation_number": quote.quotation_number},
            )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="QUOTATION",
            entity_id=quote.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "quotation_number": quote.quotation_number,
                "total_payable_amount": str(total_amt),
                "requires_discount_approval": requires_disc_approval,
            },
        )
        return await QuotationService.get_quotation(db, tenant_id, quote.id), requires_disc_approval

    @staticmethod
    async def decide_discount_approval(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
        user_id: uuid.UUID,
        decision: str,
        remarks: str | None = None,
    ) -> Quotation:
        quote = await QuotationService.get_quotation(db, tenant_id, quotation_id, lock=True)
        pending_req = await db.scalar(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.tenant_id == tenant_id,
                ApprovalRequest.subject_type == "QUOTATION_DISCOUNT",
                ApprovalRequest.subject_id == quote.id,
                ApprovalRequest.status == "PENDING",
            )
            .order_by(ApprovalRequest.requested_at.desc())
        )
        if not pending_req:
            raise NotFoundError(
                f"No pending discount approval request found for quotation '{quote.quotation_number}'."
            )
        resolved = await BillingApprovalService.decide_approval(
            db, tenant_id, pending_req.id, user_id, decision, remarks=remarks
        )
        if resolved.status == "APPROVED":
            quote.authorized_by_user_id = user_id
        quote.updated_by = user_id
        await db.flush()
        return await QuotationService.get_quotation(db, tenant_id, quote.id)

    @staticmethod
    async def transition_quotation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
        user_id: uuid.UUID,
        target_state: str,
        reason: str | None = None,
    ) -> Quotation:
        quote = await QuotationService.get_quotation(db, tenant_id, quotation_id, lock=True)
        pending_disc = await db.scalar(
            select(ApprovalRequest.id).where(
                ApprovalRequest.tenant_id == tenant_id,
                ApprovalRequest.subject_type == "QUOTATION_DISCOUNT",
                ApprovalRequest.subject_id == quote.id,
                ApprovalRequest.status == "PENDING",
            )
        )
        if pending_disc and target_state.strip().upper() not in ("CANCELLED", "REJECTED"):
            raise ValidationError(
                "Quotation has an unapproved excessive discount; approve the discount before sending or accepting."
            )

        target_def = await validate_workflow_transition(
            db, tenant_id, "QUOTATION", quote.status, target_state, reason=reason
        )
        prev_status = quote.status
        quote.status = target_def.state_code
        if target_def.locks_editing:
            quote.is_locked = True
        quote.updated_by = user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="QUOTATION",
            entity_id=quote.id,
            action="TRANSITION",
            changed_by_user_id=user_id,
            before_state={"status": prev_status},
            after_state={"status": quote.status},
            change_reason=reason,
        )
        return quote

    @staticmethod
    async def expire_overdue_quotations(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> int:
        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        cutoff = as_of_date or local_today
        candidates = list(
            (
                await db.scalars(
                    select(Quotation).where(
                        Quotation.tenant_id == tenant_id,
                        Quotation.status == "SENT",
                        Quotation.validity_date < cutoff,
                    )
                )
            ).all()
        )
        expired_state = await get_workflow_state(db, tenant_id, "QUOTATION", "EXPIRED")
        for q in candidates:
            q.status = expired_state.state_code
            q.is_locked = expired_state.locks_editing
        await db.flush()
        return len(candidates)

    @staticmethod
    async def build_quotation_html(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quote: Quotation,
    ) -> str:
        notice_lbl = await get_document_label(db, tenant_id, "QUOTATION_NOT_TAX_INVOICE")
        _, cust_name, _ = await resolve_customer_and_state(db, tenant_id, quote.customer_id)
        return render_financial_document_html(
            document_title="QUOTATION",
            mandatory_notice=notice_lbl.label_text,
            doc_number=quote.quotation_number,
            doc_date=quote.quotation_date.isoformat(),
            secondary_date_label="Valid Until",
            secondary_date_value=quote.validity_date.isoformat(),
            customer_name=cust_name or "",
            customer_address=quote.billing_address_snapshot,
            currency_code=quote.currency_code,
            items=[
                {
                    "description": it.description,
                    "hsn_sac_code": it.hsn_sac_code,
                    "quantity": it.quantity,
                    "unit_rate": it.unit_rate,
                    "discount_amount": it.discount_amount,
                    "taxable_value": it.taxable_value,
                    "tax_amount": it.tax_amount,
                    "line_total": it.line_total,
                }
                for it in quote.items
            ],
            subtotal_amount=quote.subtotal_amount,
            discount_amount=quote.discount_amount,
            taxable_amount=quote.taxable_amount,
            tax_amount=quote.tax_amount,
            total_amount=quote.total_payable_amount,
            terms_and_conditions=quote.terms_and_conditions,
        )

    @staticmethod
    async def generate_quotation_pdf(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
    ) -> Quotation:
        quote = await QuotationService.get_quotation(db, tenant_id, quotation_id, lock=True)
        html_str = await QuotationService.build_quotation_html(db, tenant_id, quote)
        key, sha256, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="quotations",
            filename=f"{quote.quotation_number.replace('/', '_')}.pdf",
            html_content=html_str,
        )
        quote.pdf_file_key = key
        quote.pdf_hash_sha256 = sha256
        await db.flush()
        return quote

    @staticmethod
    async def send_quotation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
        user_id: uuid.UUID,
        recipient_email: str,
        message: str | None = None,
    ) -> Quotation:
        quote = await QuotationService.get_quotation(db, tenant_id, quotation_id, lock=True)
        if quote.status == "DRAFT":
            quote = await QuotationService.transition_quotation(
                db, tenant_id, quotation_id, user_id, "SENT"
            )
        if not quote.pdf_file_key:
            quote = await QuotationService.generate_quotation_pdf(db, tenant_id, quotation_id)
        html_str = await QuotationService.build_quotation_html(db, tenant_id, quote)
        await record_billing_document_delivery(
            db,
            tenant_id=tenant_id,
            entity_type="QUOTATION",
            entity_id=quote.id,
            document_number=quote.quotation_number,
            recipient_email=recipient_email,
            actor_user_id=user_id,
            message=message,
            pdf_file_key=quote.pdf_file_key,
            attachment_filename=f"{quote.quotation_number.replace('/', '_')}.pdf",
            html_fallback=html_str,
        )
        from app.modules.billing.document_utils import emit_billing_lifecycle_event

        await emit_billing_lifecycle_event(
            db,
            tenant_id,
            event_code="QUOTATION_CREATED_OR_SENT",
            entity_type="QUOTATION",
            entity_id=quote.id,
            customer_id=quote.customer_id,
            actor_user_id=user_id,
            context_data={
                "document_number": quote.quotation_number,
                "document_date": quote.quotation_date.isoformat(),
                "validity_date": quote.validity_date.isoformat(),
                "currency_code": quote.currency_code,
                "total_amount": str(quote.total_payable_amount),
                "internal_notes": message or "",
            },
        )
        return quote

    @staticmethod
    async def convert_quotation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        quotation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: QuotationConvertRequest,
    ) -> ConversionResultResponse:
        quote = await QuotationService.get_quotation(db, tenant_id, quotation_id, lock=True)
        if quote.converted_at is not None or quote.status == "CONVERTED":
            raise ConflictError(f"Quotation '{quote.quotation_number}' has already been converted.")

        cur_state = await get_workflow_state(db, tenant_id, "QUOTATION", quote.status)
        if not cur_state.allows_billing:
            raise ValidationError(
                f"Quotation in state '{quote.status}' is not eligible for conversion (must be customer accepted)."
            )

        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        if quote.validity_date < local_today:
            raise ValidationError(
                f"Quotation '{quote.quotation_number}' expired on {quote.validity_date.isoformat()}."
            )

        await validate_workflow_transition(db, tenant_id, "QUOTATION", quote.status, "CONVERTED")

        if payload.target_type == "PROFORMA_INVOICE":
            defaults = await get_document_defaults(db, tenant_id)
            val_days = payload.validity_days or int(defaults.get("proforma_validity_days", 15))
            pi_num = (
                await NumberingService.allocate_next_number(
                    db,
                    tenant_id,
                    NumberingEntityType.PROFORMA_INVOICE.value,
                    as_of_date=local_today,
                )
            ).formatted_number
            mandatory_lbl = await get_document_label(db, tenant_id, "PROFORMA_NOT_TAX_INVOICE")
            pay_instr = await get_default_payment_instructions(db, tenant_id)
            terms = quote.terms_and_conditions or await get_default_terms_text(
                db, tenant_id, "PROFORMA_INVOICE"
            )
            pi = ProformaInvoice(
                tenant_id=tenant_id,
                proforma_number=pi_num,
                proforma_date=local_today,
                validity_date=local_today + timedelta(days=val_days),
                customer_id=quote.customer_id,
                quotation_id=quote.id,
                inward_entry_id=quote.inward_entry_id,
                currency_code=quote.currency_code,
                subtotal_amount=quote.subtotal_amount,
                discount_amount=quote.discount_amount,
                taxable_amount=quote.taxable_amount,
                tax_estimate_amount=quote.tax_amount,
                tax_breakup_json=quote.tax_breakup_json,
                total_amount=quote.total_payable_amount,
                payment_instructions=pay_instr,
                terms_and_conditions=terms,
                mandatory_marking_text=mandatory_lbl.label_text,
                status="ISSUED",
                is_locked=True,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(pi)
            await db.flush()

            for qi in quote.items:
                pi_item = ProformaInvoiceItem(
                    tenant_id=tenant_id,
                    proforma_invoice_id=pi.id,
                    line_index=qi.line_index,
                    description=qi.description,
                    hsn_sac_code=qi.hsn_sac_code,
                    quantity=qi.quantity,
                    unit_rate=qi.unit_rate,
                    discount_amount=qi.discount_amount,
                    taxable_value=qi.taxable_value,
                    tax_estimate_amount=qi.tax_amount,
                    line_total=qi.line_total,
                    pricing_snapshot_id=qi.pricing_snapshot_id,
                    created_by=user_id,
                    updated_by=user_id,
                )
                db.add(pi_item)
                await db.flush()
                link = await db.scalar(
                    select(BillingLink).where(BillingLink.quotation_item_id == qi.id)
                )
                if link:
                    link.proforma_item_id = pi_item.id

            quote.status = "CONVERTED"
            quote.is_locked = True
            quote.converted_at = datetime.now(UTC)
            quote.updated_by = user_id
            await db.flush()
            return ConversionResultResponse(
                source_id=quote.id,
                source_status=quote.status,
                target_type="PROFORMA_INVOICE",
                target_id=pi.id,
                target_number_or_ref=pi.proforma_number,
            )

        # Direct conversion to Draft Tax Invoice preserving immutable pricing snapshots & billing links
        inv = await _build_draft_invoice_from_source(
            db,
            tenant_id,
            user_id,
            customer_id=quote.customer_id,
            quotation_id=quote.id,
            proforma_invoice_id=None,
            inward_entry_id=quote.inward_entry_id,
            currency_code=quote.currency_code,
            subtotal=quote.subtotal_amount,
            discount=quote.discount_amount,
            taxable=quote.taxable_amount,
            tax_total=quote.tax_amount,
            total=quote.total_payable_amount,
            tax_breakup=quote.tax_breakup_json,
            due_days=payload.due_days,
            source_items=[
                {
                    "line_index": qi.line_index,
                    "description": qi.description,
                    "hsn_sac_code": qi.hsn_sac_code,
                    "quantity": qi.quantity,
                    "unit_rate": qi.unit_rate,
                    "discount_amount": qi.discount_amount,
                    "taxable_value": qi.taxable_value,
                    "tax_amount": qi.tax_amount,
                    "tax_breakup_json": qi.tax_breakup_json,
                    "line_total": qi.line_total,
                    "pricing_snapshot_id": qi.pricing_snapshot_id,
                    "quotation_item_id": qi.id,
                }
                for qi in quote.items
            ],
        )
        quote.status = "CONVERTED"
        quote.is_locked = True
        quote.converted_at = datetime.now(UTC)
        quote.updated_by = user_id
        await db.flush()
        return ConversionResultResponse(
            source_id=quote.id,
            source_status=quote.status,
            target_type="TAX_INVOICE",
            target_id=inv.id,
            target_number_or_ref=inv.draft_reference,
        )


async def _build_draft_invoice_from_source(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    customer_id: uuid.UUID,
    quotation_id: uuid.UUID | None,
    proforma_invoice_id: uuid.UUID | None,
    inward_entry_id: uuid.UUID | None,
    currency_code: str,
    subtotal: Decimal,
    discount: Decimal,
    taxable: Decimal,
    tax_total: Decimal,
    total: Decimal,
    tax_breakup: dict[str, Any],
    due_days: int | None,
    source_items: list[dict[str, Any]],
) -> Invoice:
    local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
    defaults = await get_document_defaults(db, tenant_id)
    d_days = (
        due_days if due_days is not None else int(defaults.get("invoice_due_days_fallback", 30))
    )
    customer, billing_snap, pos_state = await resolve_customer_and_state(db, tenant_id, customer_id)

    cgst = Decimal(str(tax_breakup.get("CGST", "0.00")))
    sgst = Decimal(str(tax_breakup.get("SGST", "0.00")))
    igst = Decimal(str(tax_breakup.get("IGST", "0.00")))
    cess = Decimal(str(tax_breakup.get("CESS", "0.00")))
    round_off = _q2(total - (taxable + tax_total))

    draft_ref = f"DRF-{uuid.uuid4().hex[:10].upper()}"
    inv = Invoice(
        tenant_id=tenant_id,
        invoice_number=None,
        draft_reference=draft_ref,
        invoice_date=local_today,
        due_date=local_today + timedelta(days=d_days),
        customer_id=customer_id,
        quotation_id=quotation_id,
        proforma_invoice_id=proforma_invoice_id,
        inward_entry_id=inward_entry_id,
        customer_snapshot_json={
            "name": customer.billing_name or customer.name,
            "address": billing_snap,
            "state_code": pos_state,
        },
        place_of_supply_state_code=pos_state,
        currency_code=currency_code,
        subtotal_amount=subtotal,
        discount_amount=discount,
        taxable_amount=taxable,
        cgst_amount=cgst,
        sgst_amount=sgst,
        igst_amount=igst,
        cess_amount=cess,
        round_off_amount=round_off,
        total_amount=total,
        tax_breakup_json=tax_breakup,
        status="DRAFT",
        is_locked=False,
        created_by=user_id,
        updated_by=user_id,
    )
    db.add(inv)
    await db.flush()

    for it in source_items:
        comps = _extract_component_amounts(it.get("tax_breakup_json") or {})
        l_cgst = comps.get("CGST", _ZERO)
        l_sgst = comps.get("SGST", _ZERO)
        l_igst = comps.get("IGST", _ZERO)
        l_cess = comps.get("CESS", _ZERO)
        l_rate_pct = (
            _q2((it["tax_amount"] / it["taxable_value"]) * Decimal("100.00"))
            if it["taxable_value"] > _ZERO
            else _ZERO
        )
        inv_item = InvoiceItem(
            tenant_id=tenant_id,
            invoice_id=inv.id,
            line_index=it["line_index"],
            description=it["description"],
            hsn_sac_code=it["hsn_sac_code"],
            quantity=it["quantity"],
            unit_rate=it["unit_rate"],
            discount_amount=it["discount_amount"],
            taxable_value=it["taxable_value"],
            gst_rate_percent=l_rate_pct,
            cgst_amount=l_cgst,
            sgst_amount=l_sgst,
            igst_amount=l_igst,
            cess_amount=l_cess,
            line_total=it["line_total"],
            tax_snapshot_json=it.get("tax_breakup_json") or {},
            pricing_snapshot_id=it["pricing_snapshot_id"],
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(inv_item)
        await db.flush()

        link: BillingLink | None = None
        if it.get("proforma_item_id"):
            link = await db.scalar(
                select(BillingLink).where(BillingLink.proforma_item_id == it["proforma_item_id"])
            )
        elif it.get("quotation_item_id"):
            link = await db.scalar(
                select(BillingLink).where(BillingLink.quotation_item_id == it["quotation_item_id"])
            )
        if link:
            link.invoice_item_id = inv_item.id
            link.is_active_invoice_bill = True

    await db.flush()
    return inv


class ProformaInvoiceService:
    """Lifecycle management for Proforma Invoices (separate sequence, non-posting, protected marking)."""

    @staticmethod
    async def list_proformas(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[ProformaInvoice]:
        stmt = (
            select(ProformaInvoice)
            .where(ProformaInvoice.tenant_id == tenant_id)
            .options(selectinload(ProformaInvoice.items))
            .order_by(ProformaInvoice.proforma_date.desc(), ProformaInvoice.created_at.desc())
        )
        if customer_id:
            stmt = stmt.where(ProformaInvoice.customer_id == customer_id)
        if status:
            stmt = stmt.where(ProformaInvoice.status == status.strip().upper())
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def get_proforma(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        proforma_id: uuid.UUID,
        *,
        lock: bool = False,
    ) -> ProformaInvoice:
        stmt = (
            select(ProformaInvoice)
            .where(ProformaInvoice.tenant_id == tenant_id, ProformaInvoice.id == proforma_id)
            .options(selectinload(ProformaInvoice.items))
        )
        if lock:
            stmt = stmt.with_for_update()
        pi = (await db.execute(stmt)).scalar_one_or_none()
        if not pi:
            raise NotFoundError(f"Proforma invoice '{proforma_id}' was not found.")
        return pi

    @staticmethod
    async def create_proforma(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ProformaCreateRequest,
    ) -> ProformaInvoice:
        local_today, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        defaults = await get_document_defaults(db, tenant_id)
        p_date = payload.proforma_date or local_today
        val_days = payload.validity_days or int(defaults.get("proforma_validity_days", 15))
        v_date = payload.validity_date or (p_date + timedelta(days=val_days))
        if v_date < p_date:
            raise ValidationError("validity_date cannot precede proforma_date.")

        customer, _billing_snap, pos_state = await resolve_customer_and_state(
            db, tenant_id, payload.customer_id, payload.place_of_supply_state_code
        )
        mandatory_lbl = await get_document_label(db, tenant_id, "PROFORMA_NOT_TAX_INVOICE")
        (
            resolved_lines,
            subtotal,
            discount_amt,
            taxable_amt,
            tax_amt,
            total_amt,
            agg_tax,
            _disc_flag,
        ) = await _price_document_lines(
            db,
            tenant_id,
            user_id,
            customer_id=customer.id,
            as_of_date=p_date,
            currency_code=currency,
            place_of_supply_state_code=pos_state,
            lines=payload.lines,
            gst_applicable=payload.gst_applicable,
            default_tax_configuration_id=payload.tax_configuration_id,
            override_supply_category=payload.override_supply_category,
        )

        alloc = await NumberingService.allocate_next_number(
            db, tenant_id, NumberingEntityType.PROFORMA_INVOICE.value, as_of_date=p_date
        )
        pay_instr = payload.payment_instructions or await get_default_payment_instructions(
            db, tenant_id
        )
        terms = payload.terms_and_conditions or await get_default_terms_text(
            db, tenant_id, "PROFORMA_INVOICE"
        )

        pi = ProformaInvoice(
            tenant_id=tenant_id,
            proforma_number=alloc.formatted_number,
            proforma_date=p_date,
            validity_date=v_date,
            customer_id=customer.id,
            quotation_id=payload.quotation_id,
            inward_entry_id=payload.inward_entry_id,
            currency_code=currency,
            subtotal_amount=subtotal,
            discount_amount=discount_amt,
            taxable_amount=taxable_amt,
            tax_estimate_amount=tax_amt,
            tax_breakup_json={k: str(v) for k, v in agg_tax.items()},
            total_amount=total_amt,
            payment_instructions=pay_instr,
            terms_and_conditions=terms,
            mandatory_marking_text=mandatory_lbl.label_text,
            status="DRAFT",
            is_locked=False,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(pi)
        await db.flush()

        for line in resolved_lines:
            pi_item = ProformaInvoiceItem(
                tenant_id=tenant_id,
                proforma_invoice_id=pi.id,
                line_index=line["line_index"],
                description=line["description"],
                hsn_sac_code=line["hsn_sac_code"],
                quantity=line["quantity"],
                unit_rate=line["unit_rate"],
                discount_amount=line["discount_amount"],
                taxable_value=line["taxable_value"],
                tax_estimate_amount=line["tax_amount"],
                line_total=line["line_total"],
                pricing_snapshot_id=line["pricing_snapshot_id"],
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(pi_item)
            await db.flush()

            if line["inward_requested_test_id"]:
                db.add(
                    BillingLink(
                        tenant_id=tenant_id,
                        source_type="INWARD_REQUESTED_TEST",
                        source_id=line["inward_requested_test_id"],
                        proforma_item_id=pi_item.id,
                        is_active_invoice_bill=False,
                    )
                )

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PROFORMA_INVOICE",
            entity_id=pi.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"proforma_number": pi.proforma_number, "total_amount": str(total_amt)},
        )
        return await ProformaInvoiceService.get_proforma(db, tenant_id, pi.id)

    @staticmethod
    async def transition_proforma(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        proforma_id: uuid.UUID,
        user_id: uuid.UUID,
        target_state: str,
        reason: str | None = None,
    ) -> ProformaInvoice:
        pi = await ProformaInvoiceService.get_proforma(db, tenant_id, proforma_id, lock=True)
        target_def = await validate_workflow_transition(
            db, tenant_id, "PROFORMA_INVOICE", pi.status, target_state, reason=reason
        )
        prev_status = pi.status
        pi.status = target_def.state_code
        if target_def.locks_editing:
            pi.is_locked = True
        pi.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PROFORMA_INVOICE",
            entity_id=pi.id,
            action="TRANSITION",
            changed_by_user_id=user_id,
            before_state={"status": prev_status},
            after_state={"status": pi.status},
            change_reason=reason,
        )
        if pi.status == "ISSUED":
            from app.modules.billing.document_utils import emit_billing_lifecycle_event

            await emit_billing_lifecycle_event(
                db,
                tenant_id,
                event_code="PROFORMA_ISSUED",
                entity_type="PROFORMA_INVOICE",
                entity_id=pi.id,
                customer_id=pi.customer_id,
                actor_user_id=user_id,
                context_data={
                    "document_number": pi.proforma_number,
                    "document_date": pi.proforma_date.isoformat(),
                    "validity_date": pi.validity_date.isoformat(),
                    "currency_code": pi.currency_code,
                    "total_amount": str(pi.total_amount),
                    "internal_notes": reason or "",
                },
            )
        return pi

    @staticmethod
    async def generate_proforma_pdf(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        proforma_id: uuid.UUID,
    ) -> ProformaInvoice:
        pi = await ProformaInvoiceService.get_proforma(db, tenant_id, proforma_id, lock=True)
        _, cust_name, _ = await resolve_customer_and_state(db, tenant_id, pi.customer_id)
        html_str = render_financial_document_html(
            document_title="PROFORMA INVOICE",
            mandatory_notice=pi.mandatory_marking_text,
            doc_number=pi.proforma_number,
            doc_date=pi.proforma_date.isoformat(),
            secondary_date_label="Valid Until",
            secondary_date_value=pi.validity_date.isoformat(),
            customer_name=cust_name or "",
            customer_address=None,
            currency_code=pi.currency_code,
            items=[
                {
                    "description": it.description,
                    "hsn_sac_code": it.hsn_sac_code,
                    "quantity": it.quantity,
                    "unit_rate": it.unit_rate,
                    "discount_amount": it.discount_amount,
                    "taxable_value": it.taxable_value,
                    "tax_amount": it.tax_estimate_amount,
                    "line_total": it.line_total,
                }
                for it in pi.items
            ],
            subtotal_amount=pi.subtotal_amount,
            discount_amount=pi.discount_amount,
            taxable_amount=pi.taxable_amount,
            tax_amount=pi.tax_estimate_amount,
            total_amount=pi.total_amount,
            payment_instructions=pi.payment_instructions,
            terms_and_conditions=pi.terms_and_conditions,
        )
        key, sha256, _ = await render_and_store_financial_pdf(
            tenant_id=tenant_id,
            category="proformas",
            filename=f"{pi.proforma_number.replace('/', '_')}.pdf",
            html_content=html_str,
        )
        pi.pdf_file_key = key
        pi.pdf_hash_sha256 = sha256
        await db.flush()
        return pi

    @staticmethod
    async def convert_to_invoice_draft(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        proforma_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ProformaConvertToInvoiceRequest,
    ) -> ConversionResultResponse:
        pi = await ProformaInvoiceService.get_proforma(db, tenant_id, proforma_id, lock=True)
        if pi.status == "CONVERTED":
            raise ConflictError(f"Proforma '{pi.proforma_number}' has already been converted.")

        state_def = await get_workflow_state(db, tenant_id, "PROFORMA_INVOICE", pi.status)
        if not state_def.allows_billing:
            raise ValidationError(
                f"Proforma in state '{pi.status}' cannot be converted to a Tax Invoice (must be ISSUED)."
            )

        await validate_workflow_transition(
            db, tenant_id, "PROFORMA_INVOICE", pi.status, "CONVERTED"
        )
        inv = await _build_draft_invoice_from_source(
            db,
            tenant_id,
            user_id,
            customer_id=pi.customer_id,
            quotation_id=pi.quotation_id,
            proforma_invoice_id=pi.id,
            inward_entry_id=pi.inward_entry_id,
            currency_code=pi.currency_code,
            subtotal=pi.subtotal_amount,
            discount=pi.discount_amount,
            taxable=pi.taxable_amount,
            tax_total=pi.tax_estimate_amount,
            total=pi.total_amount,
            tax_breakup=pi.tax_breakup_json,
            due_days=payload.due_days,
            source_items=[
                {
                    "line_index": item.line_index,
                    "description": item.description,
                    "hsn_sac_code": item.hsn_sac_code,
                    "quantity": item.quantity,
                    "unit_rate": item.unit_rate,
                    "discount_amount": item.discount_amount,
                    "taxable_value": item.taxable_value,
                    "tax_amount": item.tax_estimate_amount,
                    "tax_breakup_json": {},
                    "line_total": item.line_total,
                    "pricing_snapshot_id": item.pricing_snapshot_id,
                    "proforma_item_id": item.id,
                }
                for item in pi.items
            ],
        )
        if payload.customer_reference:
            inv.customer_reference = payload.customer_reference
        if payload.purchase_order_number:
            inv.purchase_order_number = payload.purchase_order_number

        pi.status = "CONVERTED"
        pi.is_locked = True
        pi.updated_by = user_id
        await db.flush()

        return ConversionResultResponse(
            source_id=pi.id,
            source_status=pi.status,
            target_type="TAX_INVOICE",
            target_id=inv.id,
            target_number_or_ref=inv.draft_reference,
        )

    @staticmethod
    async def create_bank_account(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: BankAccountCreateRequest,
    ) -> BankAccount:
        acct_raw = payload.account_number.strip()
        masked = f"****{acct_raw[-4:]}" if len(acct_raw) >= 4 else "****"
        enc = CustomerCrypto.encrypt_field(acct_raw) or acct_raw
        if payload.is_default:
            existing = list(
                (
                    await db.scalars(
                        select(BankAccount).where(
                            BankAccount.tenant_id == tenant_id,
                            BankAccount.is_default.is_(True),
                        )
                    )
                ).all()
            )
            for b in existing:
                b.is_default = False
        row = BankAccount(
            tenant_id=tenant_id,
            account_label=payload.account_label.strip(),
            bank_name=payload.bank_name.strip(),
            account_holder_name=payload.account_holder_name.strip(),
            account_number_masked=masked,
            encrypted_account_number=enc,
            ifsc_code=payload.ifsc_code.strip().upper() if payload.ifsc_code else None,
            branch_name=payload.branch_name.strip() if payload.branch_name else None,
            upi_id=payload.upi_id.strip() if payload.upi_id else None,
            is_default=payload.is_default,
            is_active=True,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(row)
        await db.flush()
        return row

    @staticmethod
    async def update_document_label(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        code: str,
        payload: DocumentLabelUpdateRequest,
    ) -> DocumentLabel:
        lbl = await get_document_label(db, tenant_id, code)
        if lbl.is_protected_mandatory and (not payload.is_active or not payload.label_text.strip()):
            raise ForbiddenError(
                f"Document label '{code}' is mandatory and protected; it cannot be disabled or removed."
            )
        if lbl.tenant_id is None:
            tenant_lbl = DocumentLabel(
                tenant_id=tenant_id,
                code=lbl.code,
                document_type=lbl.document_type,
                label_key=lbl.label_key,
                label_text=payload.label_text.strip(),
                locale=lbl.locale,
                is_protected_mandatory=lbl.is_protected_mandatory,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(tenant_lbl)
            await db.flush()
            return tenant_lbl
        lbl.label_text = payload.label_text.strip()
        lbl.is_active = payload.is_active
        lbl.updated_by = user_id
        await db.flush()
        return lbl
