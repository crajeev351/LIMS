"""Pydantic v2 Schemas for Module 9 Part L9.5 — Financial Periods, Approvals & Retention Policy."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FinancialPeriodCreateRequest(BaseModel):
    period_code: str = Field(..., min_length=3, max_length=30)
    financial_year_label: str = Field(..., min_length=4, max_length=20)
    period_start: date
    period_end: date


class GenerateFiscalYearPeriodsRequest(BaseModel):
    anchor_date: date | None = Field(
        default=None,
        description="Date within the target fiscal year (defaults to lab local today)",
    )


class PeriodActionRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class PeriodDecisionRequest(BaseModel):
    decision: str = Field(default="APPROVED", max_length=20)
    remarks: str | None = Field(default=None, max_length=500)


class ApprovalDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    level_number: int
    decision: str
    decided_by_user_id: uuid.UUID
    decided_at: datetime
    remarks: str | None = None


class ApprovalRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    status: str
    requested_by_user_id: uuid.UUID
    requested_at: datetime
    current_level: int
    required_levels: int
    amount_snapshot: Decimal | None = None
    reason: str | None = None
    metadata_json: dict[str, Any] | None = None
    resolved_at: datetime | None = None
    decisions: list[ApprovalDecisionResponse] = Field(default_factory=list)


class FinancialPeriodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    period_code: str
    financial_year_label: str
    period_start: date
    period_end: date
    status: str
    closed_by_user_id: uuid.UUID | None = None
    closed_at: datetime | None = None
    reopened_by_user_id: uuid.UUID | None = None
    reopened_at: datetime | None = None
    reopen_reason: str | None = None
    closing_summary_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class RetentionPolicyConfig(BaseModel):
    financial_records_retention_years: int = Field(default=8, ge=1, le=50)
    audit_log_retention_years: int = Field(default=10, ge=1, le=50)
    backup_frequency_hours: int = Field(default=24, ge=1, le=720)
    archive_before_purge: bool = True
    auto_close_grace_days: int = Field(default=5, ge=0, le=90)
