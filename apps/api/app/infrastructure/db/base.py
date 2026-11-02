"""SQLAlchemy 2.x Declarative Base and Architectural Model Conventions.

Architectural Rules:
1. Strict Naming Conventions: All indexes, unique constraints, check constraints,
   foreign keys, and primary keys follow standard explicit naming patterns to avoid
   database-dependent automatic names and ensure smooth Alembic migrations.
2. UUID Primary Keys: Default to server-side generated UUIDv4 (gen_random_uuid())
   to prevent enumeration attacks and support distributed/client generation if necessary.
3. UTC Timestamps: All created_at and updated_at timestamps are timezone-aware UTC.
4. Monetary Precision: Currency amounts MUST use Numeric / Decimal with explicit scale
   and precision (e.g., Numeric(12, 2)), NEVER floating point numbers.
5. Soft-Delete Policy: Soft deletion is ONLY allowed where legally or auditably justified
   (e.g., medical test records, regulatory compliance, sample provenance). Hard delete
   is the default for unactivated invitations, expired OTPs, and ephemeral state.
6. Cascade Safety: NO uncontrolled cascading deletes (`ON DELETE CASCADE`). Cascades
   must NEVER cross tenant or audit boundaries. Deletions affecting relational integrity
   must be explicit, transactional, and logged.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, MetaData, Numeric, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Explicit naming conventions for PostgreSQL constraints and indexes
POSTGRES_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=POSTGRES_NAMING_CONVENTION)


class Base(AsyncAttrs, DeclarativeBase):
    """Root declarative base class with global naming conventions and async attribute support."""

    metadata = metadata


class UUIDPrimaryKeyMixin:
    """Mixin providing a server-default UUIDv4 primary key."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
        sort_order=-100,
        comment="Primary key UUIDv4 identifier",
    )


class TimestampMixin:
    """Mixin providing timezone-aware UTC creation and last-update audit timestamps."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Timestamp when row was inserted (UTC)",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        nullable=False,
        comment="Timestamp when row was last modified (UTC)",
    )


def MoneyColumn(
    *,
    precision: int = 12,
    scale: int = 2,
    nullable: bool = False,
    comment: str = "Monetary amount with fixed decimal precision",
) -> Mapped[Decimal]:
    """Helper creating a fixed-precision Decimal column to guarantee financial accuracy."""
    return mapped_column(
        Numeric(precision=precision, scale=scale),
        nullable=nullable,
        comment=comment,
    )
