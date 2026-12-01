"""SQLAlchemy 2.x Domain Models for Module 6: Test Request Management, Test Scheduling, Technician Assignment, and Job Card Generation.

Enforces Global Rule Block: Zero hardcoded business values.
All statuses, state machines, priorities, reason codes, specimen mappings, templates, and scheduling settings
are modeled as first-class, dynamic database entities backed by versioned seeds and tenant configurations.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

# ==============================================================================
# SECTION A: DYNAMIC CONFIGURATION & MASTER TABLES (ZERO HARDCODING)
# ==============================================================================


class WorkflowStateDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic, laboratory-configurable state definitions for Module 6 workflows."""

    __tablename__ = "workflow_state_definitions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="NULL for platform starter defaults; set for tenant-specific custom states",
    )
    workflow_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="TEST_REQUEST, TEST_RECORD, TEST_SCHEDULE, TEST_ASSIGNMENT, JOB_CARD, SAMPLE_CUSTODY",
    )
    state_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Stable uppercase identifier e.g. PENDING, CONFIRMED, ASSIGNED",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Human-readable title e.g. 'Awaiting Verification'",
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    color_code: Mapped[str] = mapped_column(
        String(30),
        default="slate",
        server_default=text("'slate'"),
        comment="Visual badge color tone: amber, blue, emerald, indigo, orange, rose, slate, cyan, purple",
    )
    is_terminal: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        comment="Indicates final completion or terminal cancellation",
    )
    locks_editing: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        comment="Whether record fields are locked against normal mutation",
    )
    counts_as_overdue: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    counts_as_completed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    allows_handover: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    allows_scheduling: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    posts_to_ledger: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Financial workflow flag: whether reaching this state posts to customer ledger",
    )
    counts_as_outstanding: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Financial workflow flag: whether document counts toward customer receivable exposure",
    )
    is_immutable: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Financial workflow flag: blocks mutation after entering state",
    )
    is_financial_terminal: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Financial workflow flag: terminal financial closure state",
    )
    allows_billing: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="Financial workflow flag: permits downstream billing conversion",
    )
    custom_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_workflow_states_unique_tenant_code",
            "tenant_id",
            "workflow_code",
            "state_code",
            unique=True,
        ),
        Index("ix_workflow_states_code_order", "workflow_code", "display_order"),
    )


class WorkflowTransition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Allowed state-machine transitions between workflow states with validation rules."""

    __tablename__ = "workflow_transitions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    workflow_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    from_state_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    to_state_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    transition_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    required_permission: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    requires_reason: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    validation_hook: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_workflow_transitions_lookup",
            "workflow_code",
            "from_state_code",
            "to_state_code",
        ),
    )


class PriorityDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic test priorities with configurable ordering, weight, and visual styling."""

    __tablename__ = "priority_definitions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="LOW, NORMAL, HIGH, URGENT",
    )
    name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    weight: Mapped[int] = mapped_column(
        Integer,
        default=2,
        server_default=text("2"),
        comment="Higher weight represents higher scheduling priority",
    )
    color_code: Mapped[str] = mapped_column(
        String(30),
        default="blue",
        server_default=text("'blue'"),
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_priority_definitions_tenant_code", "tenant_id", "code", unique=True),
    )


