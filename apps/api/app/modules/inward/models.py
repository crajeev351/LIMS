"""SQLAlchemy 2.x Domain Models for Material Inward, Sample Governance, Requested Tests, and QR Identifiers."""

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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MaterialCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Material / Specimen Categories."""

    __tablename__ = "material_categories"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for system defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Category code e.g. CONCRETE_CEMENT, SOIL_ROCK",
    )
    display_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        Index("ix_material_categories_tenant_code", "tenant_id", "code", unique=True),
    )


class DeliveryModeMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Sample Transit / Delivery Modes."""

    __tablename__ = "delivery_modes"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for system defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Mode code e.g. HAND_DELIVERY, COURIER, TRANSPORT",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    requires_courier_details: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_delivery_modes_tenant_code", "tenant_id", "code", unique=True),)


class RejectionReasonMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Specimen Rejection Criteria."""

    __tablename__ = "rejection_reasons"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for system defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Rejection code e.g. INSUFFICIENT_QUANTITY, DAMAGED_SAMPLE",
    )
    display_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(
        String(30),
        default="HIGH",
        server_default=text("'HIGH'"),
        comment="CRITICAL, HIGH, MEDIUM, LOW",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_rejection_reasons_tenant_code", "tenant_id", "code", unique=True),)


class InwardStatusMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Inward Entry States."""

    __tablename__ = "inward_statuses"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="DRAFT, RECEIVED, UNDER_REVIEW, ACCEPTED, PARTIALLY_ACCEPTED, REJECTED, ON_HOLD, CANCELLED",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    badge_color: Mapped[str] = mapped_column(
        String(30),
        default="gray",
        server_default=text("'gray'"),
    )
    is_terminal: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    __table_args__ = (Index("ix_inward_statuses_tenant_code", "tenant_id", "code", unique=True),)


class SampleOperationalStatusMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Decoupled Sample Operational States."""

    __tablename__ = "sample_operational_statuses"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="AVAILABLE_FOR_TESTING, IN_TESTING, TESTED_RETAINED, CONSUMED_DISPOSED, RETURNED_TO_CUSTOMER",
    )
    display_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    badge_color: Mapped[str] = mapped_column(
        String(30),
        default="blue",
        server_default=text("'blue'"),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    __table_args__ = (
        Index("ix_sample_operational_statuses_tenant_code", "tenant_id", "code", unique=True),
    )


class LabelFormatMaster(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dynamic Master Table for Specimen & Consignment Label Printing Formats."""

    __tablename__ = "label_formats_master"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID (NULL for platform defaults)",
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Format code e.g. THERMAL_50X25, THERMAL_100X50, A4_SHEET_GRID_24",
    )
    display_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    width_mm: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
    )
    height_mm: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
    )
    unit: Mapped[str] = mapped_column(
        String(10),
        default="mm",
        server_default=text("'mm'"),
    )
    orientation: Mapped[str] = mapped_column(
        String(20),
        default="LANDSCAPE",
        server_default=text("'LANDSCAPE'"),
    )
    template_type: Mapped[str] = mapped_column(
        String(50),
        default="ROLL_THERMAL",
        server_default=text("'ROLL_THERMAL'"),
        comment="ROLL_THERMAL, SHEET_A4",
    )
    labels_per_sheet: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_label_formats_tenant_code", "tenant_id", "code", unique=True),)


