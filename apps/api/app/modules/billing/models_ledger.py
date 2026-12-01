"""SQLAlchemy 2.x Financial Document, Ledger, Payment, Adjustment & Period Models (L9.1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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

from app.infrastructure.db.base import (
    Base,
    MoneyColumn,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.modules.billing.models_config import _AuditActorMixin


class Quotation(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Pre-testing customer quotation (non-posting document)."""

    __tablename__ = "quotations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quotation_number: Mapped[str] = mapped_column(String(80), nullable=False)
    quotation_date: Mapped[date] = mapped_column(Date, nullable=False)
    validity_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inward_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    billing_address_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    site_address_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    subtotal_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    total_payable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    terms_and_conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    prepared_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    authorized_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_hash_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list[QuotationItem]] = relationship(
        "QuotationItem",
        back_populates="quotation",
    )

    __table_args__ = (
        CheckConstraint("total_payable_amount >= 0", name="quotations_total_nonneg"),
        Index("uq_quotations_tenant_number", "tenant_id", "quotation_number", unique=True),
    )


class QuotationItem(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Line item inside a customer quotation linked to immutable pricing snapshot."""

    __tablename__ = "quotation_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quotation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    pricing_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
    )

    quotation: Mapped[Quotation] = relationship("Quotation", back_populates="items")

    __table_args__ = (CheckConstraint("quantity > 0", name="quotation_items_qty_pos"),)


class ProformaInvoice(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Proforma invoice using separate sequence and mandatory non-tax marking."""

    __tablename__ = "proforma_invoices"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    proforma_number: Mapped[str] = mapped_column(String(80), nullable=False)
    proforma_date: Mapped[date] = mapped_column(Date, nullable=False)
    validity_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    inward_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    subtotal_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_estimate_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    total_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    payment_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    terms_and_conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    mandatory_marking_text: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_hash_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    items: Mapped[list[ProformaInvoiceItem]] = relationship(
        "ProformaInvoiceItem",
        back_populates="proforma_invoice",
    )

    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="proforma_invoices_total_nonneg"),
        Index("uq_proforma_tenant_number", "tenant_id", "proforma_number", unique=True),
    )


class ProformaInvoiceItem(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Line item inside a proforma invoice."""

    __tablename__ = "proforma_invoice_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    proforma_invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("proforma_invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_estimate_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    pricing_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
    )

    proforma_invoice: Mapped[ProformaInvoice] = relationship(
        "ProformaInvoice",
        back_populates="items",
    )

    __table_args__ = (CheckConstraint("quantity > 0", name="proforma_items_qty_pos"),)


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Official GST Tax Invoice; immutable once is_locked=true via PostgreSQL trigger."""

    __tablename__ = "invoices"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    draft_reference: Mapped[str] = mapped_column(String(80), nullable=False)
    financial_year_label: Mapped[str | None] = mapped_column(String(20), nullable=True)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    proforma_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("proforma_invoices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    inward_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inward_entries.id", ondelete="RESTRICT"),
        nullable=True,
    )
    customer_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    purchase_order_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lab_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    customer_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    place_of_supply_state_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    supply_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_reverse_charge: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    subtotal_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    cgst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    sgst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    igst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    cess_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    round_off_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    total_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        nullable=False,
        index=True,
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    issued_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_hash_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    e_invoice_irn: Mapped[str | None] = mapped_column(String(128), nullable=True)
    e_invoice_ack_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list[InvoiceItem]] = relationship("InvoiceItem", back_populates="invoice")
    allocations: Mapped[list[PaymentAllocation]] = relationship(
        "PaymentAllocation",
        back_populates="invoice",
    )

    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="invoices_total_nonneg"),
        CheckConstraint("taxable_amount >= 0", name="invoices_taxable_nonneg"),
        Index(
            "uq_invoices_tenant_number",
            "tenant_id",
            "invoice_number",
            unique=True,
            postgresql_where=text("invoice_number IS NOT NULL"),
        ),
        Index(
            "uq_invoices_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_invoices_tenant_customer_date", "tenant_id", "customer_id", "invoice_date"),
    )


