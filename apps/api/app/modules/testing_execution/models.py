"""SQLAlchemy 2.x Domain Models for Module 7: Testing Execution, Technician Datasheets & Calculations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class TestExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks physical bench testing progression for an assigned test record."""

    __tablename__ = "test_executions"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    job_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_cards.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    technician_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="ASSIGNED",
        server_default=text("'ASSIGNED'"),
        nullable=False,
        comment="ASSIGNED, ACKNOWLEDGED, IN_PROGRESS, PAUSED, ON_HOLD, COMPLETED, DATASHEET_DRAFT, SUBMITTED, REOPENED",
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    total_pause_duration_minutes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    sample_verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    sample_verification_details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Checklist outcomes, scan confirmation, physical integrity notes",
    )
    sample_verification_mismatch: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    hold_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    # Relationships
    events: Mapped[list["TestExecutionEvent"]] = relationship(
        "TestExecutionEvent",
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="TestExecutionEvent.event_timestamp.asc()",
    )
    datasheet: Mapped["DatasheetRecord | None"] = relationship(
        "DatasheetRecord",
        back_populates="execution",
        uselist=False,
    )
    equipment_usages: Mapped[list["TestEquipmentUsage"]] = relationship(
        "TestEquipmentUsage",
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    attachments: Mapped[list["TestAttachment"]] = relationship(
        "TestAttachment",
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    deviations: Mapped[list["TestDeviationRecord"]] = relationship(
        "TestDeviationRecord",
        back_populates="execution",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_test_executions_tenant_status", "tenant_id", "status"),
        Index("ix_test_executions_technician", "tenant_id", "technician_id"),
    )


class TestExecutionEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only lifecycle progression ledger for a test execution."""

    __tablename__ = "test_execution_events"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="START, PAUSE, RESUME, HOLD, COMPLETE, ISSUE_RAISED, REOPEN",
    )
    from_status: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    to_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    triggered_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Untrusted client timestamp, device info, pause duration",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    execution: Mapped["TestExecution"] = relationship(
        "TestExecution",
        back_populates="events",
    )

    __table_args__ = (Index("ix_test_exec_events_exec_time", "execution_id", "event_timestamp"),)


class DatasheetRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Central Datasheet entity holding observation values and calculation state."""

    __tablename__ = "datasheet_records"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_templates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    template_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Pinned template version number",
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="NOT_STARTED",
        server_default=text("'NOT_STARTED'"),
        nullable=False,
        comment="NOT_STARTED, DRAFT, IN_PROGRESS, VALIDATION_FAILED, READY_TO_SUBMIT, SUBMITTED, RETURNED_FOR_CORRECTION, APPROVED, REOPENED, CANCELLED",
    )
    current_version_number: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True once submitted, preventing direct mutation",
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Optimistic locking version counter",
    )

    execution: Mapped["TestExecution"] = relationship(
        "TestExecution",
        back_populates="datasheet",
    )
    field_values: Mapped[list["DatasheetFieldValue"]] = relationship(
        "DatasheetFieldValue",
        back_populates="datasheet",
        cascade="all, delete-orphan",
    )
    observations: Mapped[list["DatasheetObservation"]] = relationship(
        "DatasheetObservation",
        back_populates="datasheet",
        cascade="all, delete-orphan",
        order_by="DatasheetObservation.row_index.asc()",
    )
    versions: Mapped[list["DatasheetRecordVersion"]] = relationship(
        "DatasheetRecordVersion",
        back_populates="datasheet",
        cascade="all, delete-orphan",
        order_by="DatasheetRecordVersion.version_number.desc()",
    )
    validation_records: Mapped[list["TestValidationRecord"]] = relationship(
        "TestValidationRecord",
        back_populates="datasheet",
        cascade="all, delete-orphan",
    )
    submission_history: Mapped[list["DatasheetSubmissionHistory"]] = relationship(
        "DatasheetSubmissionHistory",
        back_populates="datasheet",
        cascade="all, delete-orphan",
        order_by="DatasheetSubmissionHistory.action_timestamp.asc()",
    )

    __table_args__ = (Index("ix_datasheet_records_tenant_status", "tenant_id", "status"),)


class DatasheetRecordVersion(UUIDPrimaryKeyMixin, Base):
    """Immutable archive of a submitted or reviewed datasheet revision."""

    __tablename__ = "datasheet_record_versions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    field_values_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
    )
    observations_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
    )
    calculations_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    validation_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    submitted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    submission_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    datasheet: Mapped["DatasheetRecord"] = relationship(
        "DatasheetRecord",
        back_populates="versions",
    )

    __table_args__ = (
        UniqueConstraint(
            "datasheet_record_id", "version_number", name="uq_datasheet_record_versions_ver"
        ),
    )