class StorageLocation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory Storage Racks, Rooms, and Retention Shelves for Specimens."""

    __tablename__ = "storage_locations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique location code e.g. ROOM1-RACK-A3",
    )
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        comment="Descriptive name e.g. Cold Storage Chamber 4C",
    )
    room: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    rack: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    shelf: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    temperature_condition: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Ambient, Cold 4C, Deep Freeze -20C, Desiccator",
    )
    capacity_items: Mapped[int] = mapped_column(
        Integer,
        default=100,
        server_default=text("100"),
    )
    current_occupancy: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (Index("ix_storage_locations_tenant_code", "tenant_id", "code", unique=True),)


class InwardEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Parent Material Inward Consignment Record."""

    __tablename__ = "inward_entries"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS isolation",
    )
    inward_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Sequential inward identifier (e.g. INW-2026-0001)",
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_contacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    received_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    received_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Technician / clerk who accepted receipt at reception",
    )
    delivery_mode: Mapped[str] = mapped_column(
        String(50),
        default="HAND_DELIVERY",
        server_default=text("'HAND_DELIVERY'"),
    )
    courier_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    tracking_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    carrier_vehicle_no: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    customer_ref_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="External DC, Gate pass, or Forwarding letter reference",
    )
    customer_ref_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    sample_condition_on_receipt: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Intact, Ambient, Refrigerated, Damaged, Compromised",
    )
    temperature_celsius: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    seal_intact: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )
    special_instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        comment="DRAFT, RECEIVED, UNDER_REVIEW, ACCEPTED, PARTIALLY_ACCEPTED, REJECTED, ON_HOLD, CANCELLED",
    )
    total_items_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    total_samples_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    is_downstream_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        comment="True once downstream job cards, worksheets, or invoices are generated",
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    items: Mapped[list["InwardItem"]] = relationship(
        "InwardItem",
        back_populates="inward_entry",
        cascade="all, delete-orphan",
        order_by="InwardItem.item_index",
    )
    status_history: Mapped[list["InwardStatusHistory"]] = relationship(
        "InwardStatusHistory",
        back_populates="inward_entry",
        cascade="all, delete-orphan",
        order_by="InwardStatusHistory.created_at",
    )
    acceptance_records: Mapped[list["InwardAcceptanceRecord"]] = relationship(
        "InwardAcceptanceRecord",
        back_populates="inward_entry",
        cascade="all, delete-orphan",
    )
    attachments: Mapped[list["SampleAttachment"]] = relationship(
        "SampleAttachment",
        back_populates="inward_entry",
        cascade="all, delete-orphan",
    )
    amendments: Mapped[list["InwardAmendment"]] = relationship(
        "InwardAmendment",
        back_populates="inward_entry",
        cascade="all, delete-orphan",
        order_by="InwardAmendment.amendment_number",
    )

    __table_args__ = (
        Index("ix_inward_entries_tenant_number", "tenant_id", "inward_number", unique=True),
        Index("ix_inward_entries_tenant_status", "tenant_id", "status"),
        Index("ix_inward_entries_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_inward_entries_received_date", "tenant_id", "received_date"),
    )


class InwardItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Material Item Line within an Inward Consignment (Tier 2)."""

    __tablename__ = "inward_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="1-based index within the inward entry",
    )
    material_category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("material_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    sample_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Descriptive name e.g. Concrete Cubes 150mm",
    )
    grade_or_specification: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    batch_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    lot_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    heat_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    sampling_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    sampling_location: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    sampled_by: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(10, 3),
        default=Decimal("1.000"),
        server_default=text("1.000"),
    )
    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("measurement_units.id", ondelete="SET NULL"),
        nullable=True,
    )

    inward_entry: Mapped["InwardEntry"] = relationship("InwardEntry", back_populates="items")
    samples: Mapped[list["Sample"]] = relationship(
        "Sample",
        back_populates="inward_item",
        cascade="all, delete-orphan",
        order_by="Sample.sample_sub_index",
    )

    __table_args__ = (
        Index("ix_inward_items_entry_index", "inward_entry_id", "item_index", unique=True),
    )


class Sample(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Physical Traceable Specimen / Container Entity (Tier 3)."""

    __tablename__ = "samples"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    inward_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sample_number: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        comment="Sequential sample identifier (e.g. INW-2026-0001-01 or SMP/2026/00001)",
    )
    sample_sub_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="1-based specimen index within item line",
    )
    storage_location_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("storage_locations.id", ondelete="SET NULL"),
        nullable=True,
    )
    operational_status: Mapped[str] = mapped_column(
        String(50),
        default="AVAILABLE_FOR_TESTING",
        server_default=text("'AVAILABLE_FOR_TESTING'"),
        comment="AVAILABLE_FOR_TESTING, IN_TESTING, TESTED_RETAINED, CONSUMED_DISPOSED, RETURNED_TO_CUSTOMER",
    )
    retention_period_days: Mapped[int] = mapped_column(
        Integer,
        default=30,
        server_default=text("30"),
    )
    retention_expiry_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    is_acceptance_approved: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    rejection_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rejection_reasons.id", ondelete="SET NULL"),
        nullable=True,
    )
    rejection_remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    inward_item: Mapped["InwardItem"] = relationship("InwardItem", back_populates="samples")
    identifier: Mapped["SampleIdentifier | None"] = relationship(
        "SampleIdentifier",
        back_populates="sample",
        uselist=False,
        cascade="all, delete-orphan",
    )
    requested_tests: Mapped[list["InwardRequestedTest"]] = relationship(
        "InwardRequestedTest",
        back_populates="sample",
        cascade="all, delete-orphan",
    )
    labels: Mapped[list["SampleLabel"]] = relationship(
        "SampleLabel",
        back_populates="sample",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_samples_tenant_number", "tenant_id", "sample_number", unique=True),
        Index("ix_samples_tenant_operational_status", "tenant_id", "operational_status"),
        Index("ix_samples_retention_expiry", "tenant_id", "retention_expiry_date"),
    )


