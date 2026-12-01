"""L8.6 Report Template Configuration Schema & Category Seeds.

Extends report_templates with:
- category, parent_template_id (template inheritance), paper_size, orientation
- watermark_config, mandatory_statements, body_template_html, styles_css, placeholder_schema
- status, is_default

Creates report_template_categories master table with RLS and seeds starter categories
from data/seeds/module8_report_template_config.json.

Revision ID: 0017_report_template_config
Revises: 0016_reports_schema
Create Date: 2026-12-01 10:55:00.000000
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0017_report_template_config"
down_revision: str | None = "0016_reports_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create report_template_categories master table
    op.create_table(
        "report_template_categories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "required_placeholders",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "optional_placeholders",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "default_mandatory_statements",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "sample_preview_data",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "display_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        ),
    )

    op.create_index(
        "uq_report_template_categories_system_code",
        "report_template_categories",
        ["code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_index(
        "uq_report_template_categories_tenant_code",
        "report_template_categories",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )

    # 2. Enable RLS on report_template_categories
    op.execute("ALTER TABLE report_template_categories ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY report_template_categories_select ON report_template_categories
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
        CREATE POLICY report_template_categories_modify ON report_template_categories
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

    # 3. Extend report_templates table for L8.6 configuration, inheritance, and preview
    op.add_column(
        "report_templates",
        sa.Column(
            "category",
            sa.String(100),
            nullable=False,
            server_default=sa.text("'TEST_REPORT'"),
        ),
    )
    op.add_column(
        "report_templates",
        sa.Column(
            "parent_template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "report_templates",
        sa.Column(
            "paper_size",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'A4'"),
        ),
    )
    op.add_column(
        "report_templates",
        sa.Column(
            "orientation",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PORTRAIT'"),
        ),
    )
    op.add_column(
        "report_templates",
        sa.Column("watermark_config", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "report_templates",
        sa.Column("mandatory_statements", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "report_templates",
        sa.Column("body_template_html", sa.Text(), nullable=True),
    )
    op.add_column(
        "report_templates",
        sa.Column("styles_css", sa.Text(), nullable=True),
    )
    op.add_column(
        "report_templates",
        sa.Column("placeholder_schema", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "report_templates",
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
    )
    op.add_column(
        "report_templates",
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.create_index("ix_report_templates_category", "report_templates", ["category"])
    op.create_index("ix_report_templates_parent", "report_templates", ["parent_template_id"])
    op.create_index("ix_report_templates_status", "report_templates", ["status"])

    # 4. Seed starter categories from data/seeds/module8_report_template_config.json
    seeds_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"
    config_file = seeds_dir / "module8_report_template_config.json"
    if config_file.exists():
        with open(config_file, encoding="utf-8") as f:
            config_data = json.load(f)
        categories = config_data.get("categories", [])
        insert_stmt = sa.text(
            """
            INSERT INTO report_template_categories (
                id, tenant_id, code, display_name, description,
                required_placeholders, optional_placeholders,
                default_mandatory_statements, sample_preview_data,
                display_order, is_active, created_at, updated_at
            ) VALUES (
                gen_random_uuid(), NULL, :code, :display_name, :description,
                CAST(:required_placeholders AS jsonb),
                CAST(:optional_placeholders AS jsonb),
                CAST(:default_mandatory_statements AS jsonb),
                CAST(:sample_preview_data AS jsonb),
                :display_order, :is_active,
                TIMEZONE('utc', CURRENT_TIMESTAMP),
                TIMEZONE('utc', CURRENT_TIMESTAMP)
            )
            ON CONFLICT (code) WHERE tenant_id IS NULL DO UPDATE SET
                display_name = EXCLUDED.display_name,
                description = EXCLUDED.description,
                required_placeholders = EXCLUDED.required_placeholders,
                optional_placeholders = EXCLUDED.optional_placeholders,
                default_mandatory_statements = EXCLUDED.default_mandatory_statements,
                sample_preview_data = EXCLUDED.sample_preview_data,
                display_order = EXCLUDED.display_order,
                is_active = EXCLUDED.is_active,
                updated_at = TIMEZONE('utc', CURRENT_TIMESTAMP);
            """
        )
        for cat in categories:
            op.get_bind().execute(
                insert_stmt,
                {
                    "code": cat["code"],
                    "display_name": cat["display_name"],
                    "description": cat.get("description"),
                    "required_placeholders": json.dumps(cat.get("required_placeholders", [])),
                    "optional_placeholders": json.dumps(cat.get("optional_placeholders", [])),
                    "default_mandatory_statements": json.dumps(
                        cat.get("default_mandatory_statements", [])
                    ),
                    "sample_preview_data": json.dumps(cat.get("sample_preview_data", {})),
                    "display_order": cat.get("display_order", 0),
                    "is_active": cat.get("is_active", True),
                },
            )


def downgrade() -> None:
    op.drop_index("ix_report_templates_status", table_name="report_templates")
    op.drop_index("ix_report_templates_parent", table_name="report_templates")
    op.drop_index("ix_report_templates_category", table_name="report_templates")

    op.drop_column("report_templates", "is_default")
    op.drop_column("report_templates", "status")
    op.drop_column("report_templates", "placeholder_schema")
    op.drop_column("report_templates", "styles_css")
    op.drop_column("report_templates", "body_template_html")
    op.drop_column("report_templates", "mandatory_statements")
    op.drop_column("report_templates", "watermark_config")
    op.drop_column("report_templates", "orientation")
    op.drop_column("report_templates", "paper_size")
    op.drop_column("report_templates", "parent_template_id")
    op.drop_column("report_templates", "category")

    op.execute(
        "DROP POLICY IF EXISTS report_template_categories_modify ON report_template_categories;"
    )
    op.execute(
        "DROP POLICY IF EXISTS report_template_categories_select ON report_template_categories;"
    )
    op.execute("ALTER TABLE report_template_categories DISABLE ROW LEVEL SECURITY;")

    op.drop_index(
        "uq_report_template_categories_tenant_code", table_name="report_template_categories"
    )
    op.drop_index(
        "uq_report_template_categories_system_code", table_name="report_template_categories"
    )
    op.drop_table("report_template_categories")
