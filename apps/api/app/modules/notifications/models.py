"""SQLAlchemy 2.x Domain Models for L8.12 Notification & Escalation Pipeline.

Reuses `InAppNotification` from `app.modules.scheduling.models` and adds `EscalationLog`
for SLA breach monitoring across technical reviews, quality verifications, and report releases.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.scheduling.models import InAppNotification

__all__ = ["EscalationLog", "InAppNotification"]


class EscalationLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit trail of SLA breach detections and tiered escalations (Part L8.12).

    Tracks overdue Technical Reviews (>24h), Quality Verifications (>48h), and
    Report Releases (>72h) with cooldown deduplication and auto-resolution timestamps.
    """

    __tablename__ = "escalation_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    rule_code: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        index=True,
        comment="Escalation rule code (e.g. SLA_ESCALATION_TECHNICAL_REVIEW)",
    )
    escalation_level: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Tiered level (LEVEL_1, LEVEL_2, LEVEL_3)",
    )
    entity_type: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Overdue entity type (DATASHEET or TEST_REPORT)",
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
        comment="Overdue datasheet or test report ID",
    )
    entity_reference: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        comment="Human-readable identifier (ULR, report_number, or datasheet code)",
    )
    current_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        comment="Status at time of SLA breach detection",
    )
    threshold_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Configured SLA threshold in hours",
    )
    elapsed_hours: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Actual pending hours observed at escalation trigger",
    )
    escalated_to_role: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Target supervisor role code (SECTION_HEAD, QUALITY_MANAGER, LAB_DIRECTOR)",
    )
    escalated_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Primary escalated supervisor user if resolved",
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Staff user who manually ran sweep (NULL for Celery Beat automated sweep)",
    )
    notification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("in_app_notifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    email_log_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("email_logs.id", ondelete="SET NULL"),
        nullable=True,
    )
    channels_dispatched: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    is_resolved: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        index=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    __table_args__ = (
        Index("ix_escalation_logs_tenant_entity", "tenant_id", "entity_type", "entity_id"),
        Index("ix_escalation_logs_tenant_resolved", "tenant_id", "is_resolved"),
    )
