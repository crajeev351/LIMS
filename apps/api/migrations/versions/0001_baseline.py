"""Baseline migration establishing initial database schema state.

Revision ID: 0001_baseline
Revises: None
Create Date: 2026-11-02 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Applies baseline database infrastructure extensions."""
    # Ensure standard extensions exist for UUID generation and cryptographic utilities
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')


def downgrade() -> None:
    """Reverts baseline migration."""
    # Extensions are not dropped on downgrade to avoid breaking dependent objects
    pass
