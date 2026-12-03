"""Metadata Resolution Service for Module 9 (DB + Settings + Starter Seed Merging)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.metadata_schemas import (
    AgeingBucketOption,
    BillingLabSettingsSummary,
    BillingMetadataOptionsResponse,
    BillingReasonOption,
    BillingWorkflowStateItem,
    BillingWorkflowTransitionItem,
    CollectionStatusOption,
    DocumentLabelOption,
    ExpenseCategoryOption,
    FinancialReportOption,
    GstinRuleOption,
    LedgerTransactionTypeOption,
    PaymentMethodOption,
    PricingOptionItem,
    RoundingRuleOption,
)
from app.modules.billing.models_config import (
    AgeingBucketDefinition,
    CollectionStatusMaster,
    DocumentLabel,
    ExpenseCategory,
    FinancialReportDefinition,
    GstinValidationRule,
    PaymentMethodConfig,
    RoundingRule,
)
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.scheduling.models import (
    ReasonCatalogue,
    WorkflowStateDefinition,
    WorkflowTransition,
)

_FINANCIAL_WORKFLOW_CODES = (
    "QUOTATION",
    "PROFORMA_INVOICE",
    "TAX_INVOICE",
    "PAYMENT",
    "REFUND",
    "CREDIT_NOTE",
    "DEBIT_NOTE",
    "EXPENSE",
    "FINANCIAL_PERIOD",
)

_FINANCIAL_REASON_CATEGORIES = (
    "CREDIT_NOTE",
    "DEBIT_NOTE",
    "REFUND",
    "INVOICE_CANCEL",
    "LEDGER_ADJUSTMENT",
    "CREDIT_OVERRIDE",
    "PERIOD_REOPEN",
)


def _merge_tenant_overrides[TModel](
    rows: list[TModel],
    key_fn: Any,
) -> list[TModel]:
    """Merge platform starter rows (tenant_id=None) with tenant-specific overrides cleanly."""
    merged: dict[Any, TModel] = {}
    for row in rows:
        key = key_fn(row)
        existing = merged.get(key)
        if existing is None or getattr(row, "tenant_id", None) is not None:
            merged[key] = row
    return list(merged.values())


async def get_billing_metadata_options(
    db: AsyncSession,
    tenant_id: uuid.UUID,
) -> BillingMetadataOptionsResponse:
    """Resolve all dynamic Module 9 options, states, flags, labels, and settings for the tenant."""

    def _scope(col: Any) -> Any:
        return or_(col.is_(None), col == tenant_id)

    wf_states_raw = list(
        (
            await db.scalars(
                select(WorkflowStateDefinition)
                .where(
                    _scope(WorkflowStateDefinition.tenant_id),
                    WorkflowStateDefinition.workflow_code.in_(_FINANCIAL_WORKFLOW_CODES),
                )
                .order_by(
                    WorkflowStateDefinition.workflow_code,
                    WorkflowStateDefinition.display_order,
                )
            )
        ).all()
    )
    wf_states_merged = _merge_tenant_overrides(
        wf_states_raw,
        lambda r: (r.workflow_code, r.state_code),
    )
    wf_states_grouped: dict[str, list[BillingWorkflowStateItem]] = defaultdict(list)
    for state in sorted(wf_states_merged, key=lambda r: (r.workflow_code, r.display_order)):
        wf_states_grouped[state.workflow_code].append(
            BillingWorkflowStateItem.model_validate(state)
        )

    wf_transitions_raw = list(
        (
            await db.scalars(
                select(WorkflowTransition).where(
                    _scope(WorkflowTransition.tenant_id),
                    WorkflowTransition.workflow_code.in_(_FINANCIAL_WORKFLOW_CODES),
                )
            )
        ).all()
    )
    wf_transitions_merged = _merge_tenant_overrides(
        wf_transitions_raw,
        lambda r: (r.workflow_code, r.from_state_code, r.to_state_code),
    )
    wf_transitions_grouped: dict[str, list[BillingWorkflowTransitionItem]] = defaultdict(list)
    for tr in wf_transitions_merged:
        wf_transitions_grouped[tr.workflow_code].append(
            BillingWorkflowTransitionItem.model_validate(tr)
        )

    reasons_raw = list(
        (
            await db.scalars(
                select(ReasonCatalogue).where(
                    _scope(ReasonCatalogue.tenant_id),
                    ReasonCatalogue.category.in_(_FINANCIAL_REASON_CATEGORIES),
                    ReasonCatalogue.is_active.is_(True),
                )
            )
        ).all()
    )
    reasons_merged = _merge_tenant_overrides(reasons_raw, lambda r: (r.category, r.code))
    reasons_grouped: dict[str, list[BillingReasonOption]] = defaultdict(list)
    for reason in sorted(reasons_merged, key=lambda r: (r.category, r.code)):
        reasons_grouped[reason.category].append(BillingReasonOption.model_validate(reason))

    payment_methods = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(PaymentMethodConfig).where(
                        _scope(PaymentMethodConfig.tenant_id),
                        PaymentMethodConfig.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.code,
    )
    ageing_buckets = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(AgeingBucketDefinition).where(
                        _scope(AgeingBucketDefinition.tenant_id),
                        AgeingBucketDefinition.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.code,
    )
    expense_categories = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(ExpenseCategory).where(
                        _scope(ExpenseCategory.tenant_id),
                        ExpenseCategory.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.code,
    )
    collection_statuses = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(CollectionStatusMaster).where(
                        _scope(CollectionStatusMaster.tenant_id),
                        CollectionStatusMaster.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.code,
    )
    doc_labels = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(DocumentLabel).where(
                        _scope(DocumentLabel.tenant_id),
                        DocumentLabel.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: (r.code, r.locale),
    )
    rounding_rules = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(RoundingRule).where(
                        _scope(RoundingRule.tenant_id),
                        RoundingRule.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.code,
    )
    gstin_rules = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(GstinValidationRule).where(
                        _scope(GstinValidationRule.tenant_id),
                        GstinValidationRule.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.country_code,
    )
    financial_reports = _merge_tenant_overrides(
        list(
            (
                await db.scalars(
                    select(FinancialReportDefinition).where(
                        _scope(FinancialReportDefinition.tenant_id),
                        FinancialReportDefinition.is_active.is_(True),
                    )
                )
            ).all()
        ),
        lambda r: r.report_code,
    )

    op_settings = await db.scalar(
        select(LaboratoryOperationalSettings)
        .where(LaboratoryOperationalSettings.tenant_id == tenant_id)
        .limit(1)
    )
    # Note: operational settings row is provisioned during lab onboarding; fallback uses DB defaults
    lab_summary = BillingLabSettingsSummary(
        currency_code=op_settings.currency_code if op_settings else None,
        timezone=op_settings.timezone if op_settings else None,
        date_format=op_settings.date_format if op_settings else None,
        financial_year_start_month=op_settings.financial_year_start_month if op_settings else None,
    )

    catalogue = await load_policies_and_labels_catalogue()
    ledger_tx_types = [
        LedgerTransactionTypeOption(**item)
        for item in catalogue.get("ledger_transaction_types", [])
    ]
    pricing_dimensions = [
        PricingOptionItem(**item) for item in catalogue.get("pricing_dimensions", [])
    ]
    charge_types = [PricingOptionItem(**item) for item in catalogue.get("charge_types", [])]
    calculation_modes = [
        PricingOptionItem(**item) for item in catalogue.get("calculation_modes", [])
    ]
    trigger_modes = [PricingOptionItem(**item) for item in catalogue.get("trigger_modes", [])]

    return BillingMetadataOptionsResponse(
        workflow_states=dict(wf_states_grouped),
        workflow_transitions=dict(wf_transitions_grouped),
        reasons=dict(reasons_grouped),
        payment_methods=[
            PaymentMethodOption.model_validate(r)
            for r in sorted(payment_methods, key=lambda x: x.sort_order)
        ],
        ageing_buckets=[
            AgeingBucketOption.model_validate(r)
            for r in sorted(ageing_buckets, key=lambda x: x.sort_order)
        ],
        expense_categories=[
            ExpenseCategoryOption.model_validate(r)
            for r in sorted(expense_categories, key=lambda x: x.sort_order)
        ],
        collection_statuses=[
            CollectionStatusOption.model_validate(r)
            for r in sorted(collection_statuses, key=lambda x: x.sort_order)
        ],
        document_labels=[DocumentLabelOption.model_validate(r) for r in doc_labels],
        rounding_rules=[RoundingRuleOption.model_validate(r) for r in rounding_rules],
        gstin_rules=[GstinRuleOption.model_validate(r) for r in gstin_rules],
        financial_reports=[
            FinancialReportOption.model_validate(r)
            for r in sorted(financial_reports, key=lambda x: x.sort_order)
        ],
        ledger_transaction_types=ledger_tx_types,
        pricing_dimensions=pricing_dimensions,
        charge_types=charge_types,
        calculation_modes=calculation_modes,
        trigger_modes=trigger_modes,
        laboratory_settings=lab_summary,
    )
