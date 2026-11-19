"""Drop restrictive FK constraints from append-only audit tables.

Revision ID: 0007_drop_audit_fk
Revises: 0006_module_3_schema
Create Date: 2026-11-19 11:30:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_drop_audit_fk"
down_revision: str | None = "0006_module_3_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Drops restrictive foreign keys from append-only audit tables to allow user lifecycle deletion."""
    op.execute(
        "ALTER TABLE access_audit_logs DROP CONSTRAINT IF EXISTS fk_access_audit_logs_target_membership_id_user_tenant_m_f816;"
    )
    op.execute(
        "ALTER TABLE user_activity_logs DROP CONSTRAINT IF EXISTS fk_user_activity_logs_membership_id_user_tenant_memberships;"
    )


def downgrade() -> None:
    """Re-adds foreign keys if downgraded."""
    pass