class InvoiceItem(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Immutable line item on a tax invoice with frozen pricing and tax breakup."""

    __tablename__ = "invoice_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    test_reference_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
        nullable=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    cgst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    sgst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    igst_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    cess_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    pricing_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("service_pricing_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
    )

    invoice: Mapped[Invoice] = relationship("Invoice", back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="invoice_items_qty_pos"),
        CheckConstraint("line_total >= 0", name="invoice_items_total_nonneg"),
    )


class BillingLink(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Unique lineage guard linking source lab items to quote/proforma/invoice lines (prevents double billing)."""

    __tablename__ = "billing_links"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        comment="INWARD_REQUESTED_TEST, TEST_REQUEST_ITEM, TEST_RECORD, CUSTOM_SERVICE",
    )
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    quotation_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotation_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    proforma_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("proforma_invoice_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    invoice_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoice_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    is_active_invoice_bill: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "uq_billing_links_active_invoice_source",
            "tenant_id",
            "source_type",
            "source_id",
            unique=True,
            postgresql_where=text("is_active_invoice_bill = true AND invoice_item_id IS NOT NULL"),
        ),
    )


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Customer payment / advance receipt record prior to and after verification."""

    __tablename__ = "payments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    primary_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    payment_method_code: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    bank_details_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    cheque_number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cheque_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    attachment_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_advance: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)

    allocations: Mapped[list[PaymentAllocation]] = relationship(
        "PaymentAllocation",
        back_populates="payment",
    )
    receipt: Mapped[PaymentReceipt | None] = relationship(
        "PaymentReceipt",
        back_populates="payment",
        uselist=False,
    )

    __table_args__ = (
        CheckConstraint("amount > 0", name="payments_amount_positive"),
        Index(
            "uq_payments_tenant_method_ref",
            "tenant_id",
            "payment_method_code",
            "payment_reference",
            unique=True,
            postgresql_where=text("payment_reference IS NOT NULL"),
        ),
        Index(
            "uq_payments_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )


class PaymentAllocation(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Allocation mapping a verified payment or customer credit to an invoice."""

    __tablename__ = "payment_allocations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    allocated_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    allocated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    allocated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    is_reversed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    payment: Mapped[Payment] = relationship("Payment", back_populates="allocations")
    invoice: Mapped[Invoice] = relationship("Invoice", back_populates="allocations")

    __table_args__ = (
        CheckConstraint("allocated_amount > 0", name="payment_allocations_amount_positive"),
    )


class PaymentReceipt(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Immutable payment/advance receipt linked to Payment."""

    __tablename__ = "payment_receipts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    receipt_number: Mapped[str] = mapped_column(String(80), nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_advance_receipt: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_hash_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    payment: Mapped[Payment] = relationship("Payment", back_populates="receipt")

    __table_args__ = (
        Index("uq_payment_receipts_tenant_number", "tenant_id", "receipt_number", unique=True),
    )


class PaymentGatewayConfig(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Encrypted per-tenant payment gateway adapter configuration."""

    __tablename__ = "payment_gateway_configs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    provider_code: Mapped[str] = mapped_column(String(50), nullable=False)
    encrypted_credentials: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_webhook_secret: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_payment_gw_cfg_tenant_provider", "tenant_id", "provider_code", unique=True),
    )


class PaymentWebhookEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Idempotent inbound payment gateway webhook verification log."""

    __tablename__ = "payment_webhook_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    provider_code: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(150), nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload_hash_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "uq_payment_webhook_provider_event",
            "tenant_id",
            "provider_code",
            "provider_event_id",
            unique=True,
        ),
    )


class CustomerLedgerEntry(UUIDPrimaryKeyMixin, Base):
    """Authoritative append-only financial ledger per customer (no UPDATE/DELETE)."""

    __tablename__ = "customer_ledger_entries"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_document_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    particulars: Mapped[str] = mapped_column(String(300), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    debit_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    credit_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    reversal_of_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_ledger_entries.id", ondelete="RESTRICT"),
        nullable=True,
    )
    posted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("debit_amount >= 0", name="ledger_debit_nonneg"),
        CheckConstraint("credit_amount >= 0", name="ledger_credit_nonneg"),
        CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)",
            name="ledger_single_side_nonzero",
        ),
        Index(
            "ix_ledger_tenant_customer_date",
            "tenant_id",
            "customer_id",
            "transaction_date",
            "posted_at",
        ),
        Index("ix_ledger_source_ref", "tenant_id", "source_entity_type", "source_entity_id"),
    )


class OpeningBalanceEntry(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Controlled opening balance onboarding record requiring approval before ledger posting."""

    __tablename__ = "opening_balance_entries"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    balance_side: Mapped[str] = mapped_column(String(10), nullable=False, comment="DEBIT or CREDIT")
    amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    posted_ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_ledger_entries.id", ondelete="RESTRICT"),
        nullable=True,
    )

    __table_args__ = (CheckConstraint("amount > 0", name="opening_balance_amount_positive"),)


