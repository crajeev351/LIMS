"""Alembic Migration Environment Configuration.

Security & Architectural Requirements:
1. Migrations MUST run under the dedicated MIGRATION/ADMIN role (lims_migrator)
   which owns schema objects and possesses DDL privileges.
2. The application role (lims_app) MUST NEVER be used to run migrations.
3. Database connection string is loaded directly from Pydantic application settings.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

import app.modules  # noqa: F401  # Registers all declarative models on Base.metadata
from app.core.config import get_settings
from app.infrastructure.db.base import Base

# Alembic Config object
config = context.config

# Interpret the config file for Python logging if present
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Model metadata for autogenerate support
target_metadata = Base.metadata

# Inject migration role database URL from validated application settings
settings = get_settings()
migration_db_url = settings.migration_database_sync_url.get_secret_value()
config.set_main_option("sqlalchemy.url", migration_db_url)


def run_migrations_offline() -> None:
    """Runs migrations in 'offline' mode without an active database engine."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Runs migrations in 'online' mode using the administrative migration role."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = migration_db_url

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
