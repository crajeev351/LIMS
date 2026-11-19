"""Module 4 Schema Extensions: Configuration Audit, Formula Approvals, Calculation Records, Equipment Links, and Void Numbers.

Revision ID: 0008_module_4_schema_extensions
Revises: 0007_drop_audit_fk
Create Date: 2026-11-19 13:15:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_module_4_schema_extensions"
down_revision: str | None = "0007_drop_audit_fk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Configuration Audit Logs (Append-Only)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS configuration_audit_logs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            entity_type VARCHAR(100) NOT NULL,
            entity_id UUID NOT NULL,
            action VARCHAR(50) NOT NULL,
            changed_by_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            before_state JSONB NULL,
            after_state JSONB NULL,
            change_reason TEXT NULL,
            ip_address VARCHAR(50) NULL,
            user_agent VARCHAR(255) NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX IF NOT EXISTS ix_config_audit_tenant_time ON configuration_audit_logs(tenant_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS ix_config_audit_entity ON configuration_audit_logs(entity_type, entity_id);
        """
    )

    # Append-only trigger for configuration_audit_logs
    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_prevent_config_audit_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Table configuration_audit_logs is append-only: UPDATE and DELETE are strictly forbidden.';
        END;
        $$ LANGUAGE plpgsql;

        DROP TRIGGER IF EXISTS trg_config_audit_append_only ON configuration_audit_logs;
        CREATE TRIGGER trg_config_audit_append_only
        BEFORE UPDATE OR DELETE ON configuration_audit_logs
        FOR EACH ROW EXECUTE FUNCTION trg_prevent_config_audit_mutation();
        """
    )

    # 2. Formula Approvals Table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS formula_approvals (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            formula_version_id UUID NOT NULL REFERENCES formula_versions(id) ON DELETE RESTRICT,
            stage VARCHAR(50) NOT NULL,
            action_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
            action_timestamp TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            comments TEXT NULL,
            test_run_results JSONB NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX IF NOT EXISTS ix_formula_approvals_version ON formula_approvals(formula_version_id, action_timestamp DESC);
        """
    )

    # 3. Calculation Records Table (Immutable execution ledger)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS calculation_records (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            formula_version_id UUID NOT NULL REFERENCES formula_versions(id) ON DELETE RESTRICT,
            test_id UUID NULL,
            sample_id UUID NULL,
            inputs JSONB NOT NULL,
            outputs JSONB NOT NULL,
            calculated_by_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            calculated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            rounding_places INTEGER NOT NULL DEFAULT 2,
            status VARCHAR(30) NOT NULL DEFAULT 'SUCCESS',
            error_message TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX IF NOT EXISTS ix_calc_records_tenant_time ON calculation_records(tenant_id, calculated_at DESC);
        CREATE INDEX IF NOT EXISTS ix_calc_records_formula ON calculation_records(formula_version_id);
        """
    )

    # 4. Equipment Test Links Table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS equipment_test_links (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            instrument_id UUID NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
            master_test_id UUID NOT NULL REFERENCES master_tests(id) ON DELETE RESTRICT,
            is_mandatory BOOLEAN NOT NULL DEFAULT true,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_equipment_test_links_tenant_inst_test UNIQUE (tenant_id, instrument_id, master_test_id)
        );
        CREATE INDEX IF NOT EXISTS ix_equipment_test_links_tenant ON equipment_test_links(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_equipment_test_links_test ON equipment_test_links(master_test_id);
        """
    )

    # 5. Global Configuration Versions Table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS global_configuration_versions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            release_tag VARCHAR(50) NOT NULL UNIQUE,
            version_number INTEGER NOT NULL UNIQUE,
            manifest JSONB NOT NULL,
            change_summary TEXT NOT NULL,
            published_by_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            published_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        );
        """
    )

    # 6. Voided Number Records Table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS voided_number_records (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            entity_type VARCHAR(50) NOT NULL,
            allocated_number VARCHAR(100) NOT NULL,
            voided_reason TEXT NOT NULL,
            voided_by_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            voided_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_voided_number_records_tenant_entity_num UNIQUE (tenant_id, entity_type, allocated_number)
        );
        CREATE INDEX IF NOT EXISTS ix_voided_number_tenant ON voided_number_records(tenant_id, entity_type);
        """
    )

    # 7. Add columns to master_tests
    op.execute(
        """
        ALTER TABLE master_tests
            ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1,
            ADD COLUMN IF NOT EXISTS datasheet_template_id UUID NULL REFERENCES datasheet_templates(id) ON DELETE RESTRICT,
            ADD COLUMN IF NOT EXISTS report_template_id UUID NULL REFERENCES report_templates(id) ON DELETE RESTRICT;
        """
    )

    # 8. Add columns to laboratory_operational_settings
    op.execute(
        """
        ALTER TABLE laboratory_operational_settings
            ADD COLUMN IF NOT EXISTS report_lab_name VARCHAR(255) NULL,
            ADD COLUMN IF NOT EXISTS report_address TEXT NULL,
            ADD COLUMN IF NOT EXISTS report_contact_email VARCHAR(255) NULL,
            ADD COLUMN IF NOT EXISTS report_contact_phone VARCHAR(50) NULL,
            ADD COLUMN IF NOT EXISTS equipment_restriction_mode VARCHAR(30) NOT NULL DEFAULT 'BLOCK',
            ADD COLUMN IF NOT EXISTS allow_custom_formula_overrides BOOLEAN NOT NULL DEFAULT false;
        """
    )

    # 9. Add section_id to numbering_sequences
    op.execute(
        """
        ALTER TABLE numbering_sequences
            ADD COLUMN IF NOT EXISTS section_id UUID NULL REFERENCES laboratory_sections(id) ON DELETE SET NULL;
        """
    )

    # 10. Immutability trigger for published formula_versions
    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_protect_published_formula_version()
        RETURNS trigger AS $$
        BEGIN
            IF OLD.is_locked = true AND (NEW.expression <> OLD.expression OR NEW.ast_representation <> OLD.ast_representation OR NEW.input_parameters <> OLD.input_parameters) THEN
                RAISE EXCEPTION 'Formula version % is published and locked. It is immutable and cannot be modified.', OLD.version_number;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        DROP TRIGGER IF EXISTS trg_formula_version_immutability ON formula_versions;
        CREATE TRIGGER trg_formula_version_immutability
        BEFORE UPDATE ON formula_versions
        FOR EACH ROW EXECUTE FUNCTION trg_protect_published_formula_version();
        """
    )

    # 11. Row-Level Security on new tenant-owned tables
    tenant_tables = [
        "calculation_records",
        "equipment_test_links",
        "voided_number_records",
    ]
    for tbl in tenant_tables:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {tbl}_tenant_isolation ON {tbl}
            FOR ALL
            USING (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            )
            WITH CHECK (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                OR current_setting('app.is_super_admin', true) = 'true'
            );
            """
        )

    # RLS on configuration_audit_logs: Platform super admin reads/modifies all, tenants read/modify their own
    op.execute("ALTER TABLE configuration_audit_logs ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY config_audit_all ON configuration_audit_logs
        FOR ALL
        USING (
            current_setting('app.is_super_admin', true) = 'true'
            OR (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
        )
        WITH CHECK (
            current_setting('app.is_super_admin', true) = 'true'
            OR (tenant_id IS NOT NULL AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_formula_version_immutability ON formula_versions;")
    op.execute("DROP FUNCTION IF EXISTS trg_protect_published_formula_version();")
    op.execute("DROP TRIGGER IF EXISTS trg_config_audit_append_only ON configuration_audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS trg_prevent_config_audit_mutation();")

    op.execute("DROP TABLE IF EXISTS voided_number_records CASCADE;")
    op.execute("DROP TABLE IF EXISTS global_configuration_versions CASCADE;")
    op.execute("DROP TABLE IF EXISTS equipment_test_links CASCADE;")
    op.execute("DROP TABLE IF EXISTS calculation_records CASCADE;")
    op.execute("DROP TABLE IF EXISTS formula_approvals CASCADE;")
    op.execute("DROP TABLE IF EXISTS configuration_audit_logs CASCADE;")

    op.execute("ALTER TABLE numbering_sequences DROP COLUMN IF EXISTS section_id;")
    op.execute(
        """
        ALTER TABLE laboratory_operational_settings
            DROP COLUMN IF EXISTS report_lab_name,
            DROP COLUMN IF EXISTS report_address,
            DROP COLUMN IF EXISTS report_contact_email,
            DROP COLUMN IF EXISTS report_contact_phone,
            DROP COLUMN IF EXISTS equipment_restriction_mode,
            DROP COLUMN IF EXISTS allow_custom_formula_overrides;
        """
    )
    op.execute(
        """
        ALTER TABLE master_tests
            DROP COLUMN IF EXISTS version,
            DROP COLUMN IF EXISTS datasheet_template_id,
            DROP COLUMN IF EXISTS report_template_id;
        """
    )
