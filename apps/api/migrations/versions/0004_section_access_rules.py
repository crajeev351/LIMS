"""Add access_rules column to laboratory_sections.

Revision ID: 0004_section_access_rules
Revises: 0003_module_2_schema
Create Date: 2026-11-16 11:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_section_access_rules"
down_revision: str | None = "0003_module_2_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "laboratory_sections",
        sa.Column(
            "access_rules",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=True,
            comment="Structured section access rules configuration",
        ),
    )


def downgrade() -> None:
    op.drop_column("laboratory_sections", "access_rules")
