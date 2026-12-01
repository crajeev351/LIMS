"""SQLAlchemy 2.x Configuration, Tax/GST, Policy, Approval & Snapshot Models (Module 9 Part L9.1)."""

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


class _AuditActorMixin:
    """Shared created_by / updated_by actor attribution columns."""

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class TaxConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Tenant-editable, effective-dated tax/GST regime configuration."""

    __tablename__ = "tax_configurations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    tax_regime: Mapped[str] = mapped_column(
        String(30),
        default="GST",
        server_default=text("'GST'"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(
        Date,
        default=date.today,
        server_default=text("CURRENT_DATE"),
        nullable=False,
    )
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    validated_by_professional_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    components: Mapped[list[TaxComponent]] = relationship(
        "TaxComponent",
        back_populates="tax_configuration",
    )
    rules: Mapped[list[TaxRule]] = relationship(
        "TaxRule",
        back_populates="tax_configuration",
    )

    __table_args__ = (
        Index("uq_tax_configurations_tenant_code_ver", "tenant_id", "code", "version", unique=True),
    )


class TaxComponent(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Individual tax split components (CGST, SGST, IGST, Cess, etc.)."""

    __tablename__ = "tax_components"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    tax_configuration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    component_code: Mapped[str] = mapped_column(String(30), nullable=False)
    component_name: Mapped[str] = mapped_column(String(100), nullable=False)
    display_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    tax_configuration: Mapped[TaxConfiguration] = relationship(
        "TaxConfiguration",
        back_populates="components",
    )

    __table_args__ = (
        Index(
            "uq_tax_components_cfg_code",
            "tenant_id",
            "tax_configuration_id",
            "component_code",
            unique=True,
        ),
    )


class TaxRule(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Supply-category and place-of-supply tax rate mapping rules."""

    __tablename__ = "tax_rules"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    tax_configuration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supply_category: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        comment="INTRA_STATE, INTER_STATE, EXEMPT, NIL_RATED, EXPORT, REVERSE_CHARGE, SEZ",
    )
    place_of_supply_mode: Mapped[str] = mapped_column(
        String(50),
        default="ANY",
        server_default=text("'ANY'"),
        nullable=False,
    )
    component_rates_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    is_reverse_charge: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(
        Date,
        default=date.today,
        server_default=text("CURRENT_DATE"),
        nullable=False,
    )
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    tax_configuration: Mapped[TaxConfiguration] = relationship(
        "TaxConfiguration",
        back_populates="rules",
    )

    __table_args__ = (
        Index(
            "ix_tax_rules_lookup",
            "tenant_id",
            "tax_configuration_id",
            "supply_category",
            "is_active",
        ),
    )


class HsnSacMaster(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable HSN / SAC service classification master."""

    __tablename__ = "hsn_sac_master"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    code_type: Mapped[str] = mapped_column(String(10), nullable=False, comment="SAC or HSN")
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    default_tax_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="SET NULL"),
        nullable=True,
    )
    effective_from: Mapped[date] = mapped_column(
        Date,
        default=date.today,
        server_default=text("CURRENT_DATE"),
        nullable=False,
    )
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    __table_args__ = (Index("uq_hsn_sac_tenant_code", "tenant_id", "code", unique=True),)


