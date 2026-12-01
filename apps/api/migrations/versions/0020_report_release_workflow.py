"""L8.9 Report Final Approval & Release Workflow Schema and Seeds.

Extends:
- test_reports: submitted_for_signatory_at, submitted_for_release_at,
  rejected_by_user_id, rejected_at, rejection_reason,
  withdrawn_by_user_id, withdrawn_at, withdrawal_reason
- test_report_versions: release_remarks, release_checklist_json,
  rejected_by_user_id, rejected_at, rejection_reason_code, rejection_reason

Seeds platform starter TEST_REPORT workflow states (workflow_state_definitions)
and REPORT_REJECTION reason catalogue entries (reason_catalogue) from
data/seeds/module8_release_workflow_config.json.

Revision ID: 0020_report_release_workflow
Revises: 0019_report_preview_sig
Create Date: 2026-12-01 13:25:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0020_report_release_workflow"
down_revision: str | None = "0019_report_preview_sig"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend test_reports table
    op.add_column(
        "test_reports",
        sa.Column("submitted_for_signatory_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column("submitted_for_release_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column(
            "rejected_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_reports",
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column(
            "withdrawn_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_reports",
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_reports",
        sa.Column("withdrawal_reason", sa.Text(), nullable=True),
    )

    # 2. Extend test_report_versions table
    op.add_column(
        "test_report_versions",
        sa.Column("release_remarks", sa.Text(), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("release_checklist_json", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column(
            "rejected_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("rejection_reason_code", sa.String(100), nullable=True),
    )
    op.add_column(
        "test_report_versions",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
    )

    # 3. Seed TEST_REPORT workflow states & REPORT_REJECTION reasons idempotently
    seeds_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"
    cfg_file = seeds_dir / "module8_release_workflow_config.json"
    if cfg_file.exists():
        with open(cfg_file, encoding="utf-8") as f:
            cfg = json.load(f)

        state_stmt = sa.text(
            """
            INSERT INTO workflow_state_definitions (
                id, tenant_id, workflow_code, state_code, display_name, display_order,
                color_code, is_terminal, locks_editing, counts_as_overdue,
                counts_as_completed, allows_handover, allows_scheduling,
                created_at, updated_at
            )
            SELECT
                gen_random_uuid(), NULL, :workflow_code, :state_code, :display_name, :display_order,
                :color_code, :is_terminal, :locks_editing, :counts_as_overdue,
                :counts_as_completed, false, false,
                TIMEZONE('utc', CURRENT_TIMESTAMP), TIMEZONE('utc', CURRENT_TIMESTAMP)
            WHERE NOT EXISTS (
                SELECT 1 FROM workflow_state_definitions
                WHERE tenant_id IS NULL
                  AND workflow_code = :workflow_code
                  AND state_code = :state_code
            );
            """
        )
        for st in cfg.get("workflow_states", []):
            op.get_bind().execute(
                state_stmt,
                {
                    "workflow_code": st["workflow_code"],
                    "state_code": st["state_code"],
                    "display_name": st["display_name"],
                    "display_order": st.get("display_order", 0),
                    "color_code": st.get("color_code", "slate"),
                    "is_terminal": st.get("is_terminal", False),
                    "locks_editing": st.get("locks_editing", False),
                    "counts_as_overdue": st.get("counts_as_overdue", False),
                    "counts_as_completed": st.get("counts_as_completed", False),
                },
            )

        reason_stmt = sa.text(
            """
            INSERT INTO reason_catalogue (
                id, tenant_id, category, code, title, description,
                requires_explanation, is_active, created_at, updated_at
            )
            SELECT
                gen_random_uuid(), NULL, :category, :code, :title, :description,
                :requires_explanation, true,
                TIMEZONE('utc', CURRENT_TIMESTAMP), TIMEZONE('utc', CURRENT_TIMESTAMP)
            WHERE NOT EXISTS (
                SELECT 1 FROM reason_catalogue
                WHERE tenant_id IS NULL
                  AND category = :category
                  AND code = :code
            );
            """
        )
        for rsn in cfg.get("rejection_reasons", []):
            op.get_bind().execute(
                reason_stmt,
                {
                    "category": rsn["category"],
                    "code": rsn["code"],
                    "title": rsn["title"],
                    "description": rsn.get("description"),
                    "requires_explanation": rsn.get("requires_explanation", True),
                },
            )


def downgrade() -> None:
    op.drop_column("test_report_versions", "rejection_reason")
    op.drop_column("test_report_versions", "rejection_reason_code")
    op.drop_column("test_report_versions", "rejected_at")
    op.drop_column("test_report_versions", "rejected_by_user_id")
    op.drop_column("test_report_versions", "release_checklist_json")
    op.drop_column("test_report_versions", "release_remarks")

    op.drop_column("test_reports", "withdrawal_reason")
    op.drop_column("test_reports", "withdrawn_at")
    op.drop_column("test_reports", "withdrawn_by_user_id")
    op.drop_column("test_reports", "rejection_reason")
    op.drop_column("test_reports", "rejected_at")
    op.drop_column("test_reports", "rejected_by_user_id")
    op.drop_column("test_reports", "submitted_for_release_at")
    op.drop_column("test_reports", "submitted_for_signatory_at")
