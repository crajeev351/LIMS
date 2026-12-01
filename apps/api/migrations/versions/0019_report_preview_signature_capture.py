"""L8.8 Report Preview & Digital Signature Capture Schema.

Extends report_signatures with:
- signature_method, captured_signature_base64
- document_hash_sha256, signature_digest
- signing_remarks, verification_status, verified_at

Revision ID: 0019_report_preview_sig
Revises: 0018_authorized_signatory_mgmt
Create Date: 2026-12-01 13:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019_report_preview_sig"
down_revision: str | None = "0018_authorized_signatory_mgmt"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "report_signatures",
        sa.Column(
            "signature_method",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'STORED_PROFILE'"),
        ),
    )
    op.add_column(
        "report_signatures",
        sa.Column("captured_signature_base64", sa.Text(), nullable=True),
    )
    op.add_column(
        "report_signatures",
        sa.Column("document_hash_sha256", sa.String(64), nullable=True),
    )
    op.add_column(
        "report_signatures",
        sa.Column("signature_digest", sa.String(64), nullable=True),
    )
    op.add_column(
        "report_signatures",
        sa.Column("signing_remarks", sa.Text(), nullable=True),
    )
    op.add_column(
        "report_signatures",
        sa.Column(
            "verification_status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'VERIFIED'"),
        ),
    )
    op.add_column(
        "report_signatures",
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("report_signatures", "verified_at")
    op.drop_column("report_signatures", "verification_status")
    op.drop_column("report_signatures", "signing_remarks")
    op.drop_column("report_signatures", "signature_digest")
    op.drop_column("report_signatures", "document_hash_sha256")
    op.drop_column("report_signatures", "captured_signature_base64")
    op.drop_column("report_signatures", "signature_method")
