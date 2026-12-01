"""SQLAlchemy 2.x Domain Models for Catalogues, Measurement Units, Standards, Methods, and Enabled Tests."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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


class MeasurementUnit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """SI and Imperial Measurement Units Catalogue.

    Platform-wide master units have tenant_id = NULL.
    Laboratory-customized units have tenant_id set to their tenant.
    """

    __tablename__ = "measurement_units"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform system units)",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Unit descriptive name (e.g. Megapascal, Millimeter, Gram)",
    )
    symbol: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Canonical unit symbol (e.g. MPa, mm, g, kN, %)",
    )
    dimension: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Physical dimension (LENGTH, MASS, FORCE, PRESSURE, TEMPERATURE, PERCENTAGE, TIME, AREA, VOLUME, DIMENSIONLESS)",
    )
    base_unit_symbol: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Standard SI base unit for dimensional conversion (e.g. Pa, m, kg)",
    )
    conversion_factor_to_base: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
        default=Decimal("1.0"),
        server_default=text("1.0"),
        comment="Linear multiplier factor to convert value to SI base unit: base_value = (val * factor) + offset",
    )
    conversion_offset: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
        default=Decimal("0.0"),
        server_default=text("0.0"),
        comment="Additive offset for affine conversion (e.g. Celsius to Kelvin: +273.15)",
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True if provided by platform default catalogue",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational status",
    )

    __table_args__ = (
        Index(
            "uq_measurement_units_system_symbol",
            "symbol",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_measurement_units_tenant_symbol",
            "tenant_id",
            "symbol",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class TestStandard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Accredited Testing Standards Master (e.g. IS 516, ASTM C39, ISO 17025).

    Platform-wide master standards have tenant_id = NULL.
    """

    __test__ = False
    __tablename__ = "test_standards"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master standards)",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Standard identifier code (e.g. 'IS 516 (Part 1/Sec 1): 2021', 'ASTM C39/C39M-21')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Full title of the standard",
    )
    organization: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Publishing standards body (BIS, ASTM, ISO, DIN, BS, AASHTO, IRC)",
    )
    year: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Publication revision year (e.g. '2021')",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="CURRENT",
        server_default=text("'CURRENT'"),
        nullable=False,
        index=True,
        comment="Standard status (CURRENT, SUPERSEDED, WITHDRAWN)",
    )
    effective_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Effective date of this standard revision",
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Reference to newer standard if superseded",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Scope and summary notes of standard",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active status flag",
    )

    # Relationships
    methods: Mapped[list["TestMethod"]] = relationship(
        "TestMethod",
        back_populates="standard",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "uq_test_standards_system_code",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_test_standards_tenant_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class TestMethod(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Specific Test Methods or Procedures under a Standard."""

    __test__ = False
    __tablename__ = "test_methods"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master methods)",
    )
    standard_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent standard reference",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Method clause/code (e.g. 'IS 516:CL-5', 'ASTM C39:PROC-A')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Descriptive name of testing method",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Operational procedure description",
    )
    apparatus_required: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Required laboratory apparatus/instruments list",
    )
    sample_preparation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Sample preparation and conditioning protocol",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active status flag",
    )

    # Relationships
    standard: Mapped["TestStandard"] = relationship(
        "TestStandard",
        back_populates="methods",
    )

    __table_args__ = (
        Index(
            "uq_test_methods_system_code",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_test_methods_tenant_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class MasterTest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Central Master Test Catalogue defining standardized tests.

    Platform-wide master tests have tenant_id = NULL.
    Laboratories subscribe to and enable these tests in laboratory_enabled_tests.
    """

    __test__ = False
    __tablename__ = "master_tests"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master tests)",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Canonical machine test code (e.g. 'TEST_CONC_COMP_01', 'TEST_SOIL_CBR_01')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Display name of the test (e.g. 'Compressive Strength of Concrete Cubes')",
    )
    discipline: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="High-level engineering discipline (CIVIL, MECHANICAL, CHEMICAL, NDT, BIOLOGICAL, ELECTRICAL)",
    )
    sub_discipline: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Sub-discipline category (e.g. 'Concrete & Aggregates', 'Soil Mechanics', 'Steel Testing')",
    )
    department: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Default testing department / section assignment",
    )
    default_section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Default laboratory section assignment recommendation",
    )
    standard_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_standards.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Associated primary testing standard",
    )
    method_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_methods.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Associated specific testing method",
    )
    formula_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calculation_formulas.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Designated calculation formula engine ID",
    )
    default_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("measurement_units.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Default measurement unit for test result",
    )
    turnaround_time_hours: Mapped[int] = mapped_column(
        Integer,
        default=24,
        server_default=text("24"),
        nullable=False,
        comment="Standard turnaround time in hours",
    )
    sample_retention_days: Mapped[int] = mapped_column(
        Integer,
        default=30,
        server_default=text("30"),
        nullable=False,
        comment="Post-test remnant sample retention duration in days",
    )
    minimum_sample_quantity: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Minimum required quantity for specimen (e.g. '3 Cubes of 150mm', '10 kg representative sample')",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Detailed technical scope and testing principles",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active catalogue status",
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Configuration revision integer",
    )
    datasheet_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasheet_templates.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Default observation datasheet template blueprint",
    )
    report_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("report_templates.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Default test certificate report template blueprint",
    )

    # Relationships
    standard: Mapped["TestStandard | None"] = relationship(
        "TestStandard", foreign_keys=[standard_id]
    )
    method: Mapped["TestMethod | None"] = relationship("TestMethod", foreign_keys=[method_id])
    default_unit: Mapped["MeasurementUnit | None"] = relationship(
        "MeasurementUnit", foreign_keys=[default_unit_id]
    )
    formula: Mapped["CalculationFormula | None"] = relationship(  # noqa: F821
        "CalculationFormula", foreign_keys=[formula_id]
    )

    __table_args__ = (
        Index(
            "uq_master_tests_system_code",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_master_tests_tenant_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class LaboratoryEnabledTest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Laboratory-Specific Test Catalogue Activation, Pricing, and GST Parameters.

    Represents a master test enabled by a specific laboratory tenant.
    """

    __test__ = False
    __tablename__ = "laboratory_enabled_tests"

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
    master_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("master_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Master catalogue test reference",
    )
    custom_formula_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calculation_formulas.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Future-proofing column for lab-specific formula override. Checked NULL in Module 3.",
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Assigned laboratory testing section",
    )
    standard_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Base customer price per test in local currency",
    )
    minimum_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Floor price below which discounts cannot be applied",
    )
    sac_code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="998346",
        server_default=text("'998346'"),
        comment="Services Accounting Code for technical testing & analysis services",
    )
    gst_rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("18.00"),
        server_default=text("18.00"),
        comment="Applicable GST rate percentage",
    )
    tax_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tax_configurations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Single-source TaxConfiguration link introduced by Module 9",
    )
    hsn_sac_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hsn_sac_master.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="HSN/SAC Master reference introduced by Module 9",
    )
    is_accredited: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Whether test is covered under laboratory NABL / ISO 17025 scope of accreditation",
    )
    turnaround_days: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
        nullable=False,
        comment="Laboratory committed turnaround duration in days",
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational status in this facility",
    )

    # Relationships
    master_test: Mapped["MasterTest"] = relationship("MasterTest")
    pricing_rules: Mapped[list["TestPricingRule"]] = relationship(
        "TestPricingRule",
        back_populates="enabled_test",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "uq_lab_enabled_tests_tenant_test",
            "tenant_id",
            "master_test_id",
            unique=True,
        ),
        # Decision 12: In Module 3, custom_formula_id is strictly prohibited (must remain NULL)
        CheckConstraint(
            "custom_formula_id IS NULL",
            name="chk_custom_formula_prohibited",
        ),
    )


class TestPricingRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer-Specific or Contractual Test Pricing Overrides."""

    __test__ = False
    __tablename__ = "test_pricing_rules"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Tenant ID for RLS boundary isolation",
    )
    laboratory_enabled_test_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_enabled_tests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Target enabled test reference",
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Optional specific customer identifier (NULL for general contract tier)",
    )
    pricing_dimension: Mapped[str] = mapped_column(
        String(40),
        default="CUSTOMER_RATE",
        server_default=text("'CUSTOMER_RATE'"),
        nullable=False,
        comment="CUSTOMER_RATE, CONTRACT_RATE, SECTION_RATE, MATERIAL_RATE, BULK_DISCOUNT, SURCHARGE",
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("laboratory_sections.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Optional laboratory section scope for pricing rule",
    )
    material_category_code: Mapped[str | None] = mapped_column(
        String(60),
        nullable=True,
        comment="Optional material category code for material-specific pricing",
    )
    contract_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
        comment="Optional contract identifier for contract-based pricing",
    )
    min_quantity: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
        comment="Minimum test quantity required for rule/bulk tier eligibility",
    )
    discount_percent: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
        comment="Optional discount percentage rule",
    )
    priority_order: Mapped[int] = mapped_column(
        Integer,
        default=100,
        server_default=text("100"),
        nullable=False,
        comment="Deterministic precedence tie-breaker (lower wins)",
    )
    rate: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment="Agreed custom contractual test price",
    )
    effective_from: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Commencement date of custom rate",
    )
    effective_to: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Optional expiration date of contracted price",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active rule status flag",
    )

    # Relationships
    enabled_test: Mapped["LaboratoryEnabledTest"] = relationship(
        "LaboratoryEnabledTest",
        back_populates="pricing_rules",
    )