class DatasheetFieldValue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Live draft observation parameter value on a datasheet."""

    __tablename__ = "datasheet_field_values"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameter_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    field_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    text_value: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    numeric_value: Mapped[float | None] = mapped_column(
        Numeric(18, 6),
        nullable=True,
    )
    boolean_value: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )
    datetime_value: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    json_value: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    unit_symbol: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    is_calculated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    is_out_of_range: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    out_of_range_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    entered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    datasheet: Mapped["DatasheetRecord"] = relationship(
        "DatasheetRecord",
        back_populates="field_values",
    )

    __table_args__ = (
        UniqueConstraint(
            "datasheet_record_id", "parameter_id", name="uq_datasheet_field_values_param"
        ),
    )


class DatasheetFieldValueHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail of field mutations and corrections."""

    __tablename__ = "datasheet_field_value_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameter_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    old_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    new_value: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    __table_args__ = (Index("ix_field_history_ds_param", "datasheet_record_id", "parameter_id"),)


class DatasheetObservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Repeating specimen observation row on a datasheet."""

    __tablename__ = "datasheet_observations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    specimen_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_record_samples.id", ondelete="SET NULL"),
        nullable=True,
    )
    specimen_identifier: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    observation_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Dictionary of row parameters (e.g. weight, dimension, failure load)",
    )
    is_retest: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    retest_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    entered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    datasheet: Mapped["DatasheetRecord"] = relationship(
        "DatasheetRecord",
        back_populates="observations",
    )

    __table_args__ = (
        UniqueConstraint("datasheet_record_id", "row_index", name="uq_datasheet_observations_row"),
    )


class TestResultRecord(UUIDPrimaryKeyMixin, Base):
    """Final calculated technical result records for test executions."""

    __tablename__ = "test_result_records"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_record_versions.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    calculation_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calculation_records.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    result_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    result_value: Mapped[float] = mapped_column(
        Numeric(18, 6),
        nullable=False,
    )
    unit_symbol: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    precision_applied: Mapped[int] = mapped_column(
        Integer,
        default=2,
        server_default=text("2"),
        nullable=False,
    )
    formatted_result: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    is_passing: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )
    specification_min: Mapped[float | None] = mapped_column(
        Numeric(18, 6),
        nullable=True,
    )
    specification_max: Mapped[float | None] = mapped_column(
        Numeric(18, 6),
        nullable=True,
    )
    result_status: Mapped[str] = mapped_column(
        String(50),
        default="CALCULATED",
        server_default=text("'CALCULATED'"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    __table_args__ = (Index("ix_test_result_records_test_ver", "test_record_id", "version_number"),)


class TestValidationRecord(UUIDPrimaryKeyMixin, Base):
    """Validation outcomes and errors captured during datasheet evaluation."""

    __tablename__ = "test_validation_records"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    validation_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="INPUT_LIMITS, REQUIRED_FIELDS, FORMULA_EXECUTION, OUT_OF_RANGE, EQUIPMENT_CHECK",
    )
    is_valid: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
    blocking_errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    validated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    validated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    datasheet: Mapped["DatasheetRecord"] = relationship(
        "DatasheetRecord",
        back_populates="validation_records",
    )


class TestAttachment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Supporting photographs, test evidence, and documents."""

    __tablename__ = "test_attachments"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    parameter_id: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    observation_row_index: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    file_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    file_size_bytes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    sha256_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    caption: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    attachment_type: Mapped[str] = mapped_column(
        String(50),
        default="EVIDENCE_PHOTO",
        server_default=text("'EVIDENCE_PHOTO'"),
        nullable=False,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    execution: Mapped["TestExecution"] = relationship(
        "TestExecution",
        back_populates="attachments",
    )


class TestEquipmentUsage(UUIDPrimaryKeyMixin, Base):
    """Immutable snapshot of equipment utilized during test execution."""

    __tablename__ = "test_equipment_usage"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    instrument_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    serial_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    calibration_status_at_test: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    calibration_valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_calibration_valid: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
    override_applied: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    override_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    override_authorized_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    equipment_readings: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    recorded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    execution: Mapped["TestExecution"] = relationship(
        "TestExecution",
        back_populates="equipment_usages",
    )


class TestDeviationRecord(UUIDPrimaryKeyMixin, Base):
    """Deviations, unexpected observations, or out-of-range occurrences."""

    __tablename__ = "test_deviation_records"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    deviation_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="OUT_OF_RANGE, PROCEDURE_DEVIATION, SAMPLE_DEFECT, EQUIPMENT_MALFUNCTION",
    )
    severity: Mapped[str] = mapped_column(
        String(30),
        default="MEDIUM",
        server_default=text("'MEDIUM'"),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    affected_parameter_id: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    observed_value: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    expected_range: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    is_approved: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reported_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    execution: Mapped["TestExecution"] = relationship(
        "TestExecution",
        back_populates="deviations",
    )


class TestRetestRecord(UUIDPrimaryKeyMixin, Base):
    """Tracks linkages and authorization for observation or entire-test repeats."""

    __tablename__ = "test_retest_records"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_test_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    replacement_test_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    retest_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="OBSERVATION_REPEAT, FULL_TEST_REPEAT",
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    justification: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    authorized_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    authorized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="PENDING_APPROVAL",
        server_default=text("'PENDING_APPROVAL'"),
        nullable=False,
    )
    original_result_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    replacement_result_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    __table_args__ = (Index("ix_test_retest_records_orig", "original_test_record_id"),)


class DatasheetSubmissionHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail of datasheet submissions, returns, and approvals."""

    __tablename__ = "datasheet_submission_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    datasheet_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    datasheet_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_record_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="SUBMIT, RETURN_FOR_CORRECTION, REOPEN, APPROVE",
    )
    from_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    to_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    action_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="SET NULL"),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    datasheet: Mapped["DatasheetRecord"] = relationship(
        "DatasheetRecord",
        back_populates="submission_history",
    )


class TestingAuditLog(UUIDPrimaryKeyMixin, Base):
    """Comprehensive, append-only security and operational audit trail for Module 7."""

    __tablename__ = "testing_audit_logs"
    __test__ = False

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="TEST_EXECUTION, DATASHEET, CALCULATION, ATTACHMENT, DEVIATION, RETEST",
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    performed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    client_ip: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_testing_audit_logs_tenant_time", "tenant_id", "timestamp"),
        Index("ix_testing_audit_logs_entity", "entity_type", "entity_id"),
    )


class ExecutionSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic, laboratory-configurable execution settings."""

    __tablename__ = "execution_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    required_sample_verification_checks: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text(
            '\'["IDENTITY", "CONDITION", "QUANTITY", "EQUIPMENT", "INSTRUCTIONS"]\'::jsonb'
        ),
    )
    allow_technician_pause: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    max_pause_duration_hours: Mapped[int] = mapped_column(
        Integer,
        default=24,
        server_default=text("24"),
        nullable=False,
    )
    equipment_calibration_enforcement: Mapped[str] = mapped_column(
        String(30),
        default="BLOCK",
        server_default=text("'BLOCK'"),
        nullable=False,
        comment="BLOCK, WARN",
    )
    max_attachment_size_mb: Mapped[int] = mapped_column(
        Integer,
        default=10,
        server_default=text("10"),
        nullable=False,
    )
    allowed_attachment_mimes: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text('\'["image/jpeg", "image/png", "application/pdf"]\'::jsonb'),
    )
    offline_sync_max_batch_size: Mapped[int] = mapped_column(
        Integer,
        default=50,
        server_default=text("50"),
        nullable=False,
    )
    offline_cache_ttl_hours: Mapped[int] = mapped_column(
        Integer,
        default=72,
        server_default=text("72"),
        nullable=False,
    )
    idempotency_ttl_seconds: Mapped[int] = mapped_column(
        Integer,
        default=86400,
        server_default=text("86400"),
        nullable=False,
    )


class ValidationPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable quality validation & out-of-range action rules."""

    __tablename__ = "validation_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    lab_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    out_of_range_action: Mapped[str] = mapped_column(
        String(50),
        default="REQUIRE_REASON",
        server_default=text("'REQUIRE_REASON'"),
        nullable=False,
        comment="WARN, CONFIRM, REQUIRE_REASON, MANDATORY_APPROVAL",
    )
    allow_auto_save_on_warning: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    block_submission_on_unapproved_deviation: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )


class SyncBatch(UUIDPrimaryKeyMixin, Base):
    """Offline batch synchronization audit record."""

    __tablename__ = "sync_batches"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        unique=True,
    )
    technician_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    device_identifier: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    client_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )
    total_items: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="PROCESSED",
        server_default=text("'PROCESSED'"),
        nullable=False,
        comment="PROCESSED, CONFLICTS_DETECTED, FAILED",
    )
    result_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("clock_timestamp()"),
        nullable=False,
    )

    conflicts: Mapped[list["SyncConflict"]] = relationship(
        "SyncConflict",
        back_populates="sync_batch",
        cascade="all, delete-orphan",
    )


class SyncConflict(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Details of concurrent conflict detected during offline synchronization."""

    __tablename__ = "sync_conflicts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sync_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sync_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    server_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    client_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    server_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    client_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    is_resolved: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution_strategy: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    sync_batch: Mapped["SyncBatch"] = relationship(
        "SyncBatch",
        back_populates="conflicts",
    )
