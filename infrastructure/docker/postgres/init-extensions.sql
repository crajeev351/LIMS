-- Initialize PostgreSQL Extensions and Security Configuration
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Ensure lims_app role exists with NOBYPASSRLS for multi-tenant isolation
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'lims_app') THEN
        CREATE ROLE lims_app WITH LOGIN PASSWORD 'local_dev_postgres_password_placeholder' NOBYPASSRLS;
    END IF;
END
$$;

-- Grant schema privileges
GRANT USAGE, CREATE ON SCHEMA public TO lims_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO lims_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO lims_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO lims_app;
