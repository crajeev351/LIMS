"""Module 9 Part L9.3 — 8-Step Pricing Engine, Extra Charges, Immutable Snapshots & Billable Triggers."""

from __future__ import annotations

import decimal
import hashlib
import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.billing.models_config import (
    BillingTriggerPolicy,
    PricingChargeRule,
    ServicePricingSnapshot,
)
from app.modules.billing.models_ledger import BillingLink
from app.modules.billing.pricing_schemas import (
    BillableItemListResponse,
    BillableItemResponse,
    BillingTriggerPolicyUpdateRequest,
    ExtendedPricingRuleCreateRequest,
    ExtendedPricingRuleUpdateRequest,
    PricingChargeRuleCreateRequest,
    PricingChargeRuleUpdateRequest,
    PricingLineResult,
    PricingPreviewRequest,
    PricingPreviewResponse,
    SurchargeAppliedItem,
)
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.billing.tax_schemas import TaxCalculationLineInput, TaxCalculationRequest
from app.modules.billing.tax_service import TaxEngineService
from app.modules.catalogues.models import LaboratoryEnabledTest, TestPricingRule
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import Customer
from app.modules.inward.models import (
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    MaterialCategory,
    Sample,
)
from app.modules.reports.models import TestReport
from app.modules.scheduling.models import JobCardItem, TestRecord, TestRequest, TestRequestItem


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)