class GstinValidationRule(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable GSTIN format, checksum algorithm, and state code dictionary."""

    __tablename__ = "gstin_validation_rules"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    country_code: Mapped[str] = mapped_column(String(10), nullable=False)
    regex_pattern: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum_algorithm: Mapped[str] = mapped_column(String(50), nullable=False)
    state_code_map_json: Mapped[dict[str, str]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_gstin_validation_rules_tenant_country", "tenant_id", "country_code", unique=True),
    )


class RoundingRule(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable monetary and tax rounding rule."""

    __tablename__ = "rounding_rules"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    rounding_scope: Mapped[str] = mapped_column(
        String(30),
        default="INVOICE_LEVEL",
        server_default=text("'INVOICE_LEVEL'"),
        nullable=False,
    )
    rounding_mode: Mapped[str] = mapped_column(
        String(30),
        default="HALF_UP",
        server_default=text("'HALF_UP'"),
        nullable=False,
    )
    decimal_places: Mapped[int] = mapped_column(
        Integer,
        default=2,
        server_default=text("2"),
        nullable=False,
    )
    emit_round_off_line: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (Index("uq_rounding_rules_tenant_code", "tenant_id", "code", unique=True),)


class ApprovalPolicy(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Generic Approval Engine policy shared across financial and governance subjects."""

    __tablename__ = "approval_policies"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    subject_type: Mapped[str] = mapped_column(String(60), nullable=False)
    required_levels: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    min_amount_threshold: Mapped[Decimal] = MoneyColumn(
        precision=14,
        scale=2,
        nullable=False,
        comment="Minimum amount requiring approval",
    )
    approver_role_codes_json: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    enforce_maker_checker: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("required_levels >= 1", name="approval_policies_levels_positive"),
        CheckConstraint("min_amount_threshold >= 0", name="approval_policies_threshold_nonneg"),
        Index(
            "uq_approval_policies_tenant_subject",
            "tenant_id",
            "subject_type",
            "min_amount_threshold",
            unique=True,
        ),
    )


class ApprovalRequest(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Generic approval request workflow record referenced by Module 9 subjects."""

    __tablename__ = "approval_requests"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject_type: Mapped[str] = mapped_column(String(60), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_policies.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        server_default=text("'PENDING'"),
        nullable=False,
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    current_level: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    required_levels: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    amount_snapshot: Mapped[Decimal | None] = MoneyColumn(precision=14, scale=2, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    decisions: Mapped[list[ApprovalDecision]] = relationship(
        "ApprovalDecision",
        back_populates="approval_request",
    )

    __table_args__ = (
        Index("ix_approval_requests_subject", "tenant_id", "subject_type", "subject_id"),
    )


class ApprovalDecision(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Individual approver decision inside a generic approval request."""

    __tablename__ = "approval_decisions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    approval_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    level_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    decided_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    approval_request: Mapped[ApprovalRequest] = relationship(
        "ApprovalRequest",
        back_populates="decisions",
    )


class PricingChargeRule(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable extra/additional charge & surcharge rules extending Module 4 pricing."""

    __tablename__ = "pricing_charge_rules"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    charge_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="SAMPLE_COLLECTION, TRANSPORTATION, URGENT_TESTING, RETESTING, ADDITIONAL_SERVICE, CUSTOM",
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    calculation_mode: Mapped[str] = mapped_column(
        String(30),
        default="FLAT_AMOUNT",
        server_default=text("'FLAT_AMOUNT'"),
        nullable=False,
    )
    amount_or_percent: Mapped[Decimal] = MoneyColumn(precision=12, scale=2, nullable=False)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("amount_or_percent >= 0", name="pricing_charge_rules_nonneg"),
        Index("uq_pricing_charge_rules_tenant_code", "tenant_id", "code", unique=True),
    )


class ServicePricingSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Immutable pricing and tax snapshot bound to quotation, proforma, and invoice line items."""

    __tablename__ = "service_pricing_snapshots"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    master_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("master_tests.id", ondelete="RESTRICT"),
        nullable=True,
    )
    lab_test_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
        nullable=True,
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=True,
    )
    pricing_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_pricing_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    pricing_source: Mapped[str] = mapped_column(String(50), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    base_unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    applied_unit_rate: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
        nullable=False,
    )
    discount_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    additional_charges_amount: Mapped[Decimal] = MoneyColumn(
        precision=14,
        scale=2,
        nullable=False,
    )
    surcharges_breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    minimum_charge_applied: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    taxable_value: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    tax_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="SET NULL"),
        nullable=True,
    )
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    supply_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tax_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    tax_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    line_total: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    effective_date_used: Mapped[date] = mapped_column(Date, nullable=False)
    snapshot_hash_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint("quantity > 0", name="service_pricing_snapshots_qty_pos"),
        CheckConstraint("taxable_value >= 0", name="service_pricing_snapshots_taxable_nonneg"),
        CheckConstraint("line_total >= 0", name="service_pricing_snapshots_total_nonneg"),
    )


class PaymentMethodConfig(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Tenant-configurable payment method catalogue."""

    __tablename__ = "payment_methods"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    requires_reference: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_bank_details: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requires_cheque_details: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_online_gateway: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (Index("uq_payment_methods_tenant_code", "tenant_id", "code", unique=True),)


class PaymentVerificationPolicy(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable rules determining when payments require secondary verification."""

    __tablename__ = "payment_verification_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_method_code: Mapped[str] = mapped_column(String(40), nullable=False)
    auto_verify_up_to_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    require_second_person_verification: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    require_gateway_webhook: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    allowed_verifier_roles_json: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text('\'["ACCOUNTS_MGR", "LAB_ADMIN"]\'::jsonb'),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "auto_verify_up_to_amount >= 0",
            name="payment_verif_policies_amount_nonneg",
        ),
        Index(
            "uq_payment_verif_policy_tenant_method",
            "tenant_id",
            "payment_method_code",
            unique=True,
        ),
    )


class AgeingBucketDefinition(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable receivable ageing bucket definitions."""

    __tablename__ = "ageing_bucket_definitions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    min_days_overdue: Mapped[int] = mapped_column(Integer, nullable=False)
    max_days_overdue: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    color_code: Mapped[str] = mapped_column(String(30), default="slate", nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("min_days_overdue >= 0", name="ageing_buckets_min_days_nonneg"),
        Index("uq_ageing_buckets_tenant_code", "tenant_id", "code", unique=True),
    )


class CreditPolicy(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Laboratory-level customer credit limit enforcement policy for Module 5 inward checks."""

    __tablename__ = "credit_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    limit_exceeded_action: Mapped[str] = mapped_column(
        String(30),
        default="WARN",
        server_default=text("'WARN'"),
        nullable=False,
        comment="NONE, WARN, BLOCK, MOVE_TO_ON_HOLD",
    )
    check_on_inward_create: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    check_on_inward_accept: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    require_reason_for_override: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    alert_accounts_manager: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )


class BillingTriggerPolicy(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable operational stage at which tests become eligible for invoice generation."""

    __tablename__ = "billing_trigger_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    trigger_mode: Mapped[str] = mapped_column(
        String(40),
        default="ON_TEST_CONFIRMED",
        server_default=text("'ON_TEST_CONFIRMED'"),
        nullable=False,
        comment="ON_INWARD_ACCEPTED, ON_TEST_CONFIRMED, ON_TEST_COMPLETED, ON_REPORT_RELEASED, MANUAL_SELECTION",
    )
    exclude_internal_retests: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )


class TermsAndConditionsTemplate(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable terms & conditions templates for quotations, proformas, and invoices."""

    __tablename__ = "terms_and_conditions_templates"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (Index("uq_terms_templates_tenant_code", "tenant_id", "code", unique=True),)


class PaymentInstructionTemplate(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable customer payment instructions printed on proformas and invoices."""

    __tablename__ = "payment_instruction_templates"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_payment_instr_templates_tenant_code", "tenant_id", "code", unique=True),
    )


class DocumentLabel(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable document headings and mandatory protected legal markings."""

    __tablename__ = "document_labels"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    label_key: Mapped[str] = mapped_column(String(60), nullable=False)
    label_text: Mapped[str] = mapped_column(Text, nullable=False)
    locale: Mapped[str] = mapped_column(
        String(15),
        default="en",
        server_default=text("'en'"),
        nullable=False,
    )
    is_protected_mandatory: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_document_labels_tenant_code_locale", "tenant_id", "code", "locale", unique=True),
    )


class BankAccount(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Laboratory bank account details displayed on proforma/tax invoices."""

    __tablename__ = "bank_accounts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    account_label: Mapped[str] = mapped_column(String(120), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_holder_name: Mapped[str] = mapped_column(String(180), nullable=False)
    account_number_masked: Mapped[str] = mapped_column(String(40), nullable=False)
    encrypted_account_number: Mapped[str] = mapped_column(Text, nullable=False)
    ifsc_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    branch_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    upi_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    swift_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )


class CollectionStatusMaster(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable collection follow-up status options."""

    __tablename__ = "collection_statuses"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    color_code: Mapped[str] = mapped_column(String(30), default="slate", nullable=False)
    is_terminal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_collection_statuses_tenant_code", "tenant_id", "code", unique=True),
    )


class ExpenseCategory(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable operational expense categories (Spec Section 14)."""

    __tablename__ = "expense_categories"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    requires_attachment: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (Index("uq_expense_categories_tenant_code", "tenant_id", "code", unique=True),)


class ExpenseApprovalPolicy(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configurable approval threshold rules for operational expenses."""

    __tablename__ = "expense_approval_policies"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    expense_category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("expense_categories.id", ondelete="RESTRICT"),
        nullable=True,
    )
    auto_approve_up_to_amount: Mapped[Decimal] = MoneyColumn(precision=14, scale=2, nullable=False)
    approval_required_above_amount: Mapped[Decimal] = MoneyColumn(
        precision=14,
        scale=2,
        nullable=False,
    )
    approver_role_code: Mapped[str] = mapped_column(String(50), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )


class FinancialReportDefinition(UUIDPrimaryKeyMixin, TimestampMixin, _AuditActorMixin, Base):
    """Configuration registry for the 14 Spec Section 15 financial reports."""

    __tablename__ = "financial_report_definitions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    report_code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    supported_exports_json: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text('\'["JSON", "CSV", "XLSX", "PDF"]\'::jsonb'),
        nullable=False,
    )
    required_permission_code: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    __table_args__ = (
        Index("uq_financial_report_defs_tenant_code", "tenant_id", "report_code", unique=True),
    )
