"""L8.10 Report Archival, Retention & Controlled Revision Schema.

Extends:
- test_reports: archive_status, archived_at, archived_by_user_id, archive_reason,
  retention_policy_code, retention_until_date, sample_retention_expiry_date
- test_report_versions: revision_number_label, is_superseded,
  superseded_by_version_id, superseded_at, is_archived, archived_at

Revision ID: 0021_report_archival_versioning
Revises: 0020_report_release_workflow
Create Date: 2026-12-01 13:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0021_report_archival_versioning"
down_revision: str | None = "0020_report_release_workflow"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend test_reports with archival and retention fields
    op.add_column(
        "test_reports",
        sa.Column(
            "archive_status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'ACTIVE'"),
        ),
    )
    op.add_column(
        "test_reports",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column(
            "archived_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_reports",
        sa.Column("archive_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column(
            "retention_policy_code",
            sa.String(50),
            nullable=False,
            server_default=sa.text("'ISO_17025_DEFAULT'"),
        ),
    )
    op.add_column(
        "test_reports",
        sa.Column("retention_until_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column("sample_retention_expiry_date", sa.Date(), nullable=True),
    )
    op.create_index("ix_test_reports_archive_status", "test_reports", ["archive_status"])
    op.create_index("ix_test_reports_retention_until", "test_reports", ["retention_until_date"])

    # 2. Extend test_report_versions with revision lineage and archival flags
    op.add_column(
        "test_report_versions",
        sa.Column("revision_number_label", sa.String(120), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column(
            "is_superseded",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "test_report_versions",
        sa.Column(
            "superseded_by_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_report_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column(
            "is_archived",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("test_report_versions", "archived_at")
    op.drop_column("test_report_versions", "is_archived")
    op.drop_column("test_report_versions", "superseded_at")
    op.drop_column("test_report_versions", "superseded_by_version_id")
    op.drop_column("test_report_versions", "is_superseded")
    op.drop_column("test_report_versions", "revision_number_label")

    op.drop_index("ix_test_reports_retention_until", table_name="test_reports")
    op.drop_index("ix_test_reports_archive_status", table_name="test_reports")
    op.drop_column("test_reports", "sample_retention_expiry_date")
    op.drop_column("test_reports", "retention_until_date")
    op.drop_column("test_reports", "retention_policy_code")
    op.drop_column("test_reports", "archive_reason")
    op.drop_column("test_reports", "archived_by_user_id")
    op.drop_column("test_reports", "archived_at")
    op.drop_column("test_reports", "archive_status")
