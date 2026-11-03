"""Pytest shared test fixtures and lifecycle hooks."""

import asyncio

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.infrastructure.db.engine import close_engine
from app.infrastructure.redis.client import close_redis_clients


def get_valid_production_settings(**overrides: object) -> Settings:
    """Helper factory returning a secure Settings instance satisfying all production invariants."""
    base_kwargs: dict[str, object] = {
        "environment": "production",
        "debug": False,
        "cors_origins": ["https://app.imperiumofficial.in"],
        "postgres_host": "prod-postgres.internal",
        "postgres_port": 5432,
        "postgres_db": "lims_prod_db",
        "postgres_app_user": "lims_prod_app",
        "postgres_app_password": SecretStr("Str0ng!Prod_App_P@ssword_2026_Secure#"),
        "postgres_migrator_user": "lims_prod_migrator",
        "postgres_migrator_password": SecretStr("Str0ng!Prod_Migrator_P@ssword_2026_Secure#"),
        "postgres_admin_user": "postgres_admin",
        "postgres_admin_password": SecretStr("Str0ng!Prod_Admin_P@ssword_2026_Secure#"),
        "database_url": SecretStr(
            "postgresql+asyncpg://lims_prod_app:Str0ng!Prod_App_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
        ),
        "database_sync_url": SecretStr(
            "postgresql+psycopg2://lims_prod_app:Str0ng!Prod_App_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
        ),
        "migration_database_url": SecretStr(
            "postgresql+asyncpg://lims_migrator:Str0ng!Prod_Migrator_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
        ),
        "migration_database_sync_url": SecretStr(
            "postgresql+psycopg2://lims_migrator:Str0ng!Prod_Migrator_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
        ),
        "redis_host": "prod-redis.internal",
        "redis_port": 6379,
        "redis_password": SecretStr("Str0ng!Prod_Redis_Auth_T0ken_2026_Secure#"),
        "redis_url": SecretStr(
            "redis://:Str0ng!Prod_Redis_Auth_T0ken_2026_Secure#@prod-redis.internal:6379/0"
        ),
        "celery_broker_url": SecretStr(
            "redis://:Str0ng!Prod_Redis_Auth_T0ken_2026_Secure#@prod-redis.internal:6379/1"
        ),
        "celery_result_backend": SecretStr(
            "redis://:Str0ng!Prod_Redis_Auth_T0ken_2026_Secure#@prod-redis.internal:6379/2"
        ),
        "redis_rate_limit_url": SecretStr(
            "redis://:Str0ng!Prod_Redis_Auth_T0ken_2026_Secure#@prod-redis.internal:6379/3"
        ),
        "s3_endpoint_url": "https://s3.ap-south-1.amazonaws.com",
        "s3_access_key_id": "AKIA_PROD_ACCESS_KEY_SAMPLE",
        "s3_secret_access_key": SecretStr("Str0ng!Prod_S3_Secret_Access_K3y_2026_Secure#"),
        "s3_use_ssl": True,
        "jwt_active_kid": "prod_k1",
        "jwt_secret_key": SecretStr(
            "e7c65d914d3b8f2a1e0c9b8a7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c9d8e"
        ),
        "jwt_keys": {
            "prod_k1": SecretStr("e7c65d914d3b8f2a1e0c9b8a7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c9d8e")
        },
        "pepper_primary_version": "prod_v1",
        "license_key_pepper": SecretStr(
            "f9e8d7c6b5a4938271605f4e3d2c1b0a9f8e7d6c5b4a39281706f5e4d3c2b1a0"
        ),
        "pepper_keyring": {
            "prod_v1": SecretStr("f9e8d7c6b5a4938271605f4e3d2c1b0a9f8e7d6c5b4a39281706f5e4d3c2b1a0")
        },
        "totp_encryption_key": SecretStr("Str0ng!Prod_Totp_Encryption_K3y_2026_Secure#"),
    }
    base_kwargs.update(overrides)
    return Settings(**base_kwargs)


@pytest.fixture(autouse=True)
def reset_database_engine():
    """Ensures database engine and connection pools are properly disposed per test."""
    yield
    from app.infrastructure.db import engine as db_engine_mod
    from app.infrastructure.redis import client as redis_client_mod

    if db_engine_mod._engine is not None or redis_client_mod._clients or redis_client_mod._pools:

        async def _cleanup() -> None:
            await close_engine()
            await close_redis_clients()

        try:
            asyncio.run(_cleanup())
        except Exception:  # noqa: S110
            pass
