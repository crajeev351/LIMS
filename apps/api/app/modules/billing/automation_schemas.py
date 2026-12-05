"""Pydantic Schemas for Module 9 Part L9.14 — Billing Notifications & Automations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AutomationPolicyResponse(BaseModel):
    quotation_expiry_warning_days: list[int]
    overdue_reminder_intervals_days: list[int]
    overdue_escalate_day_threshold: int
    gateway_pending_lookback_hours: int
    gateway_reconciliation_batch_limit: int
    monthly_summary_auto_send: bool
    customer_whatsapp_enabled: bool
    auto_create_invoice_on_trigger: bool = True
    auto_issue_invoice_on_trigger: bool = True
    default_gst_applicable: bool = True
    internal_note_strip_fields: list[str]


class AutomationPolicyUpdateRequest(BaseModel):
    quotation_expiry_warning_days: list[int] = Field(..., min_length=1, max_length=10)
    overdue_reminder_intervals_days: list[int] = Field(..., min_length=1, max_length=10)
    overdue_escalate_day_threshold: int = Field(..., ge=1, le=365)
    gateway_pending_lookback_hours: int = Field(..., ge=1, le=720)
    gateway_reconciliation_batch_limit: int = Field(..., ge=1, le=1000)
    monthly_summary_auto_send: bool = True
    customer_whatsapp_enabled: bool = True
    auto_create_invoice_on_trigger: bool = True
    auto_issue_invoice_on_trigger: bool = True
    default_gst_applicable: bool = True
    internal_note_strip_fields: list[str] = Field(default_factory=list)
    change_reason: str | None = Field(default=None, max_length=300)


class DispatchBillingEventRequest(BaseModel):
    event_code: str = Field(..., min_length=2, max_length=50)
    entity_type: str = Field(..., min_length=2, max_length=60)
    entity_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    recipient_user_ids: list[uuid.UUID] | None = None
    action_url: str | None = Field(default=None, max_length=255)
    context_data: dict[str, Any] = Field(default_factory=dict)


class DispatchBillingEventResult(BaseModel):
    event_code: str
    staff_notifications_created: int
    email_logs_queued: int
    whatsapp_dispatched: bool
    customer_email_subject: str | None = None
    customer_email_body: str | None = None
    customer_whatsapp_body: str | None = None


class AutomationRunRequest(BaseModel):
    clock: datetime | None = None
    dry_run: bool = False


class QuotationExpirySweepResponse(BaseModel):
    evaluated_date: str
    warnings_sent: int
    expired_count: int
    processed_quotation_ids: list[str]


class OverdueReminderSweepResponse(BaseModel):
    evaluated_date: str
    evaluated_invoices: int
    reminders_sent: int
    escalations_sent: int
    balance_mutated: bool


class GatewayReconciliationSweepResponse(BaseModel):
    evaluated_at: str
    checked_events: int
    flagged_unmatched: int
    reconciled_ids: list[str]


class MonthlyClosingSummaryResponse(BaseModel):
    evaluated_date: str
    period_label: str
    currency_code: str
    total_billed: str
    total_collected: str
    total_outstanding: str
    total_expenses: str
    notifications_created: int
