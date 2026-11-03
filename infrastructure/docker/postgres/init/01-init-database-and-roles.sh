#!/bin/bash
set -e

# ==============================================================================
# Imperium LIMS — PostgreSQL Multi-Tenant Database & Role Initialization
#
# Creates:
# 1. Required extensions (uuid-ossp, pgcrypto).
# 2. Least-privilege APPLICATION role (lims_app):
#    - DML only (SELECT, INSERT, UPDATE, DELETE).
#    - Explicitly NO DDL (cannot CREATE, ALTER, or DROP tables).
#    - NOBYPASSRLS: PostgreSQL Row-Level Security cannot be bypassed.
#    - NOSUPERUSER: Cannot escalate privileges.
# 3. MIGRATION/ADMIN role (lims_migrator):
#    - Schema owner (runs Alembic migrations, creates/alters tables).
#    - NOSUPERUSER.
# ==============================================================================

APP_DB="${POSTGRES_DB:-lims_db}"
ADMIN_USER="${POSTGRES_ADMIN_USER:-${POSTGRES_USER:-postgres}}"
APP_USER="${POSTGRES_APP_USER:-lims_app}"
APP_PASSWORD="${POSTGRES_APP_PASSWORD:-local_dev_app_password_placeholder}"
MIGRATOR_USER="${POSTGRES_MIGRATOR_USER:-lims_migrator}"
MIGRATOR_PASSWORD="${POSTGRES_MIGRATOR_PASSWORD:-local_dev_migrator_password_placeholder}"

echo ">> [Postgres Init] Initializing database '${APP_DB}' with dedicated roles..."

psql -v ON_ERROR_STOP=1 --username "${ADMIN_USER}" --dbname "${APP_DB}" <<-EOSQL
    -- 1. Enable Required Extensions
    CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
    CREATE EXTENSION IF NOT EXISTS "pgcrypto";

    -- 2. Create Migration / Admin Role (Schema Owner, runs Alembic migrations)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${MIGRATOR_USER}') THEN
            CREATE ROLE "${MIGRATOR_USER}" WITH LOGIN PASSWORD '${MIGRATOR_PASSWORD}'
                NOSUPERUSER INHERIT NOCREATEDB NOCREATEROLE NOREPLICATION;
        ELSE
            ALTER ROLE "${MIGRATOR_USER}" WITH PASSWORD '${MIGRATOR_PASSWORD}';
        END IF;
    END
    \$\$;

    -- Grant database ownership / schema management privileges to migration role
    GRANT ALL PRIVILEGES ON DATABASE "${APP_DB}" TO "${MIGRATOR_USER}";
    GRANT ALL ON SCHEMA public TO "${MIGRATOR_USER}";
    ALTER SCHEMA public OWNER TO "${MIGRATOR_USER}";

    -- 3. Create Least-Privilege Application Role (DML only, NO DDL, NOBYPASSRLS)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${APP_USER}') THEN
            CREATE ROLE "${APP_USER}" WITH LOGIN PASSWORD '${APP_PASSWORD}'
                NOSUPERUSER INHERIT NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
        ELSE
            ALTER ROLE "${APP_USER}" WITH PASSWORD '${APP_PASSWORD}' NOBYPASSRLS;
        END IF;
    END
    \$\$;

    -- Grant connectivity and schema usage to the application role
    GRANT CONNECT ON DATABASE "${APP_DB}" TO "${APP_USER}";
    GRANT USAGE ON SCHEMA public TO "${APP_USER}";

    -- Security Invariant: Explicitly deny DDL (table creation) to application role
    REVOKE CREATE ON SCHEMA public FROM "${APP_USER}";
    REVOKE CREATE ON DATABASE "${APP_DB}" FROM "${APP_USER}";

    -- Ensure migrator owns existing objects in public schema
    GRANT ALL ON ALL TABLES IN SCHEMA public TO "${MIGRATOR_USER}";
    GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO "${MIGRATOR_USER}";
    ALTER TABLE IF EXISTS alembic_version OWNER TO "${MIGRATOR_USER}";

    -- Configure default privileges: Any table/sequence created by MIGRATOR automatically grants DML to APP
    ALTER DEFAULT PRIVILEGES FOR ROLE "${MIGRATOR_USER}" IN SCHEMA public
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "${APP_USER}";
    ALTER DEFAULT PRIVILEGES FOR ROLE "${MIGRATOR_USER}" IN SCHEMA public
        GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO "${APP_USER}";
    ALTER DEFAULT PRIVILEGES FOR ROLE "${MIGRATOR_USER}" IN SCHEMA public
        GRANT EXECUTE ON FUNCTIONS TO "${APP_USER}";

    -- Grant DML on any existing tables/sequences
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "${APP_USER}";
    GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO "${APP_USER}";
EOSQL

echo ">> [Postgres Init] Dedicated roles and default privileges configured successfully."