class SampleIdentifier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cryptographic / Opaque Barcode & QR Code Token for Physical Sample Labeling."""

    __tablename__ = "sample_identifiers"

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
        unique=True,
        index=True,
    )
    qr_token: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
        comment="High-entropy unguessable token string e.g. SMP-TOKEN:uuidv4",
    )
    barcode_value: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Human-readable Code 128 barcode string e.g. INW-2026-0001-01",
    )
    label_type: Mapped[str] = mapped_column(
        String(50),
        default="THERMAL_50X25",
        server_default=text("'THERMAL_50X25'"),
    )

    sample: Mapped["Sample"] = relationship("Sample", back_populates="identifier")


class InwardRequestedTest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Specific Test Parameter requested for a Physical Sample (Tier 4)."""

    __tablename__ = "inward_requested_tests"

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
    lab_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Bound active enabled test catalogue entry",
    )
    test_standard_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_method_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_methods.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING_SCHEDULING",
        server_default=text("'PENDING_SCHEDULING'"),
        comment="PENDING_SCHEDULING, SCHEDULED, IN_PROGRESS, COMPLETED, CANCELLED",
    )
    quoted_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Contractual or catalogue price snapshot at inward receipt",
    )
    priority: Mapped[str] = mapped_column(
        String(30),
        default="REGULAR",
        server_default=text("'REGULAR'"),
        comment="REGULAR, URGENT, TAT_CRITICAL",
    )
    assigned_section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
        nullable=True,
    )

    sample: Mapped["Sample"] = relationship("Sample", back_populates="requested_tests")

    __table_args__ = (
        Index("ix_inward_requested_tests_sample_status", "sample_id", "status"),
        Index("ix_inward_requested_tests_assigned_section", "assigned_section_id"),
    )


class InwardAcceptanceRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Quality Acceptance / Review Protocol Record."""

    __tablename__ = "inward_acceptance_records"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reviewed_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="ACCEPTED, PARTIALLY_ACCEPTED, REJECTED",
    )
    decision_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    discrepancy_details: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    acceptance_protocol_version: Mapped[str] = mapped_column(
        String(20),
        default="v1.0",
        server_default=text("'v1.0'"),
    )

    inward_entry: Mapped["InwardEntry"] = relationship(
        "InwardEntry", back_populates="acceptance_records"
    )


class SampleAttachment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Photographic Evidence, Chain of Custody, Gate Pass Scans."""

    __tablename__ = "sample_attachments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sample_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("samples.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    file_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    file_key: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="S3 object storage path",
    )
    file_size_bytes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    attachment_category: Mapped[str] = mapped_column(
        String(50),
        default="SAMPLE_PHOTO_RECEIPT",
        server_default=text("'SAMPLE_PHOTO_RECEIPT'"),
        comment="SAMPLE_PHOTO_RECEIPT, GATE_PASS, CHAIN_OF_CUSTODY, TEST_REQUEST_FORM, DISCREPANCY_PHOTO",
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    inward_entry: Mapped["InwardEntry"] = relationship("InwardEntry", back_populates="attachments")


class SampleLabel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit Log of Barcode / QR Label Prints and Reprints."""

    __tablename__ = "sample_labels"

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
    label_format: Mapped[str] = mapped_column(
        String(50),
        default="THERMAL_50X25",
        server_default=text("'THERMAL_50X25'"),
        comment="THERMAL_50X25, THERMAL_100X50, A4_SHEET_GRID_24",
    )
    printed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    print_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )
    is_reprint: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )
    reprint_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Reason required if is_reprint=True (e.g. Label torn, barcode unreadable)",
    )

    sample: Mapped["Sample"] = relationship("Sample", back_populates="labels")


class InwardStatusHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit Trail for Inward Consignment Lifecycle State Transitions."""

    __tablename__ = "inward_status_history"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    new_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    inward_entry: Mapped["InwardEntry"] = relationship(
        "InwardEntry", back_populates="status_history"
    )


class InwardAmendment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Controlled Amendment Audit History for Inward Consignments."""

    __tablename__ = "inward_amendments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amendment_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Sequential revision number (1, 2, 3...)",
    )
    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Justification for amendment after inward lock",
    )
    changes_summary: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        comment="Structured diff of changes before and after amendment",
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        server_default=text("'PENDING'"),
        comment="PENDING, APPROVED, REJECTED",
    )

    inward_entry: Mapped["InwardEntry"] = relationship("InwardEntry", back_populates="amendments")

    __table_args__ = (
        Index("ix_inward_amendments_entry_num", "inward_entry_id", "amendment_number", unique=True),
    )
