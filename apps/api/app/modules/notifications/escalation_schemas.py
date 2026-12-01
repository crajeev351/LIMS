"""Pydantic v2 Schemas for L8.12 Notification & Escalation Pipeline."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class NotificationOptionItem(BaseModel):
    """Metadata option item loaded from L8.12 seed config."""

    code: str
    label: str
    description: str


class NotificationEventOptionItem(BaseModel):
    """Notification event descriptor from L8.12 seed config."""

    code: str
    label: str
    default_severity: str
    target_role: str


class EscalationLevelOptionItem(BaseModel):
    """Tiered escalation level metadata."""

    code: str
    label: str
    default_target_role: str
    description: str


class NotificationEscalationRulesResponse(BaseModel):
    """Effective tenant SLA escalation thresholds and channel settings."""

    technical_review_overdue_hours: int = Field(default=24, ge=1, le=720)
    quality_verification_overdue_hours: int = Field(default=48, ge=1, le=720)
    report_release_overdue_hours: int = Field(default=72, ge=1, le=720)
    escalation_cooldown_hours: int = Field(default=12, ge=1, le=168)
    auto_in_app_enabled: bool = True
    auto_email_on_escalation: bool = True
    auto_whatsapp_on_escalation: bool = False


class UpdateNotificationEscalationRulesRequest(BaseModel):
    """Partial/full update to laboratory SLA escalation rules."""

    technical_review_overdue_hours: int | None = Field(default=None, ge=1, le=720)
    quality_verification_overdue_hours: int | None = Field(default=None, ge=1, le=720)
    report_release_overdue_hours: int | None = Field(default=None, ge=1, le=720)
    escalation_cooldown_hours: int | None = Field(default=None, ge=1, le=168)
    auto_in_app_enabled: bool | None = None
    auto_email_on_escalation: bool | None = None
    auto_whatsapp_on_escalation: bool | None = None
    change_reason: str | None = Field(default=None, max_length=500)


class NotificationEscalationMetadataResponse(BaseModel):
    """Dynamic L8.12 notification channels, severities, events, escalation levels & defaults."""

    notification_channels: list[NotificationOptionItem]
    severity_levels: list[NotificationOptionItem]
    escalation_levels: list[EscalationLevelOptionItem]
    notification_events: list[NotificationEventOptionItem]
    default_sla_rules: NotificationEscalationRulesResponse


class InAppNotificationItem(BaseModel):
    """Serialized in-app notification row."""

    id: uuid.UUID
    recipient_user_id: uuid.UUID
    target_role_code: str | None = None
    event_code: str
    severity: str
    title: str
    message: str
    entity_type: str | None = None
    entity_id: uuid.UUID | None = None
    action_url: str | None = None
    channels_dispatched: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] | None = None
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated notification inbox response with live unread counter."""

    items: list[InAppNotificationItem]
    total: int
    unread_count: int
    page: int
    page_size: int


class MarkNotificationsReadResponse(BaseModel):
    """Response after marking one or all notifications as read."""

    updated_count: int
    unread_count: int


class EscalationLogItem(BaseModel):
    """Serialized SLA escalation audit item."""

    id: uuid.UUID
    rule_code: str
    escalation_level: str
    entity_type: str
    entity_id: uuid.UUID
    entity_reference: str | None = None
    current_status: str
    threshold_hours: int
    elapsed_hours: float
    escalated_to_role: str
    escalated_to_user_id: uuid.UUID | None = None
    triggered_by_user_id: uuid.UUID | None = None
    notification_id: uuid.UUID | None = None
    email_log_id: uuid.UUID | None = None
    channels_dispatched: list[str] = Field(default_factory=list)
    is_resolved: bool
    resolved_at: datetime | None = None
    remarks: str | None = None
    created_at: datetime


class EscalationLogListResponse(BaseModel):
    """Paginated escalation logs list."""

    items: list[EscalationLogItem]
    total: int
    open_count: int
    page: int
    page_size: int


class RunEscalationSweepResponse(BaseModel):
    """Summary returned after an SLA overdue evaluation sweep."""

    evaluated_at: datetime
    technical_review_escalations: int
    quality_verification_escalations: int
    report_release_escalations: int
    auto_resolved_count: int
    total_escalations_triggered: int
    created_logs: list[EscalationLogItem] = Field(default_factory=list)
