"""Add remarks column and make formula_version_id nullable in formula_approvals.

The FormulaApproval model includes a remarks column for review notes,
verification findings, or rejection justification, and supports TEST_REPORT
approvals where formula_version_id is null.

Revision ID: 0015_add_remarks_to_formula_approvals
Revises: 0014_quality_verification_schema
Create Date: 2026-11-30 11:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0015_add_remarks_to_formula_approvals"
down_revision: str | None = "0014_quality_verification_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Make formula_version_id nullable in formula_approvals for TEST_REPORT entities
    op.alter_column(
        "formula_approvals",
        "formula_version_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )

    # 2. Add remarks column to formula_approvals if not exists
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'formula_approvals' AND column_name = 'remarks'
            ) THEN
                ALTER TABLE formula_approvals ADD COLUMN remarks TEXT;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # 1. Drop remarks column
    op.drop_column("formula_approvals", "remarks")

    # 2. Revert formula_version_id to not null
    op.alter_column(
        "formula_approvals",
        "formula_version_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
