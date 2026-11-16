"""Add personal_message and metadata columns to user_invitations.

Revision ID: 0005_invitation_details
Revises: 0004_section_access_rules
Create Date: 2026-11-16 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005_invitation_details"
down_revision: str | None = "0004_section_access_rules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_invitations",
        sa.Column(
            "personal_message",
            sa.Text(),
            nullable=True,
            comment="Optional personal welcome note from inviting administrator",
        ),
    )
    op.add_column(
        "user_invitations",
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=True,
            comment="Additional invitation metadata, e.g. designated section IDs, custom roles",
        ),
    )


def downgrade() -> None:
    op.drop_column("user_invitations", "metadata")
    op.drop_column("user_invitations", "personal_message")
