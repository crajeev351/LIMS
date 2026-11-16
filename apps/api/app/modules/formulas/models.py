"""SQLAlchemy 2.x Domain Models for Calculation Formulas, AST Representations, and Immutable Versioning."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CalculationFormula(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Central Calculation Formula Master.

    Platform-wide formulas have tenant_id = NULL.
    Formula calculations are versioned and immutable once published.
    """

    __tablename__ = "calculation_formulas"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master formulas)",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Formula machine code identifier (e.g. 'FORM_CONC_COMP_STR', 'FORM_SOIL_MDD')",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Descriptive formula name (e.g. 'Compressive Strength of Concrete Cubes')",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Technical explanation, standard reference, or mathematical notes",
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="Pointer to latest active published FormulaVersion ID",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
        comment="Active operational status",
    )

    # Relationships
    versions: Mapped[list["FormulaVersion"]] = relationship(
        "FormulaVersion",
        back_populates="formula",
        cascade="all, delete-orphan",
        order_by="FormulaVersion.version_number.desc()",
    )

    __table_args__ = (
        Index(
            "uq_calculation_formulas_system_code",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
        Index(
            "uq_calculation_formulas_tenant_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
        ),
    )


class FormulaVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable Formula Version Definition.

    Stores the raw algebraic expression, validated AST structure, input parameters,
    and output rounding. Once status == 'PUBLISHED', is_locked is set to TRUE
    and the version cannot be edited or deleted.
    """

    __tablename__ = "formula_versions"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tenant ID for RLS isolation (NULL for platform master versions)",
    )
    formula_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calculation_formulas.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Parent formula master reference",
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="Sequential version integer (1, 2, 3...)",
    )
    expression: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Safe algebraic expression string (e.g. '(load_kn * 1000) / (length_mm * width_mm)')",
    )
    ast_representation: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Parsed and validated AST whitelist JSON representation for deterministic evaluation",
    )
    input_parameters: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Schema of input variables: [{name, symbol, unit_symbol, data_type, required, default}]",
    )
    output_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("measurement_units.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Measurement unit of the evaluated formula output",
    )
    rounding_places: Mapped[int] = mapped_column(
        Integer,
        default=2,
        server_default=text("2"),
        nullable=False,
        comment="Decimal precision rounding for evaluated result",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="DRAFT",
        server_default=text("'DRAFT'"),
        nullable=False,
        index=True,
        comment="Lifecycle status (DRAFT, SANDBOX_TESTED, PUBLISHED, DEPRECATED)",
    )
    is_locked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment="True if published. Locked versions are strictly immutable.",
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Platform Super Admin or Technical Head user ID who approved this version",
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when version was approved and locked",
    )
    change_summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Summary of revisions made compared to previous version",
    )

    # Relationships
    formula: Mapped["CalculationFormula"] = relationship(
        "CalculationFormula",
        back_populates="versions",
    )
    output_unit: Mapped[Any | None] = relationship(
        "MeasurementUnit",
        foreign_keys=[output_unit_id],
    )

    __table_args__ = (
        Index(
            "uq_formula_versions_formula_version",
            "formula_id",
            "version_number",
            unique=True,
        ),
    )
