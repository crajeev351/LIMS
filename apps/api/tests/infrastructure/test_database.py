"""Tests for SQLAlchemy engine, connection pooling, and base model conventions."""

from decimal import Decimal

import pytest
from sqlalchemy import String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import (
    POSTGRES_NAMING_CONVENTION,
    Base,
    MoneyColumn,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.infrastructure.db.engine import get_engine, get_session_factory


class SampleModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Temporary ORM model to verify mixins and conventions."""

    __tablename__ = "test_sample_conventions"

    name: Mapped[str] = mapped_column(String(50), nullable=False)
    price: Mapped[Decimal] = MoneyColumn()


@pytest.mark.asyncio
async def test_db_engine_connectivity() -> None:
    """Verifies that the configured engine can connect to PostgreSQL and execute queries."""
    engine = get_engine()
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1


@pytest.mark.asyncio
async def test_base_model_conventions_metadata() -> None:
    """Verifies table metadata naming conventions and column configurations."""
    assert Base.metadata.naming_convention == POSTGRES_NAMING_CONVENTION

    # Verify primary key and audit columns
    table = SampleModel.__table__
    assert "id" in table.columns
    assert "created_at" in table.columns
    assert "updated_at" in table.columns
    assert "price" in table.columns

    # Verify column defaults
    assert table.columns["id"].primary_key is True
    assert table.columns["created_at"].nullable is False
    assert table.columns["updated_at"].nullable is False


@pytest.mark.asyncio
async def test_session_lifecycle_commit_and_rollback() -> None:
    """Verifies that async session factory properly handles transactions and rollbacks."""
    factory = get_session_factory()

    # Successful transaction
    async with factory() as session:
        result = await session.execute(text("SELECT 42"))
        assert result.scalar() == 42
        await session.commit()

    # Explicit rollback transaction
    async with factory() as session:
        await session.execute(text("SELECT 100"))
        await session.rollback()
        # Session remains valid after rollback
        assert session.is_active
