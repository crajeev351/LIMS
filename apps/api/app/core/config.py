"""Central application configuration management using Pydantic Settings.

Enforces strict typing, environment segregation, secret masking, and production invariants.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvironmentType = Literal["development", "staging", "production"]


class Settings(BaseSettings):
    """Immutable application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Runtime Environment ---
    environment: EnvironmentType = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=False, alias="DEBUG")
    app_name: str = Field(default="Imperium LIMS", alias="APP_NAME")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    api_port: int = Field(default=8001, alias="API_PORT")

    # --- CORS Security ---
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        alias="CORS_ORIGINS",
    )

    # --- PostgreSQL Configuration ---
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5433, alias="POSTGRES_PORT")
    postgres_db: str = Field(default="lims_db", alias="POSTGRES_DB")
    postgres_app_user: str = Field(default="lims_app", alias="POSTGRES_APP_USER")
    postgres_app_password: SecretStr = Field(
        default=SecretStr("local_dev_postgres_password_placeholder"),
        alias="POSTGRES_APP_PASSWORD",
    )
    postgres_user: str = Field(default="lims_app", alias="POSTGRES_USER")
    postgres_password: SecretStr = Field(
        default=SecretStr("local_dev_postgres_password_placeholder"),
        alias="POSTGRES_PASSWORD",
    )
    postgres_migrator_user: str = Field(default="lims_migrator", alias="POSTGRES_MIGRATOR_USER")
    postgres_migrator_password: SecretStr = Field(
        default=SecretStr("local_dev_migrator_password_placeholder"),
        alias="POSTGRES_MIGRATOR_PASSWORD",
    )
    postgres_admin_user: str = Field(default="postgres", alias="POSTGRES_ADMIN_USER")
    postgres_admin_password: SecretStr = Field(
        default=SecretStr("local_dev_admin_password_placeholder"),
        alias="POSTGRES_ADMIN_PASSWORD",
    )
    database_url: SecretStr = Field(
        default=SecretStr(
            "postgresql+asyncpg://lims_app:local_dev_postgres_password_placeholder@localhost:5433/lims_db"
        ),
        alias="DATABASE_URL",
    )
    database_sync_url: SecretStr = Field(
        default=SecretStr(
            "postgresql+psycopg2://lims_app:local_dev_postgres_password_placeholder@localhost:5433/lims_db"
        ),
        alias="DATABASE_SYNC_URL",
    )
    migration_database_url: SecretStr = Field(
        default=SecretStr(
            "postgresql+asyncpg://lims_migrator:local_dev_migrator_password_placeholder@localhost:5433/lims_db"
        ),
        alias="MIGRATION_DATABASE_URL",
    )
    migration_database_sync_url: SecretStr = Field(
        default=SecretStr(
            "postgresql+psycopg2://lims_migrator:local_dev_migrator_password_placeholder@localhost:5433/lims_db"
        ),
        alias="MIGRATION_DATABASE_SYNC_URL",
    )

    # --- Connection Pool Configuration ---
    db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, alias="DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=30, alias="DB_POOL_TIMEOUT")
    db_pool_recycle: int = Field(default=1800, alias="DB_POOL_RECYCLE")
    db_pool_pre_ping: bool = Field(default=True, alias="DB_POOL_PRE_PING")

    # --- Redis Configuration ---
    redis_host: str = Field(default="localhost", alias="REDIS_HOST")
    redis_port: int = Field(default=6380, alias="REDIS_PORT")
    redis_password: SecretStr = Field(
        default=SecretStr("local_dev_redis_password_placeholder"),
        alias="REDIS_PASSWORD",
    )
    redis_db: int = Field(default=0, alias="REDIS_DB")
    redis_url: SecretStr = Field(
        default=SecretStr("redis://:local_dev_redis_password_placeholder@localhost:6380/0"),
        alias="REDIS_URL",
    )
    celery_broker_url: SecretStr = Field(
        default=SecretStr("redis://:local_dev_redis_password_placeholder@localhost:6380/1"),
        alias="CELERY_BROKER_URL",
    )
    celery_result_backend: SecretStr = Field(
        default=SecretStr("redis://:local_dev_redis_password_placeholder@localhost:6380/2"),
        alias="CELERY_RESULT_BACKEND",
    )
    redis_rate_limit_db: int = Field(default=3, alias="REDIS_RATE_LIMIT_DB")
    redis_rate_limit_url: SecretStr = Field(
        default=SecretStr("redis://:local_dev_redis_password_placeholder@localhost:6380/3"),
        alias="REDIS_RATE_LIMIT_URL",
    )

    # --- Cryptography & Authentication ---
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("local_jwt_secret_minimum_32_characters_long_placeholder_12345"),
        alias="JWT_SECRET_KEY",
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(default=15, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(default=7, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    # License Key HMAC Secret ("Pepper")
    license_key_pepper: SecretStr = Field(
        default=SecretStr("local_pepper_secret_minimum_32_characters_long_placeholder_12345"),
        alias="LICENSE_KEY_PEPPER",
    )
    pepper_primary_version: str = Field(default="v1", alias="PEPPER_PRIMARY_VERSION")

    # --- Object Storage (MinIO / S3) ---
    s3_endpoint_url: str = Field(default="http://localhost:9000", alias="S3_ENDPOINT_URL")
    s3_access_key_id: str = Field(default="minioadmin", alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: SecretStr = Field(
        default=SecretStr("minioadmin"), alias="S3_SECRET_ACCESS_KEY"
    )
    s3_bucket_name: str = Field(default="lims-documents", alias="S3_BUCKET_NAME")
    s3_region_name: str = Field(default="us-east-1", alias="S3_REGION_NAME")
    s3_use_ssl: bool = Field(default=False, alias="S3_USE_SSL")

    # --- Email & Notifications ---
    smtp_host: str = Field(default="localhost", alias="SMTP_HOST")
    smtp_port: int = Field(default=1025, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: SecretStr = Field(default=SecretStr(""), alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="no-reply@imperiumofficial.in", alias="SMTP_FROM_EMAIL")
    smtp_from_name: str = Field(default="Imperium Official Support", alias="SMTP_FROM_NAME")

    @field_validator("cors_origins", mode="after")
    @classmethod
    def validate_cors_origins(cls, v: list[str], info: ValidationInfo) -> list[str]:
        """Ensures that wildcard CORS is strictly prohibited in production."""
        env = info.data.get("environment")
        if env == "production":
            for origin in v:
                if origin.strip() == "*":
                    raise ValueError(
                        "Wildcard '*' CORS origin is strictly forbidden in production environment."
                    )
        return v

    @model_validator(mode="after")
    def validate_production_invariants(self) -> "Settings":
        """Ensures that debug mode is disabled in production."""
        if self.environment == "production" and self.debug:
            raise ValueError("Debug mode (DEBUG=true) is strictly forbidden in production.")
        return self

    @property
    def is_production(self) -> bool:
        """Helper to check if currently executing in production."""
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        """OpenAPI docs enabled in development and staging, disabled in production."""
        return self.environment != "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings dependency."""
    return Settings()
