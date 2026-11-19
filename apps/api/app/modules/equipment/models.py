"""SQLAlchemy 2.x Domain Models for Laboratory Equipment, Instruments, Calibration Governance, and Maintenance Logs."""

import uuid
from datetime import date, datetime
from decimal import Decimal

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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Instrument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory Equipment and Testing Instrument Register.

    Represents physical apparatus, belling machines, compression rigs,
    ovens, balances, spectrometers, and calipers.
    """

    __tablename__ = "instruments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    laboratory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent laboratory reference",
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Assigned testing department or laboratory section",
    )
    instrument_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique internal asset identification code (e.g. 'EQ-CIV-001', 'BAL-CHEM-04')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Full equipment name (e.g. 'Digital Compression Testing Machine 2000 kN')",
    )
    manufacturer: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Equipment manufacturer or make (e.g. 'Controls Group', 'Mettler Toledo')",
    )
    model_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Manufacturer equipment model number",
    )
    serial_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Manufacturer factory serial number",
    )
    range_minimum: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4),
        nullable=True,
        comment="Operational measuring range minimum",
    )
    range_maximum: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4),
        nullable=True,
        comment="Operational measuring range maximum",
    )
    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("measurement_units.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Unit of measurement for instrument operational range",
    )
    least_count: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4),
        nullable=True,
        comment="Instrument resolution / least count",
    )
    purchase_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Procurement / invoice date",
    )
    installation_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Date installed and commissioned in laboratory bench",
    )
    calibration_frequency_days: Mapped[int] = mapped_column(
        Integer,
        default=365,
        server_default=text("365"),
        nullable=False,
        comment="Standard calibration validity interval in days",
    )
    current_calibration_due: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        index=True,
        comment="Earliest upcoming calibration due date (cached for fast indexing)",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="ACTIVE",
        server_default=text("'ACTIVE'"),
        nullable=False,
        index=True,
        comment="Equipment operational status (ACTIVE, MAINTENANCE, OUT_OF_SERVICE, DECOMMISSIONED)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational status",
    )

    # Relationships
    calibrations: Mapped[list["InstrumentCalibration"]] = relationship(
        "InstrumentCalibration",
        back_populates="instrument",
        cascade="all, delete-orphan",
        order_by="InstrumentCalibration.due_date.desc()",
    )
    maintenance_logs: Mapped[list["InstrumentMaintenanceLog"]] = relationship(
        "InstrumentMaintenanceLog",
        back_populates="instrument",
        cascade="all, delete-orphan",
        order_by="InstrumentMaintenanceLog.maintenance_date.desc()",
    )

    __table_args__ = (
        Index(
            "uq_instruments_tenant_asset_code",
            "tenant_id",
            "instrument_id",
            unique=True,
        ),
    )


class InstrumentCalibration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Accredited Instrument Calibration Records and Expiry Tracking.

    Adheres to ISO 17025 clause 6.4: All equipment requiring calibration
    must be calibrated, labeled, and barred from test execution upon expiry
    unless explicitly overridden with an auditable justification.
    """

    __tablename__ = "instrument_calibrations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target instrument reference",
    )
    calibration_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date calibration was performed",
    )
    due_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        comment="Calibration expiration deadline",
    )
    calibrated_by_agency: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="External accredited calibration agency or in-house calibration lab",
    )
    certificate_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Official calibration certificate reference number",
    )
    certificate_file_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="S3 object key / secure URL of uploaded calibration certificate PDF",
    )
    traceability_details: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="National / international traceability chain (e.g. NPL India / NIST)",
    )
    uncertainty_measurement: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Measurement uncertainty (e.g. '+/- 0.5% of reading at k=2')",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="VALID",
        server_default=text("'VALID'"),
        nullable=False,
        index=True,
        comment="Calibration governance status (VALID, EXPIRED, OVERRIDDEN)",
    )
    override_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Mandatory justification if expired instrument was authorized for exceptional use",
    )
    overridden_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Authorized user (Technical Manager / Quality Head) who approved the override",
    )
    overridden_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when calibration override was recorded",
    )

    # Relationships
    instrument: Mapped["Instrument"] = relationship(
        "Instrument",
        back_populates="calibrations",
    )

    __table_args__ = (
        Index(
            "uq_instrument_calibrations_tenant_cert",
            "tenant_id",
            "certificate_number",
            unique=True,
        ),
    )


class InstrumentMaintenanceLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Historical Preventive and Breakdown Maintenance Log for Equipment."""

    __tablename__ = "instrument_maintenance_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS isolation",
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target instrument reference",
    )
    maintenance_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date maintenance or inspection was conducted",
    )
    event_type: Mapped[str] = mapped_column(
        String(50),
        default="PREVENTIVE",
        server_default=text("'PREVENTIVE'"),
        nullable=False,
        index=True,
        comment="Maintenance category (PREVENTIVE, BREAKDOWN, VERIFICATION, SERVICE)",
    )
    service_provider: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Service company or internal maintenance technician",
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Detailed log of maintenance work performed and parts replaced",
    )
    cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Maintenance expense incurred",
    )
    performed_by_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Name of technician or service engineer who performed the maintenance",
    )
    next_scheduled_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Recommended date for next scheduled preventive service",
    )

    # Relationships
    instrument: Mapped["Instrument"] = relationship(
        "Instrument",
        back_populates="maintenance_logs",
    )


class EquipmentTestLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Mapping between Laboratory Instruments and Applicable Master Tests."""

    __tablename__ = "equipment_test_links"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for strict RLS boundary isolation",
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Target instrument reference",
    )
    master_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("master_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Associated master test blueprint reference",
    )
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether this instrument is mandatory for executing the test",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active link status flag",
    )

    __table_args__ = (
        Index(
            "uq_equipment_test_links_tenant_inst_test",
            "tenant_id",
            "instrument_id",
            "master_test_id",
            unique=True,
        ),
    )
