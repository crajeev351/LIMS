"""Module 5 Part 5.7 Label Formats Master Table and Starter Seeds.

Revision ID: 0010_label_formats_master
Revises: 0009_module_5_schema
Create Date: 2026-11-19 23:00:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0010_label_formats_master"
down_revision: str | None = "0009_module_5_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create label_formats_master Table
    op.create_table(
        "label_formats_master",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(150), nullable=False),
        sa.Column("width_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("height_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("unit", sa.String(10), server_default=sa.text("'mm'"), nullable=False),
        sa.Column(
            "orientation", sa.String(20), server_default=sa.text("'LANDSCAPE'"), nullable=False
        ),
        sa.Column(
            "template_type", sa.String(50), server_default=sa.text("'ROLL_THERMAL'"), nullable=False
        ),
        sa.Column("labels_per_sheet", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_label_formats_tenant_code",
        "label_formats_master",
        ["tenant_id", "code"],
        unique=True,
    )

    # 2. Enable PostgreSQL Row-Level Security
    op.execute("ALTER TABLE label_formats_master ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY label_formats_master_and_tenant_select ON label_formats_master
        FOR SELECT
        USING (
            tenant_id IS NULL
            OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )
    op.execute(
        """
        CREATE POLICY label_formats_master_and_tenant_modify ON label_formats_master
        FOR ALL
        USING (
            (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
            OR current_setting('app.is_super_admin', true) = 'true'
        )
        WITH CHECK (
            (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
            OR current_setting('app.is_super_admin', true) = 'true'
        );
        """
    )

    # 3. Load Starter Seeds
    seeds_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"
    formats_file = seeds_dir / "label_formats.json"
    if formats_file.exists():
        with open(formats_file, encoding="utf-8") as f:
            formats = json.load(f)
            insert_stmt = sa.text(
                """
                INSERT INTO label_formats_master (
                    id, tenant_id, code, display_name, width_mm, height_mm,
                    unit, orientation, template_type, labels_per_sheet, description, is_active,
                    created_at, updated_at
                ) VALUES (
                    gen_random_uuid(), NULL, :code, :display_name,
                    :width_mm, :height_mm, :unit,
                    :orientation, :template_type, :labels_per_sheet,
                    :description, :is_active,
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                ) ON CONFLICT DO NOTHING;
                """
            )
            for item in formats:
                op.get_bind().execute(
                    insert_stmt,
                    {
                        "code": item["code"],
                        "display_name": item["display_name"],
                        "width_mm": item["width_mm"],
                        "height_mm": item["height_mm"],
                        "unit": item["unit"],
                        "orientation": item["orientation"],
                        "template_type": item["template_type"],
                        "labels_per_sheet": item["labels_per_sheet"],
                        "description": item.get("description", ""),
                        "is_active": item.get("is_active", True),
                    },
                )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS label_formats_master_and_tenant_modify ON label_formats_master;"
    )
    op.execute(
        "DROP POLICY IF EXISTS label_formats_master_and_tenant_select ON label_formats_master;"
    )
    op.drop_table("label_formats_master")
