"""Central application configuration management using Pydantic Settings.

Enforces strict typing, environment segregation, secret masking, production invariants,
and zero-downtime secret rotation support (JWT key IDs and HMAC pepper versions).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_API_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _API_ROOT.parent.parent

EnvironmentType = Literal["development", "staging", "production"]


class Settings(BaseSettings):
    """Immutable application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), str(_API_ROOT / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # =========================================================================
    # 1. Runtime Environment & Server
    # =========================================================================
    environment: EnvironmentType = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=False, alias="DEBUG")
    app_name: str = Field(default="Imperium LIMS", alias="APP_NAME")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    api_port: int = Field(default=8001, alias="API_PORT")

    # Domain & Edge Routing
    domain: str = Field(default="imperiumofficial.in", alias="DOMAIN")
    api_domain: str = Field(default="api.imperiumofficial.in", alias="API_DOMAIN")
    app_domain: str = Field(default="app.imperiumofficial.in", alias="APP_DOMAIN")
    super_admin_portal_url: str = Field(
        default="http://localhost:3000/super-admin", alias="SUPER_ADMIN_PORTAL_URL"
    )
    lab_portal_url: str = Field(default="http://localhost:3000", alias="LAB_PORTAL_URL")
    activation_portal_url: str = Field(
        default="http://localhost:3000/lab/activate", alias="ACTIVATION_PORTAL_URL"
    )

    # =========================================================================
    # 2. CORS Security
    # =========================================================================
    cors_origins: list[str] = Field(
        default=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ],
        alias="CORS_ORIGINS",
    )

    # =========================================================================
    # 3. PostgreSQL Database & Connection Pooling
    # =========================================================================
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5433, alias="POSTGRES_PORT")
    postgres_db: str = Field(default="lims_db", alias="POSTGRES_DB")

    # Least-Privilege Application Role (DML only, NO DDL, NOBYPASSRLS)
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

    # Schema Migration / Admin Role (DDL, Schema Owner, NOSUPERUSER)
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

    # Async (FastAPI) and Sync (Alembic) Database URLs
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

    # Connection Pool Settings
    db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, alias="DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=30, alias="DB_POOL_TIMEOUT")
    db_pool_recycle: int = Field(default=1800, alias="DB_POOL_RECYCLE")
    db_pool_pre_ping: bool = Field(default=True, alias="DB_POOL_PRE_PING")

    # =========================================================================
    # 4. Redis & Celery Task Queue
    # =========================================================================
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
    celery_task_always_eager: bool = Field(
        default=False,
        alias="CELERY_TASK_ALWAYS_EAGER",
        description="Run Celery tasks synchronously in-process (eager mode) without worker daemon.",
    )
    redis_rate_limit_db: int = Field(default=3, alias="REDIS_RATE_LIMIT_DB")
    redis_rate_limit_url: SecretStr = Field(
        default=SecretStr("redis://:local_dev_redis_password_placeholder@localhost:6380/3"),
        alias="REDIS_RATE_LIMIT_URL",
    )

    # =========================================================================
    # 5. S3 / MinIO Object Storage & Security
    # =========================================================================
    s3_endpoint_url: str = Field(default="http://localhost:9000", alias="S3_ENDPOINT_URL")
    s3_access_key_id: str = Field(default="minioadmin", alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: SecretStr = Field(
        default=SecretStr("minioadmin"), alias="S3_SECRET_ACCESS_KEY"
    )
    s3_bucket_name: str = Field(default="lims-documents", alias="S3_BUCKET_NAME")
    s3_region_name: str = Field(default="us-east-1", alias="S3_REGION_NAME")
    s3_use_ssl: bool = Field(default=False, alias="S3_USE_SSL")
    s3_presigned_url_expire_seconds: int = Field(
        default=900, alias="S3_PRESIGNED_URL_EXPIRE_SECONDS"
    )
    s3_max_file_size_bytes: int = Field(default=25 * 1024 * 1024, alias="S3_MAX_FILE_SIZE_BYTES")
    clamav_host: str = Field(default="clamav", alias="CLAMAV_HOST")
    clamav_port: int = Field(default=3310, alias="CLAMAV_PORT")
    clamav_enabled: bool = Field(default=False, alias="CLAMAV_ENABLED")

    # =========================================================================
    # 6. Cryptography, JWT & Secret Key Rotation
    # =========================================================================
    jwt_active_kid: str = Field(default="k1", alias="JWT_ACTIVE_KID")
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("local_jwt_secret_minimum_32_characters_long_placeholder_12345"),
        alias="JWT_SECRET_KEY",
    )
    jwt_keys: dict[str, SecretStr] = Field(default_factory=dict, alias="JWT_KEYS")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(default=15, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(default=7, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    # Argon2id password hashing parameters
    argon2_time_cost: int = Field(default=3, alias="ARGON2_TIME_COST")
    argon2_memory_cost: int = Field(default=65536, alias="ARGON2_MEMORY_COST")
    argon2_parallelism: int = Field(default=4, alias="ARGON2_PARALLELISM")
    argon2_hash_len: int = Field(default=32, alias="ARGON2_HASH_LEN")
    argon2_salt_len: int = Field(default=16, alias="ARGON2_SALT_LEN")

    # OTP Challenge Parameters
    otp_ttl_minutes: int = Field(default=10, alias="OTP_TTL_MINUTES")
    otp_max_attempts: int = Field(default=5, alias="OTP_MAX_ATTEMPTS")

    # TOTP MFA & Data Encryption Key (AES-256-GCM)
    totp_encryption_key: SecretStr = Field(
        default=SecretStr("local_totp_encryption_key_min_32_chars_placeholder_12345"),
        alias="TOTP_ENCRYPTION_KEY",
    )

    # =========================================================================
    # 7. License Key HMAC Pepper & Rotation Keyring
    # =========================================================================
    pepper_primary_version: str = Field(default="v1", alias="PEPPER_PRIMARY_VERSION")
    license_key_pepper: SecretStr = Field(
        default=SecretStr("local_pepper_secret_minimum_32_characters_long_placeholder_12345"),
        alias="LICENSE_KEY_PEPPER",
    )
    pepper_keyring: dict[str, SecretStr] = Field(default_factory=dict, alias="PEPPER_KEYRING")
    show_raw_license_key_on_issuance: bool = Field(
        default=False, alias="SHOW_RAW_LICENSE_KEY_ON_ISSUANCE"
    )

    # =========================================================================
    # 8. Email & Notifications (Gmail SMTP Relay)
    # =========================================================================
    smtp_host: str = Field(default="smtp.gmail.com", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="imperiumofficialtest@gmail.com", alias="SMTP_USER")
    smtp_password: SecretStr = Field(default=SecretStr("veayisivqntmqujv"), alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="imperiumofficialtest@gmail.com", alias="SMTP_FROM_EMAIL")
    smtp_from_name: str = Field(default="Imperium LIMS Support", alias="SMTP_FROM_NAME")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    smtp_use_ssl: bool = Field(default=False, alias="SMTP_USE_SSL")

    # =========================================================================
    # 9. WhatsApp Business API Placeholders
    # =========================================================================
    whatsapp_api_url: str = Field(
        default="https://graph.facebook.com/v19.0", alias="WHATSAPP_API_URL"
    )
    whatsapp_access_token: SecretStr = Field(default=SecretStr(""), alias="WHATSAPP_ACCESS_TOKEN")
    whatsapp_phone_number_id: str = Field(default="", alias="WHATSAPP_PHONE_NUMBER_ID")
    whatsapp_business_account_id: str = Field(default="", alias="WHATSAPP_BUSINESS_ACCOUNT_ID")
    whatsapp_webhook_verify_token: SecretStr = Field(
        default=SecretStr(""), alias="WHATSAPP_WEBHOOK_VERIFY_TOKEN"
    )

    # =========================================================================
    # 10. AI Provider Placeholders (Gemini / Claude / OpenAI)
    # =========================================================================
    ai_provider: str = Field(default="gemini", alias="AI_PROVIDER")
    ai_api_key: SecretStr = Field(default=SecretStr(""), alias="AI_API_KEY")
    ai_model_name: str = Field(default="gemini-1.5-pro", alias="AI_MODEL_NAME")
    ai_max_tokens: int = Field(default=4096, alias="AI_MAX_TOKENS")
    ai_temperature: float = Field(default=0.2, alias="AI_TEMPERATURE")

    # =========================================================================
    # 11. Monitoring & Telemetry (Sentry)
    # =========================================================================
    sentry_dsn: SecretStr = Field(default=SecretStr(""), alias="SENTRY_DSN")
    sentry_environment: str = Field(default="development", alias="SENTRY_ENVIRONMENT")
    sentry_traces_sample_rate: float = Field(default=0.0, alias="SENTRY_TRACES_SAMPLE_RATE")

    # =========================================================================
    # Validators & Lifecycle Hooks
    # =========================================================================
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
    def populate_keyrings(self) -> "Settings":
        """Ensures keyrings are populated with primary keys when not explicitly configured."""
        # 1. Populate JWT keyring
        if not self.jwt_keys:
            self.jwt_keys[self.jwt_active_kid] = self.jwt_secret_key
        elif self.jwt_active_kid not in self.jwt_keys:
            self.jwt_keys[self.jwt_active_kid] = self.jwt_secret_key

        # 2. Populate HMAC Pepper keyring
        if not self.pepper_keyring:
            self.pepper_keyring[self.pepper_primary_version] = self.license_key_pepper
        elif self.pepper_primary_version not in self.pepper_keyring:
            self.pepper_keyring[self.pepper_primary_version] = self.license_key_pepper

        return self

    @model_validator(mode="after")
    def validate_production_invariants(self) -> "Settings":
        """Rejects insecure configurations, placeholder passwords, and debug flags in production."""
        if self.environment != "production":
            return self

        # 1. Debug flag check
        if self.debug:
            raise ValueError("Debug mode (DEBUG=true) is strictly forbidden in production.")

        # 2. CORS security checks
        for origin in self.cors_origins:
            norm = origin.strip().lower()
            if norm == "*":
                raise ValueError("Wildcard '*' CORS origin is strictly forbidden in production.")
            if norm.startswith("http://"):
                raise ValueError(
                    f"Insecure HTTP origin '{origin}' forbidden in production; HTTPS required."
                )
            if "localhost" in norm or "127.0.0.1" in norm:
                raise ValueError(
                    f"Localhost CORS origin '{origin}' is forbidden in production environment."
                )

        # 3. Prohibited weak / placeholder substrings
        insecure_patterns = (
            "placeholder",
            "changeme",
            "default",
            "local_dev",
            "password123",
            "admin123",
            "secret123",
        )

        secrets_to_check: list[tuple[str, SecretStr]] = [
            ("POSTGRES_APP_PASSWORD", self.postgres_app_password),
            ("POSTGRES_MIGRATOR_PASSWORD", self.postgres_migrator_password),
            ("POSTGRES_ADMIN_PASSWORD", self.postgres_admin_password),
            ("REDIS_PASSWORD", self.redis_password),
            ("JWT_SECRET_KEY", self.jwt_secret_key),
            ("LICENSE_KEY_PEPPER", self.license_key_pepper),
            ("S3_SECRET_ACCESS_KEY", self.s3_secret_access_key),
            ("TOTP_ENCRYPTION_KEY", self.totp_encryption_key),
        ]

        # Add all keyring entries
        for kid, secret in self.jwt_keys.items():
            secrets_to_check.append((f"JWT_KEYS['{kid}']", secret))
        for ver, secret in self.pepper_keyring.items():
            secrets_to_check.append((f"PEPPER_KEYRING['{ver}']", secret))

        for name, secret in secrets_to_check:
            val = secret.get_secret_value()
            if not val:
                raise ValueError(f"Required production secret '{name}' cannot be empty.")
            val_lower = val.lower()
            for pattern in insecure_patterns:
                if pattern in val_lower:
                    raise ValueError(
                        f"Insecure production secret in '{name}': contains obvious placeholder."
                    )

        # 4. Minimum length requirements
        if len(self.jwt_secret_key.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long in production.")

        for kid, secret in self.jwt_keys.items():
            if len(secret.get_secret_value()) < 32:
                raise ValueError(
                    f"JWT key '{kid}' must be at least 32 characters long in production."
                )

        if len(self.license_key_pepper.get_secret_value()) < 32:
            raise ValueError(
                "LICENSE_KEY_PEPPER must be at least 32 characters long in production."
            )

        if len(self.totp_encryption_key.get_secret_value()) < 32:
            raise ValueError(
                "TOTP_ENCRYPTION_KEY must be at least 32 characters long in production."
            )

        for ver, secret in self.pepper_keyring.items():
            if len(secret.get_secret_value()) < 32:
                raise ValueError(
                    f"Pepper key '{ver}' must be at least 32 characters long in production."
                )

        if len(self.postgres_app_password.get_secret_value()) < 12:
            raise ValueError(
                "POSTGRES_APP_PASSWORD must be at least 12 characters long in production."
            )

        if len(self.postgres_migrator_password.get_secret_value()) < 12:
            raise ValueError(
                "POSTGRES_MIGRATOR_PASSWORD must be at least 12 characters long in production."
            )

        if len(self.redis_password.get_secret_value()) < 12:
            raise ValueError("REDIS_PASSWORD must be at least 12 characters long in production.")

        # 5. Infrastructure network topology checks
        if self.postgres_host.lower() in ("localhost", "127.0.0.1"):
            raise ValueError(
                "POSTGRES_HOST cannot be localhost/127.0.0.1; dedicated database host required."
            )

        if self.redis_host.lower() in ("localhost", "127.0.0.1"):
            raise ValueError(
                "REDIS_HOST cannot be localhost/127.0.0.1; dedicated Redis host required."
            )

        # 6. S3 SSL requirement
        if not self.s3_use_ssl:
            raise ValueError("S3_USE_SSL must be true in production.")

        return self

    # =========================================================================
    # Rotation Keyring Helpers
    # =========================================================================
    def get_jwt_secret(self, kid: str) -> SecretStr | None:
        """Retrieves a JWT signing secret by key ID from the configured keyring."""
        return self.jwt_keys.get(kid)

    def get_pepper(self, version: str) -> SecretStr | None:
        """Retrieves an HMAC pepper by version string from the configured keyring."""
        return self.pepper_keyring.get(version)

    # =========================================================================
    # Properties
    # =========================================================================
    @property
    def is_production(self) -> bool:
        """Helper to check if currently executing in production."""
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        """OpenAPI docs enabled in development and staging, disabled in production."""
        return self.environment != "production"


def assert_staging_production_isolation(
    staging_settings: Settings, prod_settings: Settings
) -> None:
    """Verifies that staging and production do not share identical secrets."""
    secret_pairs = [
        ("JWT_SECRET_KEY", staging_settings.jwt_secret_key, prod_settings.jwt_secret_key),
        (
            "LICENSE_KEY_PEPPER",
            staging_settings.license_key_pepper,
            prod_settings.license_key_pepper,
        ),
        (
            "POSTGRES_APP_PASSWORD",
            staging_settings.postgres_app_password,
            prod_settings.postgres_app_password,
        ),
        (
            "POSTGRES_MIGRATOR_PASSWORD",
            staging_settings.postgres_migrator_password,
            prod_settings.postgres_migrator_password,
        ),
        ("REDIS_PASSWORD", staging_settings.redis_password, prod_settings.redis_password),
        (
            "TOTP_ENCRYPTION_KEY",
            staging_settings.totp_encryption_key,
            prod_settings.totp_encryption_key,
        ),
    ]

    for name, s_sec, p_sec in secret_pairs:
        if s_sec.get_secret_value() == p_sec.get_secret_value():
            raise ValueError(
                f"Security violation: Staging and Production share identical secret for '{name}'."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings dependency."""
    return Settings()