class ReasonCatalogue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic reason catalogue for rejections, holds, delays, cancellations, and discrepancies."""

    __tablename__ = "reason_catalogue"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="REQUEST_REJECTION, TEST_HOLD, TEST_CANCELLATION, RESCHEDULE, DELAY, HANDOVER_DISCREPANCY, RETEST, DEVIATION",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    requires_explanation: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_reason_catalogue_lookup", "tenant_id", "category", "code", unique=True),
    )


class SchedulingSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant-specific scheduling policy, operating calendar, thresholds, and weights."""

    __tablename__ = "scheduling_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    working_days: Mapped[list[int]] = mapped_column(
        JSONB,
        default=[1, 2, 3, 4, 5, 6],
        server_default=text("'[1, 2, 3, 4, 5, 6]'::jsonb"),
        comment="Array of ISO weekday numbers where 1=Monday, 7=Sunday",
    )
    working_hours_start: Mapped[str] = mapped_column(
        String(10),
        default="09:00",
        server_default=text("'09:00'"),
    )
    working_hours_end: Mapped[str] = mapped_column(
        String(10),
        default="18:00",
        server_default=text("'18:00'"),
    )
    calendar_slot_granularity_minutes: Mapped[int] = mapped_column(
        Integer,
        default=30,
        server_default=text("30"),
    )
    default_schedule_buffer_minutes: Mapped[int] = mapped_column(
        Integer,
        default=15,
        server_default=text("15"),
    )
    daily_job_card_run_time: Mapped[str] = mapped_column(
        String(10),
        default="18:00",
        server_default=text("'18:00'"),
    )
    daily_job_card_grouping_mode: Mapped[str] = mapped_column(
        String(30),
        default="TECHNICIAN_WISE",
        server_default=text("'TECHNICIAN_WISE'"),
        comment="INDIVIDUAL, TECHNICIAN_WISE, SECTION_WISE, DAILY_CONSOLIDATED",
    )
    workload_band_low_threshold: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
    )
    workload_band_high_threshold: Mapped[int] = mapped_column(
        Integer,
        default=7,
        server_default=text("7"),
    )
    overdue_grace_hours: Mapped[int] = mapped_column(
        Integer,
        default=24,
        server_default=text("24"),
    )
    reminder_offset_hours: Mapped[int] = mapped_column(
        Integer,
        default=4,
        server_default=text("4"),
    )
    enforce_technician_competencies: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    allow_conflict_overrides: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )
    default_job_card_paper_size: Mapped[str] = mapped_column(
        String(20),
        default="A4",
        server_default=text("'A4'"),
    )
    suggestion_weights: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default={"workload_balance": 0.5, "section_specialization": 0.3, "shift_timing": 0.2},
        server_default=text(
            '\'{"workload_balance": 0.5, "section_specialization": 0.3, "shift_timing": 0.2}\'::jsonb'
        ),
    )


class LaboratoryHoliday(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory calendar holidays and facility shutdown dates."""

    __tablename__ = "laboratory_holidays"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    holiday_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    holiday_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    is_half_day: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )

    __table_args__ = (
        Index("ix_lab_holidays_tenant_date", "tenant_id", "holiday_date", unique=True),
    )


class TechnicianUnavailability(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled leave, sickness, training, or unavailability periods for technicians."""

    __tablename__ = "technician_unavailability"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    end_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    unavailability_type: Mapped[str] = mapped_column(
        String(30),
        default="LEAVE",
        server_default=text("'LEAVE'"),
        comment="LEAVE, SICK, TRAINING, SHIFT_OFF, OTHER",
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    __table_args__ = (
        Index("ix_tech_unavail_range", "tenant_id", "user_id", "start_time", "end_time"),
    )


class TestSpecimenMappingRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable cardinality rules mapping test records to physical specimens."""

    __tablename__ = "test_specimen_mapping_rules"
    __test__ = False

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    rule_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="ONE_PER_SPECIMEN, ONE_PER_SAMPLE, MANY_SPECIMENS_TO_ONE_TEST, ONE_SAMPLE_MANY_TESTS, CUSTOM",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    __table_args__ = (
        Index("ix_specimen_mapping_tenant_code", "tenant_id", "rule_code", unique=True),
    )


class JobCardTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Layout and formatting templates for Job Card work instruction printing."""

    __tablename__ = "job_card_templates"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    template_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    layout_type: Mapped[str] = mapped_column(
        String(30),
        default="STANDARD",
        server_default=text("'STANDARD'"),
        comment="STANDARD, CONSOLIDATED, BARCODE_FOCUSED",
    )
    paper_size: Mapped[str] = mapped_column(
        String(20),
        default="A4",
        server_default=text("'A4'"),
    )
    fields_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )


class NotificationTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Notification templates across in-app, email, and external webhook channels."""

    __tablename__ = "notification_templates"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    event_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="NEW_ASSIGNMENT, TEST_ON_HOLD, OVERDUE_ALERT, HANDOVER_PENDING, JOB_CARD_GENERATED",
    )
    channel: Mapped[str] = mapped_column(
        String(20),
        default="IN_APP",
        server_default=text("'IN_APP'"),
        comment="IN_APP, EMAIL, WHATSAPP",
    )
    title_template: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    body_template: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_notif_template_tenant_event_chan", "tenant_id", "event_code", "channel"),
    )


class InAppNotification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User in-app notifications and alerts generated by scheduling automations."""

    __tablename__ = "in_app_notifications"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_code: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )
    target_role_code: Mapped[str | None] = mapped_column(
        String(60),
        nullable=True,
    )
    severity: Mapped[str] = mapped_column(
        String(20),
        default="INFO",
        server_default=text("'INFO'"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    entity_type: Mapped[str | None] = mapped_column(
        String(60),
        nullable=True,
    )
    entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    action_url: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    channels_dispatched: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    read_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (Index("ix_in_app_notif_unread", "tenant_id", "recipient_user_id", "is_read"),)


# ==============================================================================
# SECTION B: CORE SPEC ENTITIES (17 ENTITIES)
# ==============================================================================


class TestRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inward Test Request verification header (Spec Section 2)."""

    __tablename__ = "test_requests"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    request_number: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Sequential request identifier or inward reference",
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="PENDING",
        server_default=text("'PENDING'"),
        comment="Driven by workflow_state_definitions for TEST_REQUEST",
    )
    verification_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    rejection_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    rejection_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    hold_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    hold_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    required_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Customer-specified requested delivery deadline",
    )
    amendment_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )

    items: Mapped[list[TestRequestItem]] = relationship(
        "TestRequestItem",
        back_populates="test_request",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_test_requests_tenant_number", "tenant_id", "request_number", unique=True),
        Index("ix_test_requests_tenant_status", "tenant_id", "status"),
        Index("ix_test_requests_inward_entry", "inward_entry_id"),
    )


class TestRequestItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Specific line item under a Test Request verified against enabled laboratory tests."""

    __tablename__ = "test_request_items"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    inward_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_requested_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_requested_tests.id", ondelete="SET NULL"),
        nullable=True,
    )
    lab_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_method_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_methods.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_standard_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    is_sample_suitable: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )
    quantity_confirmed: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        default=Decimal("1.00"),
        server_default=text("1.00"),
    )

    test_request: Mapped[TestRequest] = relationship("TestRequest", back_populates="items")
    test_records: Mapped[list[TestRecord]] = relationship(
        "TestRecord",
        back_populates="test_request_item",
    )

    __table_args__ = (Index("ix_request_items_sample_test", "sample_id", "lab_test_id"),)


class TestRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Independent Test Assignment entity with pinned configuration versions (Spec Section 3)."""

    __tablename__ = "test_records"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_id_number: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Unique generated Test ID (e.g. TST/2026/0001 from NumberingService)",
    )
    test_request_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_request_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    lab_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Immutable Configuration Pins
    pinned_catalogue_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    pinned_method_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_methods.id", ondelete="SET NULL"),
        nullable=True,
    )
    pinned_method_revision: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    pinned_standard_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="SET NULL"),
        nullable=True,
    )
    pinned_standard_revision: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    pinned_formula_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calculation_formulas.id", ondelete="SET NULL"),
        nullable=True,
    )
    pinned_formula_version: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    pinned_datasheet_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    pinned_datasheet_template_version: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    pinned_report_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("report_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    pinned_report_template_version: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="CREATED",
        server_default=text("'CREATED'"),
        comment="Driven by workflow_state_definitions for TEST_RECORD",
    )
    specimen_mapping_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_specimen_mapping_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[str] = mapped_column(
        String(30),
        default="NORMAL",
        server_default=text("'NORMAL'"),
    )
    is_retest: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    parent_test_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    retest_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )

    test_request_item: Mapped[TestRequestItem] = relationship(
        "TestRequestItem",
        back_populates="test_records",
    )
    samples: Mapped[list[TestRecordSample]] = relationship(
        "TestRecordSample",
        back_populates="test_record",
        cascade="all, delete-orphan",
    )
    schedule: Mapped[TestSchedule | None] = relationship(
        "TestSchedule",
        back_populates="test_record",
        uselist=False,
    )

    __table_args__ = (
        Index("ix_test_records_tenant_number", "tenant_id", "test_id_number", unique=True),
        Index("ix_test_records_tenant_status", "tenant_id", "status"),
        Index("ix_test_records_section_date", "tenant_id", "section_id"),
    )


class TestRecordSample(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Specimen mapping association table linking physical specimens to a TestRecord."""

    __tablename__ = "test_record_samples"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    specimen_sub_index: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    contribution_role: Mapped[str] = mapped_column(
        String(30),
        default="PRIMARY",
        server_default=text("'PRIMARY'"),
        comment="PRIMARY, REPLICATE, CONTROL, BLANK",
    )

    test_record: Mapped[TestRecord] = relationship("TestRecord", back_populates="samples")

    __table_args__ = (
        Index(
            "ix_test_rec_sample_unique",
            "test_record_id",
            "sample_id",
            "specimen_sub_index",
            unique=True,
        ),
    )


class TestSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduling slot information for a Test Record (Spec Section 4)."""

    __tablename__ = "test_schedule"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    scheduled_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    start_time: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment="HH:MM e.g. 09:30",
    )
    end_time: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment="HH:MM e.g. 11:00",
    )
    expected_duration_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Expected test execution time in minutes",
    )
    priority: Mapped[str] = mapped_column(
        String(30),
        default="NORMAL",
        server_default=text("'NORMAL'"),
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="SCHEDULED",
        server_default=text("'SCHEDULED'"),
        comment="SCHEDULED, RESCHEDULED, CANCELLED, COMPLETED",
    )
    requested_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Original customer deadline; immutable across revisions",
    )
    planned_completion_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Current target completion date",
    )
    actual_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    assigned_technician_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    schedule_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    test_record: Mapped[TestRecord] = relationship("TestRecord", back_populates="schedule")
    history_entries: Mapped[list[TestScheduleHistory]] = relationship(
        "TestScheduleHistory",
        back_populates="test_schedule",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_test_schedule_lookup", "tenant_id", "section_id", "scheduled_date"),
        Index(
            "ix_test_schedule_tech_date", "tenant_id", "assigned_technician_id", "scheduled_date"
        ),
    )


class TestScheduleHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable, append-only history of scheduling changes, reschedules, and delays (Spec Section 11)."""

    __tablename__ = "test_schedule_history"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_schedule.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    change_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="INITIAL_SCHEDULE, RESCHEDULE, DELAY, CANCEL, HOLD",
    )
    previous_scheduled_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    previous_start_time: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )
    new_scheduled_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    new_start_time: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )
    previous_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    new_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    reschedule_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    delay_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    customer_notification_required: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    test_schedule: Mapped[TestSchedule] = relationship(
        "TestSchedule", back_populates="history_entries"
    )

    __table_args__ = (Index("ix_schedule_hist_test_rec", "tenant_id", "test_record_id"),)


class TestAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Technician work assignment records with acknowledgement status (Spec Section 6)."""

    __tablename__ = "test_assignments"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    test_schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_schedule.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    technician_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="ASSIGNED",
        server_default=text("'ASSIGNED'"),
        comment="ASSIGNED, REASSIGNED, ACKNOWLEDGED, CANCELLED",
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    assignment_period: Mapped[Any | None] = mapped_column(
        TSTZRANGE,
        nullable=True,
        comment="PostgreSQL timestamp with time zone range for exclusion constraints",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_test_assign_tech_active", "tenant_id", "technician_id", "is_active"),
    )


class TechnicianAvailability(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cached real-time technician workload, active assignment count, and dispatch status."""

    __tablename__ = "technician_availability"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_available_for_dispatch: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )
    current_active_assignments_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    current_workload_band: Mapped[str] = mapped_column(
        String(20),
        default="LOW",
        server_default=text("'LOW'"),
        comment="LOW, NORMAL, HIGH (computed against thresholds)",
    )
    last_assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_tech_avail_user_sec", "tenant_id", "user_id", "section_id", unique=True),
    )


class TechnicianCompetency(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Technician test authorization records required when competency enforcement is enabled."""

    __tablename__ = "technician_competencies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    master_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("master_tests.id", ondelete="CASCADE"),
        nullable=True,
    )
    test_method_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_methods.id", ondelete="CASCADE"),
        nullable=True,
    )
    authorization_level: Mapped[str] = mapped_column(
        String(30),
        default="TECHNICIAN",
        server_default=text("'TECHNICIAN'"),
        comment="TECHNICIAN, SENIOR_ANALYST, REVIEWER, SIGNATORY",
    )
    certified_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    expiry_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    authorized_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_tech_comp_lookup", "tenant_id", "user_id", "test_method_id"),)


class JobCard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Official Job Card work instruction record (Spec Section 7)."""

    __tablename__ = "job_cards"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    job_card_number: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Unique generated Job Card Number (e.g. JC/2026/0001 from NumberingService)",
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Deterministic hash preventing duplicate daily scheduler generation",
    )
    grouping_mode: Mapped[str] = mapped_column(
        String(30),
        default="INDIVIDUAL",
        server_default=text("'INDIVIDUAL'"),
        comment="INDIVIDUAL, TECHNICIAN_WISE, SECTION_WISE, DAILY_CONSOLIDATED",
    )
    scheduled_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    technician_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        comment="DRAFT, GENERATED, ASSIGNED, ACKNOWLEDGED, IN_PROGRESS, COMPLETED, ON_HOLD, CANCELLED",
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_card_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    special_instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    generated_pdf_url: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    reprint_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    items: Mapped[list[JobCardItem]] = relationship(
        "JobCardItem",
        back_populates="job_card",
        cascade="all, delete-orphan",
    )
    history_entries: Mapped[list[JobCardHistory]] = relationship(
        "JobCardHistory",
        back_populates="job_card",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_job_cards_tenant_number", "tenant_id", "job_card_number", unique=True),
        Index(
            "ix_job_cards_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_job_cards_date_section", "tenant_id", "scheduled_date", "section_id"),
    )


class JobCardItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line items within a Job Card representing individual test assignments."""

    __tablename__ = "job_card_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    job_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_schedule.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="RESTRICT"),
        nullable=False,
    )
    item_instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        server_default=text("'PENDING'"),
        comment="PENDING, IN_PROGRESS, COMPLETED, ON_HOLD, CANCELLED",
    )

    job_card: Mapped[JobCard] = relationship("JobCard", back_populates="items")

    __table_args__ = (Index("ix_job_card_items_line", "job_card_id", "line_number", unique=True),)


class JobCardHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable audit trail of job card generation, assignment, reprint, and cancellation."""

    __tablename__ = "job_card_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    job_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="GENERATED, REGENERATED, ASSIGNED, ACKNOWLEDGED, REPRINTED, CANCELLED, STATUS_CHANGED",
    )
    from_status: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    to_status: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    performed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    job_card: Mapped[JobCard] = relationship("JobCard", back_populates="history_entries")

    __table_args__ = (Index("ix_jc_hist_recorded", "job_card_id", "recorded_at"),)


class SampleHandoverRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Physical sample custody handover to technician (Spec Section 8)."""

    __tablename__ = "sample_handover_records"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    job_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_cards.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    handed_over_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    received_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity_handed_over: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    unit_of_measure: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )
    sample_condition_at_handover: Mapped[str] = mapped_column(
        String(30),
        default="GOOD",
        server_default=text("'GOOD'"),
        comment="GOOD, ACCEPTABLE, DAMAGED_SUSPECT",
    )
    discrepancy_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    handover_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: (
            datetime.now(datetime.timezone.utc)
            if hasattr(datetime, "timezone")
            else datetime.utcnow()
        ),
        nullable=False,
    )
    is_acknowledged: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (Index("ix_handover_sample_jc", "tenant_id", "sample_id", "job_card_id"),)


class SampleCustodyHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable, append-only physical chain of custody trail for every sample/specimen."""

    __tablename__ = "sample_custody_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_custody_status: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    to_custody_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="RECEIVED_AT_LAB, IN_STORAGE, RESERVED_FOR_TEST, HANDED_OVER, WITH_TECHNICIAN, RETURNED_TO_STORAGE, CONSUMED, RETAINED, DISPOSED",
    )
    location_or_holder: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Bin ID or Technician Name",
    )
    quantity_transferred: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        nullable=True,
    )
    action_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    handover_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sample_handover_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (Index("ix_custody_hist_sample", "tenant_id", "sample_id", "recorded_at"),)


class EquipmentReservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Equipment reservation and scheduling periods with double-booking prevention."""

    __tablename__ = "equipment_reservations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_schedule.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reservation_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    start_time: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )
    end_time: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )
    reservation_period: Mapped[Any | None] = mapped_column(
        TSTZRANGE,
        nullable=True,
        comment="PostgreSQL timestamp with time zone range for exclusion constraints",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="RESERVED",
        server_default=text("'RESERVED'"),
        comment="RESERVED, IN_USE, RELEASED, CANCELLED",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_equip_res_instrument_active", "instrument_id", "reservation_date", "is_active"),
    )


class TestPriorityHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable append-only trail of test priority modifications."""

    __tablename__ = "test_priority_history"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_priority: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )
    to_priority: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (Index("ix_priority_hist_test", "test_record_id", "recorded_at"),)


class TestStatusHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable append-only trail of test record status transitions."""

    __tablename__ = "test_status_history"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    to_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (Index("ix_test_status_hist_test", "test_record_id", "recorded_at"),)


class SchedulingAuditLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable, append-only operational audit log for all scheduling actions."""

    __tablename__ = "scheduling_audit_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="TEST_REQUEST, TEST_RECORD, SCHEDULE, ASSIGNMENT, JOB_CARD, HANDOVER",
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="VERIFIED, CONFIRMED, SCHEDULED, RESCHEDULED, ASSIGNED, REASSIGNED, ACKNOWLEDGED, GENERATED, CANCELLED",
    )
    performed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    before_state: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    after_state: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_sched_audit_entity", "tenant_id", "entity_type", "entity_id"),
        Index("ix_sched_audit_recorded", "tenant_id", "recorded_at"),
    )