class CollectionFollowUpNote(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Overdue collections follow-up note and customer payment commitment tracking."""

    __tablename__ = "collection_follow_up_notes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    collection_status_code: Mapped[str] = mapped_column(String(40), nullable=False)
    commitment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    note_text: Mapped[str] = mapped_column(Text, nullable=False)


class CreditNote(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Downward GST/billing adjustment linked to an original issued Tax Invoice."""

    __tablename__ = "credit_notes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    credit_note_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    credit_note_date: Mapped[date] = mapped_column(Date, nullable=False)
    original_invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    taxable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    total_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)

    items: Mapped[list[CreditNoteItem]] = relationship(
        "CreditNoteItem",
        back_populates="credit_note",
    )

    __table_args__ = (
        CheckConstraint("total_amount > 0", name="credit_notes_total_pos"),
        Index(
            "uq_credit_notes_tenant_number",
            "tenant_id",
            "credit_note_number",
            unique=True,
            postgresql_where=text("credit_note_number IS NOT NULL"),
        ),
    )


class CreditNoteItem(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Credit note line item."""

    __tablename__ = "credit_note_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    credit_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("credit_notes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_invoice_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoice_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)

    credit_note: Mapped[CreditNote] = relationship("CreditNote", back_populates="items")


class DebitNote(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Upward GST/billing adjustment linked to an original issued Tax Invoice."""

    __tablename__ = "debit_notes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    debit_note_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    debit_note_date: Mapped[date] = mapped_column(Date, nullable=False)
    original_invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    taxable_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    total_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_breakup_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pdf_file_key: Mapped[str | None] = mapped_column(String(500), nullable=True)

    items: Mapped[list[DebitNoteItem]] = relationship(
        "DebitNoteItem",
        back_populates="debit_note",
    )

    __table_args__ = (
        CheckConstraint("total_amount > 0", name="debit_notes_total_pos"),
        Index(
            "uq_debit_notes_tenant_number",
            "tenant_id",
            "debit_note_number",
            unique=True,
            postgresql_where=text("debit_note_number IS NOT NULL"),
        ),
    )


class DebitNoteItem(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Debit note line item."""

    __tablename__ = "debit_note_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    debit_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("debit_notes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_invoice_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoice_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)

    debit_note: Mapped[DebitNote] = relationship("DebitNote", back_populates="items")


class Refund(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Customer refund linked to original payment and gated by approval engine."""

    __tablename__ = "refunds"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    refund_date: Mapped[date] = mapped_column(Date, nullable=False)
    refund_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    refund_method_code: Mapped[str] = mapped_column(String(40), nullable=False)
    reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reason_catalogue.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    convert_to_customer_credit: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    supporting_attachment_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)

    __table_args__ = (
        CheckConstraint("refund_amount > 0", name="refunds_amount_positive"),
        Index(
            "uq_refunds_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )


class Vendor(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Supplier master for operational expense tracking (Spec Section 14)."""

    __tablename__ = "vendors"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (Index("uq_vendors_tenant_name", "tenant_id", "name", unique=True),)


class Expense(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Operational laboratory expense record (basic visibility only; not full accounting)."""

    __tablename__ = "expenses"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    expense_number: Mapped[str] = mapped_column(String(80), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        nullable=True,
    )
    expense_category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("expense_categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    instrument_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="SET NULL"),
        nullable=True,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    total_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_details_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    vendor_gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_method_code: Mapped[str] = mapped_column(String(40), nullable=False)
    bill_attachment_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    entered_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="expenses_total_nonneg"),
        Index("uq_expenses_tenant_number", "tenant_id", "expense_number", unique=True),
    )


class FinancialPeriod(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Monthly/fiscal accounting period controlling closed-period posting locks."""

    __tablename__ = "financial_periods"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    period_code: Mapped[str] = mapped_column(String(30), nullable=False)
    financial_year_label: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="OPEN",
        server_default=text("'OPEN'"),
        nullable=False,
    )
    closed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopened_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    closing_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        CheckConstraint("period_end >= period_start", name="financial_periods_date_order"),
        Index("uq_financial_periods_tenant_code", "tenant_id", "period_code", unique=True),
    )
