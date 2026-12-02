"""Module 9 Part L9.5 — Section-Scoped Partial Unique Indexes on Numbering Sequences.

Revision ID: 0025_module9_numbering_section
Revises: 0024_module9_billing_schema
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_module9_numbering_section"
down_revision: str | None = "0024_module9_billing_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("uq_numbering_sequences_tenant_entity", table_name="numbering_sequences")
    op.create_index(
        "uq_numbering_sequences_tenant_entity_default",
        "numbering_sequences",
        ["tenant_id", "entity_type"],
        unique=True,
        postgresql_where=sa.text("section_id IS NULL"),
    )
    op.create_index(
        "uq_numbering_sequences_tenant_entity_section",
        "numbering_sequences",
        ["tenant_id", "entity_type", "section_id"],
        unique=True,
        postgresql_where=sa.text("section_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_numbering_sequences_tenant_entity_section", table_name="numbering_sequences")
    op.drop_index("uq_numbering_sequences_tenant_entity_default", table_name="numbering_sequences")
    op.create_index(
        "uq_numbering_sequences_tenant_entity",
        "numbering_sequences",
        ["tenant_id", "entity_type"],
        unique=True,
    )
