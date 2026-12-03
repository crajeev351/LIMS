"""Pydantic v2 Schemas for Module 9 Dynamic Metadata & Options API."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict


class BillingWorkflowStateItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    workflow_code: str
    state_code: str
    display_name: str
    display_order: int
    color_code: str
    is_terminal: bool
    locks_editing: bool
    posts_to_ledger: bool
    counts_as_outstanding: bool
    is_immutable: bool
    is_financial_terminal: bool
    allows_billing: bool
    custom_metadata: dict[str, Any] | None = None


class BillingWorkflowTransitionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    workflow_code: str
    from_state_code: str
    to_state_code: str
    transition_name: str
    requires_reason: bool
    required_permission: str | None = None


class BillingReasonOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    code: str
    title: str
    description: str | None = None
    requires_explanation: bool


class PaymentMethodOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    display_name: str
    requires_reference: bool
    requires_bank_details: bool
    requires_cheque_details: bool
    is_online_gateway: bool
    sort_order: int


class AgeingBucketOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    min_days_overdue: int
    max_days_overdue: int | None = None
    color_code: str
    sort_order: int


class ExpenseCategoryOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    requires_attachment: bool
    sort_order: int


class CollectionStatusOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    display_name: str
    color_code: str
    is_terminal: bool
    sort_order: int


class DocumentLabelOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    document_type: str
    label_key: str
    label_text: str
    locale: str
    is_protected_mandatory: bool


class RoundingRuleOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    rounding_scope: str
    rounding_mode: str
    decimal_places: int
    emit_round_off_line: bool
    is_default: bool


class GstinRuleOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    country_code: str
    regex_pattern: str
    checksum_algorithm: str
    state_code_map_json: dict[str, str]


class FinancialReportOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    report_code: str
    name: str
    description: str
    category: str
    supported_exports_json: list[str]
    required_permission_code: str
    sort_order: int


class LedgerTransactionTypeOption(BaseModel):
    code: str
    display_name: str
    normal_side: str


class PricingOptionItem(BaseModel):
    code: str
    display_name: str


class BillingLabSettingsSummary(BaseModel):
    currency_code: str | None = None
    timezone: str | None = None
    date_format: str | None = None
    financial_year_start_month: int | None = None


class BillingMetadataOptionsResponse(BaseModel):
    """Unified dynamic metadata payload consumed by Web and Mobile Module 9 screens."""

    workflow_states: dict[str, list[BillingWorkflowStateItem]]
    workflow_transitions: dict[str, list[BillingWorkflowTransitionItem]]
    reasons: dict[str, list[BillingReasonOption]]
    payment_methods: list[PaymentMethodOption]
    ageing_buckets: list[AgeingBucketOption]
    expense_categories: list[ExpenseCategoryOption]
    collection_statuses: list[CollectionStatusOption]
    document_labels: list[DocumentLabelOption]
    rounding_rules: list[RoundingRuleOption]
    gstin_rules: list[GstinRuleOption]
    financial_reports: list[FinancialReportOption]
    ledger_transaction_types: list[LedgerTransactionTypeOption]
    pricing_dimensions: list[PricingOptionItem]
    charge_types: list[PricingOptionItem]
    calculation_modes: list[PricingOptionItem]
    trigger_modes: list[PricingOptionItem]
    laboratory_settings: BillingLabSettingsSummary
