"""L8.3 Quality Manager Verification Schema Extension.

Extension to formula_approvals table to support:
- entity_type discriminator (DATASHEET_APPROVAL, TEST_REPORT)
- datasheet_record_id foreign key for TEST_REPORT entity type
- tenant_id for RLS isolation

Enables Quality Manager verification workflow for datasheet approval before report generation.

Revision ID: 0014_quality_verification_schema
Revises: 0013_customer_portal_schema
Create Date: 2026-11-30 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0014_quality_verification_schema"
down_revision: str | None = "0013_customer_portal_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add tenant_id column to formula_approvals for RLS isolation
    op.add_column(
        "formula_approvals",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
            comment="Tenant ID for RLS isolation (NULL for platform-level approvals)",
        ),
    )

    # 2. Add entity_type column with default for formula_approvals
    op.add_column(
        "formula_approvals",
        sa.Column(
            "entity_type",
            sa.String(50),
            nullable=False,
            server_default=sa.text("'DATASHEET_APPROVAL'"),
            comment="Entity type for FormulaApproval record (DATASHEET_APPROVAL, TEST_REPORT)",
        ),
    )

    # 3. Add datasheet_record_id foreign key for TEST_REPORT entity type
    op.add_column(
        "formula_approvals",
        sa.Column(
            "datasheet_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasheet_records.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
            comment="Associated datasheet record ID (for TEST_REPORT entity type)",
        ),
    )

    # 4. Update existing records to have tenant_id = NULL (platform-level) and entity_type = 'DATASHEET_APPROVAL'
    # These are legacy technical review approvals created before L8.3

    # 5. Add new indexes for the extended columns
    op.create_index(
        "ix_formula_approvals_entity_type",
        "formula_approvals",
        ["entity_type"],
    )
    op.create_index(
        "ix_formula_approvals_datasheet",
        "formula_approvals",
        ["datasheet_record_id", "tenant_id"],
    )

    # 6. Enable Row-Level Security on formula_approvals
    op.execute("ALTER TABLE formula_approvals ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY formula_approvals_tenant_isolation ON formula_approvals
        FOR ALL
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR tenant_id IS NULL
            OR current_setting('app.is_super_admin', true) = 'true'
        )
        WITH CHECK (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR tenant_id IS NULL
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )


def downgrade() -> None:
    # 1. Drop RLS policy
    op.execute("DROP POLICY IF EXISTS formula_approvals_tenant_isolation ON formula_approvals;")

    # 2. Disable RLS (optional, keeps history)
    op.execute("ALTER TABLE formula_approvals DISABLE ROW LEVEL SECURITY;")

    # 3. Drop indexes
    op.drop_index("ix_formula_approvals_datasheet", table_name="formula_approvals")
    op.drop_index("ix_formula_approvals_entity_type", table_name="formula_approvals")

    # 4. Drop columns
    op.drop_column("formula_approvals", "datasheet_record_id")
    op.drop_column("formula_approvals", "entity_type")
    op.drop_column("formula_approvals", "tenant_id")