class PricingEngineService:
    """Implements the deterministic 8-step Module 9 pricing pipeline and billable trigger engine."""

    # ------------------------------------------------------------------
    # Extended Pricing Rules (TestPricingRule) & Charge Rules
    # ------------------------------------------------------------------

    @staticmethod
    async def list_pricing_rules(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        laboratory_enabled_test_id: uuid.UUID | None = None,
        pricing_dimension: str | None = None,
        is_active: bool | None = None,
    ) -> list[TestPricingRule]:
        stmt = (
            select(TestPricingRule)
            .where(TestPricingRule.tenant_id == tenant_id)
            .order_by(TestPricingRule.priority_order.asc(), TestPricingRule.effective_from.desc())
        )
        if laboratory_enabled_test_id is not None:
            stmt = stmt.where(
                TestPricingRule.laboratory_enabled_test_id == laboratory_enabled_test_id
            )
        if pricing_dimension is not None:
            stmt = stmt.where(TestPricingRule.pricing_dimension == pricing_dimension)
        if is_active is not None:
            stmt = stmt.where(TestPricingRule.is_active.is_(is_active))
        return list((await db.scalars(stmt)).all())

    @staticmethod
    async def create_pricing_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExtendedPricingRuleCreateRequest,
    ) -> TestPricingRule:
        enabled_test = await db.scalar(
            select(LaboratoryEnabledTest).where(
                LaboratoryEnabledTest.id == payload.laboratory_enabled_test_id,
                LaboratoryEnabledTest.tenant_id == tenant_id,
            )
        )
        if not enabled_test:
            raise NotFoundError(
                f"Enabled laboratory test '{payload.laboratory_enabled_test_id}' was not found."
            )

        is_discount_rule = payload.pricing_dimension in ("BULK_DISCOUNT", "CATEGORY_DISCOUNT")
        if is_discount_rule:
            if payload.discount_percent is None:
                raise ValidationError(
                    "discount_percent is required for BULK_DISCOUNT / CATEGORY_DISCOUNT rules."
                )
        elif payload.rate < enabled_test.minimum_price:
            raise ValidationError(
                f"Configured rate ({payload.rate}) cannot be lower than minimum floor price ({enabled_test.minimum_price})."
            )

        rule = TestPricingRule(
            tenant_id=tenant_id,
            laboratory_enabled_test_id=enabled_test.id,
            pricing_dimension=payload.pricing_dimension,
            customer_id=payload.customer_id,
            section_id=payload.section_id,
            material_category_code=(
                payload.material_category_code.strip().upper()
                if payload.material_category_code
                else None
            ),
            contract_code=payload.contract_code.strip() if payload.contract_code else None,
            min_quantity=payload.min_quantity,
            rate=payload.rate,
            discount_percent=payload.discount_percent,
            priority_order=payload.priority_order,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            is_active=payload.is_active,
        )
        db.add(rule)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING",
            entity_id=rule.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "dimension": rule.pricing_dimension,
                "rate": str(rule.rate),
                "discount_percent": str(rule.discount_percent)
                if rule.discount_percent is not None
                else None,
            },
        )
        return rule

    @staticmethod
    async def update_pricing_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        rule_id: uuid.UUID,
        payload: ExtendedPricingRuleUpdateRequest,
    ) -> TestPricingRule:
        rule = await db.scalar(
            select(TestPricingRule).where(
                TestPricingRule.id == rule_id,
                TestPricingRule.tenant_id == tenant_id,
            )
        )
        if not rule:
            raise NotFoundError(f"Pricing rule '{rule_id}' was not found.")

        enabled_test = await db.scalar(
            select(LaboratoryEnabledTest).where(
                LaboratoryEnabledTest.id == rule.laboratory_enabled_test_id,
                LaboratoryEnabledTest.tenant_id == tenant_id,
            )
        )
        before = {
            "rate": str(rule.rate),
            "discount_percent": str(rule.discount_percent)
            if rule.discount_percent is not None
            else None,
            "is_active": rule.is_active,
        }
        if payload.rate is not None:
            if (
                rule.pricing_dimension not in ("BULK_DISCOUNT", "CATEGORY_DISCOUNT")
                and enabled_test is not None
                and payload.rate < enabled_test.minimum_price
            ):
                raise ValidationError(
                    f"Updated rate ({payload.rate}) cannot be lower than minimum floor price ({enabled_test.minimum_price})."
                )
            rule.rate = payload.rate
        if payload.discount_percent is not None:
            rule.discount_percent = payload.discount_percent
        if payload.min_quantity is not None:
            rule.min_quantity = payload.min_quantity
        if payload.priority_order is not None:
            rule.priority_order = payload.priority_order
        if payload.effective_from is not None:
            rule.effective_from = payload.effective_from
        if payload.effective_to is not None:
            if payload.effective_to < rule.effective_from:
                raise ValidationError("effective_to cannot precede effective_from")
            rule.effective_to = payload.effective_to
        if payload.is_active is not None:
            rule.is_active = payload.is_active

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING",
            entity_id=rule.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "rate": str(rule.rate),
                "discount_percent": str(rule.discount_percent)
                if rule.discount_percent is not None
                else None,
                "is_active": rule.is_active,
            },
            change_reason=payload.change_reason,
        )
        return rule

    @staticmethod
    async def list_charge_rules(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        is_active: bool | None = None,
    ) -> list[PricingChargeRule]:
        stmt = (
            select(PricingChargeRule)
            .where(PricingChargeRule.tenant_id == tenant_id)
            .order_by(PricingChargeRule.code.asc())
        )
        if is_active is not None:
            stmt = stmt.where(PricingChargeRule.is_active.is_(is_active))
        return list((await db.scalars(stmt)).all())

    @staticmethod
    async def create_charge_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: PricingChargeRuleCreateRequest,
    ) -> PricingChargeRule:
        code = payload.code.strip().upper()
        exists = await db.scalar(
            select(PricingChargeRule.id).where(
                PricingChargeRule.tenant_id == tenant_id,
                PricingChargeRule.code == code,
            )
        )
        if exists:
            raise ConflictError(f"Pricing charge rule '{code}' already exists.")
        if payload.tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.tax_configuration_id
            )

        row = PricingChargeRule(
            tenant_id=tenant_id,
            charge_type=payload.charge_type,
            code=code,
            display_name=payload.display_name.strip(),
            calculation_mode=payload.calculation_mode,
            amount_or_percent=payload.amount_or_percent,
            hsn_sac_code=payload.hsn_sac_code.strip().upper() if payload.hsn_sac_code else None,
            tax_configuration_id=payload.tax_configuration_id,
            is_active=payload.is_active,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(row)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING_CHARGE_RULE",
            entity_id=row.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "code": row.code,
                "charge_type": row.charge_type,
                "amount": str(row.amount_or_percent),
            },
        )
        return row

    @staticmethod
    async def update_charge_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        rule_id: uuid.UUID,
        payload: PricingChargeRuleUpdateRequest,
    ) -> PricingChargeRule:
        row = await db.scalar(
            select(PricingChargeRule).where(
                PricingChargeRule.id == rule_id,
                PricingChargeRule.tenant_id == tenant_id,
            )
        )
        if not row:
            raise NotFoundError(f"Charge rule '{rule_id}' was not found.")
        before = {"amount_or_percent": str(row.amount_or_percent), "is_active": row.is_active}
        if payload.display_name is not None:
            row.display_name = payload.display_name.strip()
        if payload.calculation_mode is not None:
            row.calculation_mode = payload.calculation_mode
        if payload.amount_or_percent is not None:
            row.amount_or_percent = payload.amount_or_percent
        if payload.hsn_sac_code is not None:
            row.hsn_sac_code = payload.hsn_sac_code.strip().upper()
        if payload.tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.tax_configuration_id
            )
            row.tax_configuration_id = payload.tax_configuration_id
        if payload.is_active is not None:
            row.is_active = payload.is_active
        row.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING_CHARGE_RULE",
            entity_id=row.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "amount_or_percent": str(row.amount_or_percent),
                "is_active": row.is_active,
            },
            change_reason=payload.change_reason,
        )
        return row

    # ------------------------------------------------------------------
    # Billing Trigger Policy
    # ------------------------------------------------------------------

    @staticmethod
    async def get_trigger_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> BillingTriggerPolicy:
        policy = await db.scalar(
            select(BillingTriggerPolicy).where(BillingTriggerPolicy.tenant_id == tenant_id)
        )
        if not policy:
            catalogue = await load_policies_and_labels_catalogue()
            default_cfg = catalogue.get("default_billing_trigger_policy", {})
            policy = BillingTriggerPolicy(
                tenant_id=tenant_id,
                trigger_mode=str(default_cfg.get("trigger_mode", "ON_TEST_CONFIRMED")),
                exclude_internal_retests=bool(default_cfg.get("exclude_internal_retests", True)),
                is_active=True,
            )
            db.add(policy)
            await db.flush()
        return policy

    @staticmethod
    async def update_trigger_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: BillingTriggerPolicyUpdateRequest,
    ) -> BillingTriggerPolicy:
        policy = await PricingEngineService.get_trigger_policy(db, tenant_id)
        before = {
            "trigger_mode": policy.trigger_mode,
            "exclude_internal_retests": policy.exclude_internal_retests,
        }
        policy.trigger_mode = payload.trigger_mode
        policy.exclude_internal_retests = payload.exclude_internal_retests
        policy.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="BILLING_TRIGGER_POLICY",
            entity_id=policy.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "trigger_mode": policy.trigger_mode,
                "exclude_internal_retests": policy.exclude_internal_retests,
            },
            change_reason=payload.change_reason,
        )
        return policy

    # ------------------------------------------------------------------
    # Deterministic 8-Step Pricing Resolution & Snapshot Persistence
    # ------------------------------------------------------------------

    @staticmethod
    async def calculate_pricing(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: PricingPreviewRequest,
        *,
        persist_snapshot: bool = False,
        user_id: uuid.UUID | None = None,
    ) -> PricingPreviewResponse:
        """Execute Spec Section 4's exact 8-step pricing precedence & optionally freeze snapshots."""
        as_of_date = payload.as_of_date or date.today()
        op_settings = await db.scalar(
            select(LaboratoryOperationalSettings)
            .where(LaboratoryOperationalSettings.tenant_id == tenant_id)
            .limit(1)
        )
        if not op_settings or not op_settings.currency_code:
            if not payload.allow_legacy_rate_fallback:
                raise ValidationError(
                    "Laboratory operational currency setting must be configured before pricing calculation."
                )
            currency_code = op_settings.currency_code if op_settings else ""
        else:
            currency_code = op_settings.currency_code

        customer_obj: Customer | None = None
        if payload.customer_id is not None:
            customer_obj = await db.scalar(
                select(Customer).where(
                    Customer.id == payload.customer_id,
                    Customer.tenant_id == tenant_id,
                )
            )
            if not customer_obj and not payload.allow_legacy_rate_fallback:
                raise NotFoundError(f"Customer '{payload.customer_id}' was not found.")

        charge_rules_map = {
            cr.code: cr
            for cr in await PricingEngineService.list_charge_rules(db, tenant_id, is_active=True)
        }

        subtotal_acc = Decimal("0.00")
        discount_acc = Decimal("0.00")
        surcharge_acc = Decimal("0.00")
        taxable_acc = Decimal("0.00")
        tax_acc = Decimal("0.00")
        results: list[PricingLineResult] = []

        for idx, line in enumerate(payload.lines, start=1):
            # Resolve enabled test by lab_test_id or master_test_id
            et_stmt = (
                select(LaboratoryEnabledTest)
                .options(selectinload(LaboratoryEnabledTest.master_test))
                .where(
                    LaboratoryEnabledTest.tenant_id == tenant_id,
                    LaboratoryEnabledTest.is_enabled.is_(True),
                )
            )
            if line.lab_test_id is not None:
                et_stmt = et_stmt.where(LaboratoryEnabledTest.id == line.lab_test_id)
            elif line.master_test_id is not None:
                et_stmt = et_stmt.where(LaboratoryEnabledTest.master_test_id == line.master_test_id)
            else:
                raise ValidationError(
                    "Either lab_test_id or master_test_id is required on each pricing line."
                )

            enabled_test = await db.scalar(et_stmt)
            if not enabled_test:
                raise NotFoundError("Requested laboratory test is not enabled or unavailable.")

            # Fetch effective rules on as_of_date
            active_rules = list(
                (
                    await db.scalars(
                        select(TestPricingRule)
                        .where(
                            TestPricingRule.tenant_id == tenant_id,
                            TestPricingRule.laboratory_enabled_test_id == enabled_test.id,
                            TestPricingRule.is_active.is_(True),
                            TestPricingRule.effective_from <= as_of_date,
                            or_(
                                TestPricingRule.effective_to.is_(None),
                                TestPricingRule.effective_to >= as_of_date,
                            ),
                        )
                        .order_by(
                            TestPricingRule.priority_order.asc(),
                            TestPricingRule.effective_from.desc(),
                            TestPricingRule.created_at.desc(),
                        )
                    )
                ).all()
            )

            # Step 1: Lab Base Price
            base_rate = enabled_test.standard_price
            applied_rate = base_rate
            pricing_source = "STANDARD_RATE"
            selected_rule: TestPricingRule | None = None

            # Step 2: Customer-Specific Contractual Rate
            if payload.customer_id is not None:
                for r in active_rules:
                    if (
                        r.pricing_dimension == "CUSTOMER_RATE"
                        and r.customer_id == payload.customer_id
                        and r.min_quantity <= line.quantity
                    ):
                        applied_rate = r.rate
                        pricing_source = "CUSTOMER_RATE"
                        selected_rule = r
                        break

            # Step 3: Contract -> Material -> Section Rate (when Step 2 did not match)
            eff_contract = line.contract_code or payload.contract_code
            eff_section = line.section_id or enabled_test.section_id
            eff_material = (
                line.material_category_code.strip().upper() if line.material_category_code else None
            )

            if selected_rule is None and eff_contract:
                for r in active_rules:
                    if (
                        r.pricing_dimension == "CONTRACT_RATE"
                        and r.contract_code == eff_contract
                        and (r.customer_id is None or r.customer_id == payload.customer_id)
                        and r.min_quantity <= line.quantity
                    ):
                        applied_rate = r.rate
                        pricing_source = "CONTRACT_RATE"
                        selected_rule = r
                        break

            if selected_rule is None and eff_material:
                for r in active_rules:
                    if (
                        r.pricing_dimension == "MATERIAL_RATE"
                        and r.material_category_code == eff_material
                        and (r.customer_id is None or r.customer_id == payload.customer_id)
                        and r.min_quantity <= line.quantity
                    ):
                        applied_rate = r.rate
                        pricing_source = "MATERIAL_RATE"
                        selected_rule = r
                        break

            if selected_rule is None and eff_section is not None:
                for r in active_rules:
                    if (
                        r.pricing_dimension == "SECTION_RATE"
                        and r.section_id == eff_section
                        and (r.customer_id is None or r.customer_id == payload.customer_id)
                        and r.min_quantity <= line.quantity
                    ):
                        applied_rate = r.rate
                        pricing_source = "SECTION_RATE"
                        selected_rule = r
                        break

            gross_line = _q2(applied_rate * line.quantity)
            subtotal_acc += gross_line

            # Step 4: Bulk Quantity / Category Discount (also preserve rule-level discount on Customer/Contract/Material/Section rules)
            discount_percent = (
                (selected_rule.discount_percent or Decimal("0.00"))
                if selected_rule is not None
                else Decimal("0.00")
            )
            discount_rule: TestPricingRule | None = (
                selected_rule if discount_percent > Decimal("0.00") else None
            )
            bulk_candidates = [
                r
                for r in active_rules
                if r.pricing_dimension == "BULK_DISCOUNT"
                and r.min_quantity <= line.quantity
                and (r.customer_id is None or r.customer_id == payload.customer_id)
                and (r.discount_percent or Decimal("0.00")) > Decimal("0.00")
            ]
            if bulk_candidates:
                bulk_candidates.sort(key=lambda r: (r.priority_order, -r.min_quantity))
                cand_disc = bulk_candidates[0].discount_percent or Decimal("0.00")
                if cand_disc >= discount_percent:
                    discount_rule = bulk_candidates[0]
                    discount_percent = cand_disc
            elif customer_obj is not None:
                cat_candidates = [
                    r
                    for r in active_rules
                    if r.pricing_dimension == "CATEGORY_DISCOUNT"
                    and (r.contract_code is None or r.contract_code == customer_obj.category)
                    and (r.customer_id is None or r.customer_id == payload.customer_id)
                    and r.min_quantity <= line.quantity
                    and (r.discount_percent or Decimal("0.00")) > Decimal("0.00")
                ]
                if cat_candidates:
                    cand_disc = cat_candidates[0].discount_percent or Decimal("0.00")
                    if cand_disc >= discount_percent:
                        discount_rule = cat_candidates[0]
                        discount_percent = cand_disc

            discount_amount = _q2(gross_line * (discount_percent / Decimal("100")))
            net_after_discount = gross_line - discount_amount

            # Step 5: Minimum Charge Floor + Additional/Extra Charges
            min_floor = _q2(enabled_test.minimum_price * line.quantity)
            min_applied = False
            if net_after_discount < min_floor:
                net_after_discount = min_floor
                discount_amount = max(Decimal("0.00"), gross_line - net_after_discount)
                min_applied = True
            discount_acc += discount_amount

            applied_surcharges: list[SurchargeAppliedItem] = []
            extra_total = Decimal("0.00")
            for raw_code in line.charge_rule_codes:
                code_u = raw_code.strip().upper()
                c_rule = charge_rules_map.get(code_u)
                if not c_rule:
                    raise NotFoundError(f"Pricing charge rule '{raw_code}' not found or inactive.")
                if c_rule.calculation_mode == "PERCENT_OF_BASE":
                    s_amt = _q2(net_after_discount * (c_rule.amount_or_percent / Decimal("100")))
                else:
                    s_amt = _q2(c_rule.amount_or_percent)
                extra_total += s_amt
                applied_surcharges.append(
                    SurchargeAppliedItem(
                        code=c_rule.code,
                        charge_type=c_rule.charge_type,
                        display_name=c_rule.display_name,
                        calculation_mode=c_rule.calculation_mode,
                        amount=s_amt,
                    )
                )
            surcharge_acc += extra_total
            taxable_val = _q2(net_after_discount + extra_total)
            taxable_acc += taxable_val

            # Steps 6 & 7: Tax Engine & Configured Rounding
            eff_tax_cfg_id = line.override_tax_configuration_id or enabled_test.tax_configuration_id
            eff_hsn_id = enabled_test.hsn_sac_id
            eff_supply_override = line.override_supply_category or payload.override_supply_category

            hsn_code_resolved: str | None = enabled_test.sac_code
            supply_category_resolved: str | None = eff_supply_override
            tax_breakdown_json: dict[str, Any] = {}
            line_tax_amount = Decimal("0.00")
            line_total = taxable_val

            if not payload.gst_applicable:
                supply_category_resolved = "EXEMPT"
                eff_tax_cfg_id = None
                tax_breakdown_json = {
                    "gst_applicable": False,
                    "supply_category": "EXEMPT",
                    "total_rate_percent": "0.00",
                    "components": [],
                }
            else:
                if eff_tax_cfg_id is None and eff_hsn_id is None:
                    eff_tax_cfg_id = await TaxEngineService.resolve_default_tax_config_id(
                        db,
                        tenant_id,
                        as_of_date=as_of_date,
                        hsn_sac_id=eff_hsn_id,
                        hsn_sac_code=enabled_test.sac_code,
                    )

                if eff_tax_cfg_id is not None or eff_hsn_id is not None:
                    customer_has_state = bool(
                        customer_obj and (customer_obj.state_code or customer_obj.encrypted_gstin)
                    )
                    fallback_supply = eff_supply_override or (
                        "INTRA_STATE"
                        if (not customer_has_state and payload.place_of_supply_state_code is None)
                        else None
                    )
                    tax_res = await TaxEngineService.calculate_tax(
                        db,
                        tenant_id,
                        TaxCalculationRequest(
                            customer_id=payload.customer_id,
                            as_of_date=as_of_date,
                            place_of_supply_state_code=payload.place_of_supply_state_code,
                            override_supply_category=fallback_supply,
                            is_reverse_charge=payload.is_reverse_charge,
                            rounding_rule_code=payload.rounding_rule_code,
                            lines=[
                                TaxCalculationLineInput(
                                    taxable_value=taxable_val,
                                    tax_configuration_id=eff_tax_cfg_id,
                                    hsn_sac_id=eff_hsn_id,
                                    override_supply_category=fallback_supply,
                                )
                            ],
                        ),
                    )
                    t_line = tax_res.lines[0]
                    eff_tax_cfg_id = t_line.tax_configuration_id
                    hsn_code_resolved = t_line.hsn_sac_code or hsn_code_resolved
                    supply_category_resolved = t_line.supply_category
                    line_tax_amount = tax_res.total_tax_amount
                    line_total = tax_res.grand_total
                    tax_breakdown_json = {
                        "gst_applicable": True,
                        "tax_configuration_id": str(t_line.tax_configuration_id),
                        "tax_rule_id": str(t_line.tax_rule_id),
                        "supply_category": t_line.supply_category,
                        "total_rate_percent": str(t_line.total_tax_rate_percent),
                        "is_reverse_charge": t_line.is_reverse_charge,
                        "rounding_rule_code": tax_res.rounding_rule_code,
                        "round_off_amount": str(tax_res.round_off_amount),
                        "components": [
                            {
                                "component_code": c.component_code,
                                "rate_percent": str(c.rate_percent),
                                "tax_amount": str(c.tax_amount),
                            }
                            for c in t_line.components
                        ],
                    }
                elif payload.allow_legacy_rate_fallback:
                    rate_pct = enabled_test.gst_rate_percent
                    line_tax_amount = _q2(taxable_val * (rate_pct / Decimal("100")))
                    line_total = taxable_val + line_tax_amount
                    tax_breakdown_json = {
                        "legacy_gst_rate_percent": str(rate_pct),
                        "components": [],
                    }
                else:
                    supply_category_resolved = "EXEMPT"
                    tax_breakdown_json = {
                        "gst_applicable": False,
                        "supply_category": "EXEMPT",
                        "total_rate_percent": "0.00",
                        "components": [],
                    }

            tax_acc += line_tax_amount

            # Step 8: Optional Immutable Snapshot Creation
            snapshot_id: uuid.UUID | None = None
            rule_id_used = (selected_rule.id if selected_rule else None) or (
                discount_rule.id if discount_rule else None
            )
            if persist_snapshot:
                canon = json.dumps(
                    {
                        "lab_test_id": str(enabled_test.id),
                        "customer_id": str(payload.customer_id) if payload.customer_id else None,
                        "pricing_source": pricing_source,
                        "applied_unit_rate": str(applied_rate),
                        "quantity": str(line.quantity),
                        "discount_amount": str(discount_amount),
                        "additional_charges_amount": str(extra_total),
                        "taxable_value": str(taxable_val),
                        "tax_amount": str(line_tax_amount),
                        "line_total": str(line_total),
                        "as_of_date": as_of_date.isoformat(),
                    },
                    sort_keys=True,
                )
                snap = ServicePricingSnapshot(
                    tenant_id=tenant_id,
                    master_test_id=enabled_test.master_test_id,
                    lab_test_id=enabled_test.id,
                    customer_id=payload.customer_id,
                    pricing_rule_id=rule_id_used,
                    pricing_source=pricing_source,
                    currency_code=currency_code,
                    base_unit_rate=base_rate,
                    applied_unit_rate=applied_rate,
                    quantity=line.quantity,
                    discount_percent=discount_percent,
                    discount_amount=discount_amount,
                    additional_charges_amount=extra_total,
                    surcharges_breakdown_json=[
                        s.model_dump(mode="json") for s in applied_surcharges
                    ],
                    minimum_charge_applied=min_applied,
                    taxable_value=taxable_val,
                    tax_configuration_id=eff_tax_cfg_id,
                    hsn_sac_code=hsn_code_resolved,
                    supply_category=supply_category_resolved,
                    tax_breakdown_json=tax_breakdown_json,
                    tax_amount=line_tax_amount,
                    line_total=line_total,
                    effective_date_used=as_of_date,
                    snapshot_hash_sha256=hashlib.sha256(canon.encode()).hexdigest(),
                    created_by=user_id,
                    updated_by=user_id,
                )
                db.add(snap)
                await db.flush()
                snapshot_id = snap.id

            results.append(
                PricingLineResult(
                    line_index=idx,
                    master_test_id=enabled_test.master_test_id,
                    lab_test_id=enabled_test.id,
                    pricing_rule_id=rule_id_used,
                    pricing_source=pricing_source,
                    currency_code=currency_code,
                    base_unit_rate=base_rate,
                    applied_unit_rate=applied_rate,
                    quantity=line.quantity,
                    discount_percent=discount_percent,
                    discount_amount=discount_amount,
                    minimum_charge_applied=min_applied,
                    surcharges=applied_surcharges,
                    additional_charges_amount=extra_total,
                    taxable_value=taxable_val,
                    tax_configuration_id=eff_tax_cfg_id,
                    hsn_sac_code=hsn_code_resolved,
                    supply_category=supply_category_resolved,
                    tax_breakdown_json=tax_breakdown_json,
                    tax_amount=line_tax_amount,
                    line_total=line_total,
                    effective_date_used=as_of_date,
                    pricing_snapshot_id=snapshot_id,
                )
            )

        grand_total = sum((r.line_total for r in results), Decimal("0.00"))
        round_off = _q2(grand_total - (taxable_acc + tax_acc))
        return PricingPreviewResponse(
            as_of_date=as_of_date,
            currency_code=currency_code,
            subtotal_amount=subtotal_acc,
            discount_amount=discount_acc,
            additional_charges_amount=surcharge_acc,
            taxable_amount=taxable_acc,
            tax_amount=tax_acc,
            round_off_amount=round_off,
            grand_total=grand_total,
            lines=results,
        )

    @staticmethod
    async def get_snapshot(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        snapshot_id: uuid.UUID,
    ) -> ServicePricingSnapshot:
        snap = await db.scalar(
            select(ServicePricingSnapshot).where(
                ServicePricingSnapshot.id == snapshot_id,
                ServicePricingSnapshot.tenant_id == tenant_id,
            )
        )
        if not snap:
            raise NotFoundError(f"Service pricing snapshot '{snapshot_id}' was not found.")
        return snap

    # ------------------------------------------------------------------
    # Billable Items Discovery (Trigger Policy + Retest + BillingLinks)
    # ------------------------------------------------------------------

    @staticmethod
    async def list_billable_items(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        customer_id: uuid.UUID | None = None,
        inward_entry_id: uuid.UUID | None = None,
        include_retests: bool = False,
    ) -> BillableItemListResponse:
        """Discover unbilled operational items matching the active BillingTriggerPolicy."""
        policy = await PricingEngineService.get_trigger_policy(db, tenant_id)
        catalogue = await load_policies_and_labels_catalogue()
        status_cfg = catalogue.get("trigger_status_mapping", {})
        mode = policy.trigger_mode
        exclude_retests = policy.exclude_internal_retests and not include_retests

        op_settings = await db.scalar(
            select(LaboratoryOperationalSettings)
            .where(LaboratoryOperationalSettings.tenant_id == tenant_id)
            .limit(1)
        )
        currency_code = op_settings.currency_code if op_settings else None

        active_billed_links = list(
            (
                await db.execute(
                    select(BillingLink.source_type, BillingLink.source_id).where(
                        BillingLink.tenant_id == tenant_id,
                        BillingLink.is_active_invoice_bill.is_(True),
                        BillingLink.invoice_item_id.is_not(None),
                    )
                )
            ).all()
        )
        billed_set = {(row[0], row[1]) for row in active_billed_links}

        today_ref = date.today()
        cust_rules_stmt = (
            select(TestPricingRule)
            .where(
                TestPricingRule.tenant_id == tenant_id,
                TestPricingRule.pricing_dimension == "CUSTOMER_RATE",
                TestPricingRule.is_active.is_(True),
                TestPricingRule.effective_from <= today_ref,
                or_(
                    TestPricingRule.effective_to.is_(None),
                    TestPricingRule.effective_to >= today_ref,
                ),
            )
            .order_by(
                TestPricingRule.priority_order.asc(),
                TestPricingRule.effective_from.desc(),
                TestPricingRule.created_at.desc(),
            )
        )
        if customer_id is not None:
            cust_rules_stmt = cust_rules_stmt.where(TestPricingRule.customer_id == customer_id)
        cust_rate_map: dict[tuple[uuid.UUID, uuid.UUID], TestPricingRule] = {}
        for cr in (await db.scalars(cust_rules_stmt)).all():
            if cr.customer_id is not None:
                key = (cr.customer_id, cr.laboratory_enabled_test_id)
                if key not in cust_rate_map and cr.min_quantity <= Decimal("1"):
                    cust_rate_map[key] = cr

        def _estimate_customer_amount(
            c_id: uuid.UUID,
            et_obj: LaboratoryEnabledTest,
            qty: Decimal,
            fallback_rate: Decimal,
        ) -> Decimal:
            rule = cust_rate_map.get((c_id, et_obj.id))
            if rule is not None and rule.min_quantity <= qty:
                unit_r = rule.rate if rule.rate is not None else fallback_rate
                disc_p = rule.discount_percent or Decimal("0.00")
                gross = _q2(unit_r * qty)
                net = gross - _q2(gross * (disc_p / Decimal("100")))
                floor = _q2(et_obj.minimum_price * qty)
                return max(net, floor) if net < floor else _q2(net)
            return _q2(fallback_rate * qty)

        items: list[BillableItemResponse] = []

        if mode in ("ON_INWARD_ACCEPTED", "MANUAL_SELECTION"):
            accepted_statuses = status_cfg.get("ON_INWARD_ACCEPTED", [])
            excluded_test_statuses = status_cfg.get("ON_INWARD_EXCLUDED_TEST_STATUSES", [])
            stmt_inw = (
                select(
                    InwardRequestedTest,
                    Sample,
                    InwardItem,
                    InwardEntry,
                    LaboratoryEnabledTest,
                    MaterialCategory.code,
                )
                .join(Sample, InwardRequestedTest.sample_id == Sample.id)
                .join(InwardItem, Sample.inward_item_id == InwardItem.id)
                .join(InwardEntry, Sample.inward_entry_id == InwardEntry.id)
                .join(
                    LaboratoryEnabledTest,
                    InwardRequestedTest.lab_test_id == LaboratoryEnabledTest.id,
                )
                .options(selectinload(LaboratoryEnabledTest.master_test))
                .outerjoin(MaterialCategory, InwardItem.material_category_id == MaterialCategory.id)
                .where(InwardRequestedTest.tenant_id == tenant_id)
            )
            if mode == "ON_INWARD_ACCEPTED" and accepted_statuses:
                stmt_inw = stmt_inw.where(InwardEntry.status.in_(accepted_statuses))
            if excluded_test_statuses:
                stmt_inw = stmt_inw.where(InwardRequestedTest.status.notin_(excluded_test_statuses))
            if customer_id is not None:
                stmt_inw = stmt_inw.where(InwardEntry.customer_id == customer_id)
            if inward_entry_id is not None:
                stmt_inw = stmt_inw.where(InwardEntry.id == inward_entry_id)

            for req_test, _smp, _item, inw, et, mat_code in (await db.execute(stmt_inw)).all():
                if ("INWARD_REQUESTED_TEST", req_test.id) in billed_set:
                    continue
                items.append(
                    BillableItemResponse(
                        source_type="INWARD_REQUESTED_TEST",
                        source_id=req_test.id,
                        inward_entry_id=inw.id,
                        inward_number=inw.inward_number,
                        customer_id=inw.customer_id,
                        lab_test_id=et.id,
                        test_code=et.master_test.code if et.master_test else "",
                        test_name=et.master_test.name if et.master_test else "",
                        section_id=req_test.assigned_section_id or et.section_id,
                        material_category_code=mat_code,
                        quantity=Decimal("1.000"),
                        status=req_test.status,
                        is_retest=False,
                        estimated_taxable_amount=_estimate_customer_amount(
                            inw.customer_id,
                            et,
                            Decimal("1.000"),
                            req_test.quoted_price or et.standard_price,
                        ),
                        currency_code=currency_code,
                    )
                )

        elif mode == "ON_TEST_CONFIRMED":
            stmt_tri = (
                select(
                    TestRequestItem,
                    TestRequest,
                    InwardEntry,
                    LaboratoryEnabledTest,
                    InwardItem,
                    MaterialCategory.code,
                )
                .join(TestRequest, TestRequestItem.test_request_id == TestRequest.id)
                .join(InwardEntry, TestRequest.inward_entry_id == InwardEntry.id)
                .join(InwardItem, TestRequestItem.inward_item_id == InwardItem.id)
                .join(
                    LaboratoryEnabledTest,
                    TestRequestItem.lab_test_id == LaboratoryEnabledTest.id,
                )
                .options(selectinload(LaboratoryEnabledTest.master_test))
                .outerjoin(MaterialCategory, InwardItem.material_category_id == MaterialCategory.id)
                .where(
                    TestRequestItem.tenant_id == tenant_id,
                    TestRequestItem.is_confirmed.is_(True),
                )
            )
            if customer_id is not None:
                stmt_tri = stmt_tri.where(InwardEntry.customer_id == customer_id)
            if inward_entry_id is not None:
                stmt_tri = stmt_tri.where(InwardEntry.id == inward_entry_id)

            for tri, tr, inw_tri, et_tri, _ii, mat_code_tri in (await db.execute(stmt_tri)).all():
                if ("TEST_REQUEST_ITEM", tri.id) in billed_set:
                    continue
                if (
                    tri.inward_requested_test_id
                    and (
                        "INWARD_REQUESTED_TEST",
                        tri.inward_requested_test_id,
                    )
                    in billed_set
                ):
                    continue
                items.append(
                    BillableItemResponse(
                        source_type="TEST_REQUEST_ITEM",
                        source_id=tri.id,
                        inward_entry_id=inw_tri.id,
                        inward_number=inw_tri.inward_number,
                        customer_id=inw_tri.customer_id,
                        lab_test_id=et_tri.id,
                        test_code=et_tri.master_test.code if et_tri.master_test else "",
                        test_name=et_tri.master_test.name if et_tri.master_test else "",
                        section_id=tri.confirmed_section_id or et_tri.section_id,
                        material_category_code=mat_code_tri,
                        quantity=Decimal(str(tri.quantity_confirmed)),
                        status=tr.status,
                        is_retest=False,
                        estimated_taxable_amount=_estimate_customer_amount(
                            inw_tri.customer_id,
                            et_tri,
                            Decimal(str(tri.quantity_confirmed)),
                            et_tri.standard_price,
                        ),
                        currency_code=currency_code,
                    )
                )

        elif mode in ("ON_TEST_COMPLETED", "ON_REPORT_RELEASED"):
            completed_statuses = status_cfg.get("ON_TEST_COMPLETED", [])
            released_statuses = status_cfg.get("ON_REPORT_RELEASED", [])
            stmt_trc = (
                select(
                    TestRecord,
                    TestRequestItem,
                    InwardEntry,
                    LaboratoryEnabledTest,
                    MaterialCategory.code,
                )
                .join(TestRequestItem, TestRecord.test_request_item_id == TestRequestItem.id)
                .join(InwardEntry, TestRecord.inward_entry_id == InwardEntry.id)
                .join(InwardItem, TestRequestItem.inward_item_id == InwardItem.id)
                .join(
                    LaboratoryEnabledTest,
                    TestRecord.lab_test_id == LaboratoryEnabledTest.id,
                )
                .options(selectinload(LaboratoryEnabledTest.master_test))
                .outerjoin(MaterialCategory, InwardItem.material_category_id == MaterialCategory.id)
                .where(TestRecord.tenant_id == tenant_id)
            )
            if mode == "ON_TEST_COMPLETED" and completed_statuses:
                stmt_trc = stmt_trc.where(TestRecord.status.in_(completed_statuses))
            if mode == "ON_REPORT_RELEASED":
                stmt_trc = (
                    stmt_trc.join(JobCardItem, JobCardItem.test_record_id == TestRecord.id)
                    .join(TestReport, TestReport.job_card_id == JobCardItem.job_card_id)
                    .where(TestReport.status.in_(released_statuses))
                )
            if exclude_retests:
                stmt_trc = stmt_trc.where(TestRecord.is_retest.is_(False))
            if customer_id is not None:
                stmt_trc = stmt_trc.where(InwardEntry.customer_id == customer_id)
            if inward_entry_id is not None:
                stmt_trc = stmt_trc.where(InwardEntry.id == inward_entry_id)

            seen_record_ids: set[uuid.UUID] = set()
            for trc, tri_rec, inw_rec, et_rec, mat_code_rec in (await db.execute(stmt_trc)).all():
                if trc.id in seen_record_ids:
                    continue
                seen_record_ids.add(trc.id)
                if ("TEST_RECORD", trc.id) in billed_set:
                    continue
                if ("TEST_REQUEST_ITEM", tri_rec.id) in billed_set:
                    continue
                items.append(
                    BillableItemResponse(
                        source_type="TEST_RECORD",
                        source_id=trc.id,
                        inward_entry_id=inw_rec.id,
                        inward_number=inw_rec.inward_number,
                        customer_id=inw_rec.customer_id,
                        lab_test_id=et_rec.id,
                        test_code=et_rec.master_test.code if et_rec.master_test else "",
                        test_name=et_rec.master_test.name if et_rec.master_test else "",
                        section_id=trc.section_id or et_rec.section_id,
                        material_category_code=mat_code_rec,
                        quantity=Decimal(str(tri_rec.quantity_confirmed)),
                        status=trc.status,
                        is_retest=trc.is_retest,
                        estimated_taxable_amount=_estimate_customer_amount(
                            inw_rec.customer_id,
                            et_rec,
                            Decimal(str(tri_rec.quantity_confirmed)),
                            et_rec.standard_price,
                        ),
                        currency_code=currency_code,
                    )
                )

        return BillableItemListResponse(
            trigger_mode=mode,
            exclude_internal_retests=policy.exclude_internal_retests,
            items=items,
            total=len(items),
        )
