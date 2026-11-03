"""Comprehensive unit and integration tests for environments, secret handling,
production invariant validation, secret rotation (JWT & HMAC Pepper), and zero-leak redaction.
"""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, assert_staging_production_isolation
from app.core.logging import RedactingFilter
from app.core.security import SecurityManager
from app.main import create_app


# =============================================================================
# Helper: Valid Secure Production Configuration Factory
# =============================================================================
def make_valid_production_kwargs() -> dict:
    """Returns a valid, secure set of production settings that satisfies all invariants."""
    return {
        "environment": "production",
        "debug": False,
        "cors_origins": [
            "https://app.imperiumofficial.in",
            "https://superadmin.imperiumofficial.in",
        ],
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
            "postgresql+asyncpg://lims_prod_migrator:Str0ng!Prod_Migrator_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
        ),
        "migration_database_sync_url": SecretStr(
            "postgresql+psycopg2://lims_prod_migrator:Str0ng!Prod_Migrator_P@ssword_2026_Secure#@prod-postgres.internal:5432/lims_prod_db"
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


# =============================================================================
# 1. Production Invariant Startup Tests
# =============================================================================
def test_production_accepts_valid_secure_config() -> None:
    """Verifies that a fully hardened production configuration passes all invariant checks."""
    kwargs = make_valid_production_kwargs()
    settings = Settings(**kwargs)
    assert settings.environment == "production"
    assert settings.debug is False
    assert settings.is_production is True
    assert settings.docs_enabled is False


def test_production_rejects_debug_true() -> None:
    """Verifies that production fails immediately if DEBUG=True."""
    kwargs = make_valid_production_kwargs()
    kwargs["debug"] = True
    with pytest.raises(ValueError, match="Debug mode .* strictly forbidden in production"):
        Settings(**kwargs)


def test_production_rejects_wildcard_cors() -> None:
    """Verifies that wildcard CORS is rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["cors_origins"] = ["*"]
    with pytest.raises(ValueError, match="Wildcard '\\*' CORS origin is strictly forbidden"):
        Settings(**kwargs)


def test_production_rejects_insecure_http_cors() -> None:
    """Verifies that plain HTTP CORS origins are rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["cors_origins"] = ["http://app.imperiumofficial.in"]
    with pytest.raises(ValueError, match="Insecure HTTP origin .* HTTPS required"):
        Settings(**kwargs)


def test_production_rejects_localhost_cors() -> None:
    """Verifies that localhost CORS origins are rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["cors_origins"] = ["https://localhost:3000"]
    with pytest.raises(ValueError, match="Localhost CORS origin .* forbidden in production"):
        Settings(**kwargs)


def test_production_rejects_placeholder_passwords() -> None:
    """Verifies that placeholder secrets trigger immediate rejection in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["postgres_app_password"] = SecretStr("local_dev_postgres_password_placeholder")
    with pytest.raises(ValueError, match="Insecure production secret in"):
        Settings(**kwargs)


def test_production_rejects_short_jwt_secret() -> None:
    """Verifies that JWT keys shorter than 32 characters are rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["jwt_secret_key"] = SecretStr("short_secret_under_32_chars")
    kwargs["jwt_keys"] = {"prod_k1": SecretStr("short_secret_under_32_chars")}
    with pytest.raises(ValueError, match="must be at least 32 characters long in production"):
        Settings(**kwargs)


def test_production_rejects_short_pepper() -> None:
    """Verifies that HMAC peppers shorter than 32 characters are rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["license_key_pepper"] = SecretStr("short_pepper_under_32_chars")
    kwargs["pepper_keyring"] = {"prod_v1": SecretStr("short_pepper_under_32_chars")}
    with pytest.raises(ValueError, match="must be at least 32 characters long in production"):
        Settings(**kwargs)


def test_production_rejects_short_db_password() -> None:
    """Verifies that database passwords shorter than 12 characters are rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["postgres_app_password"] = SecretStr("short123")
    with pytest.raises(ValueError, match="must be at least 12 characters long in production"):
        Settings(**kwargs)


def test_production_rejects_localhost_postgres_host() -> None:
    """Verifies that postgres_host='localhost' is rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["postgres_host"] = "localhost"
    with pytest.raises(ValueError, match="POSTGRES_HOST cannot be localhost/127.0.0.1"):
        Settings(**kwargs)


def test_production_rejects_localhost_redis_host() -> None:
    """Verifies that redis_host='127.0.0.1' is rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["redis_host"] = "127.0.0.1"
    with pytest.raises(ValueError, match="REDIS_HOST cannot be localhost/127.0.0.1"):
        Settings(**kwargs)


def test_production_rejects_s3_without_ssl() -> None:
    """Verifies that S3_USE_SSL=False is rejected in production."""
    kwargs = make_valid_production_kwargs()
    kwargs["s3_use_ssl"] = False
    with pytest.raises(ValueError, match="S3_USE_SSL must be true in production"):
        Settings(**kwargs)


# =============================================================================
# 2. Staging vs Production Isolation Tests
# =============================================================================
def test_staging_and_production_isolation_passes() -> None:
    """Verifies that distinct staging and production settings pass isolation check."""
    prod_kwargs = make_valid_production_kwargs()
    prod_settings = Settings(**prod_kwargs)

    staging_settings = Settings(
        environment="staging",
        debug=False,
        cors_origins=["https://staging-app.imperiumofficial.in"],
        jwt_secret_key=SecretStr("staging_jwt_secret_32_chars_long_isolated_token_key#"),
        license_key_pepper=SecretStr("staging_pepper_secret_32_chars_long_isolated_key#"),
        postgres_app_password=SecretStr("staging_db_pass_16_chars#"),
        postgres_migrator_password=SecretStr("staging_mig_pass_16_chars#"),
        redis_password=SecretStr("staging_redis_pass_16_chars#"),
    )

    # Should execute cleanly without error
    assert_staging_production_isolation(staging_settings, prod_settings)


def test_staging_and_production_isolation_rejects_shared_secrets() -> None:
    """Verifies that identical secrets between staging and production trigger critical violation."""
    prod_kwargs = make_valid_production_kwargs()
    prod_settings = Settings(**prod_kwargs)

    # Staging improperly reusing production JWT secret
    staging_settings = Settings(
        environment="staging",
        debug=False,
        cors_origins=["https://staging-app.imperiumofficial.in"],
        jwt_secret_key=prod_settings.jwt_secret_key,  # Shared credential
        license_key_pepper=SecretStr("staging_pepper_distinct_key_32_chars#"),
        postgres_app_password=SecretStr("staging_db_distinct_16_chars#"),
        postgres_migrator_password=SecretStr("staging_mig_distinct_16_chars#"),
        redis_password=SecretStr("staging_redis_distinct_16_chars#"),
    )

    with pytest.raises(
        ValueError, match="Security violation: Staging and Production share identical secret"
    ):
        assert_staging_production_isolation(staging_settings, prod_settings)


# =============================================================================
# 3. Secret Rotation Tests (JWT kid & License HMAC Pepper)
# =============================================================================
def test_jwt_key_rotation_lifecycle() -> None:
    """Verifies zero-downtime JWT key rotation: old key verifies while new key signs."""
    secret_k1 = SecretStr("initial_signing_key_k1_minimum_32_chars_1234567890")
    secret_k2 = SecretStr("promoted_signing_key_k2_minimum_32_chars_1234567890")

    # Step 1: System active on key 'k1'
    settings_phase1 = Settings(
        environment="development",
        jwt_active_kid="k1",
        jwt_secret_key=secret_k1,
        jwt_keys={"k1": secret_k1},
    )
    sec_mgr_1 = SecurityManager(settings=settings_phase1)

    # Issue token with k1
    token_k1 = sec_mgr_1.create_access_token(
        subject="user_123",
        additional_claims={"role": "technician"},
        expires_delta=timedelta(minutes=30),
    )
    payload1 = sec_mgr_1.decode_access_token(token_k1)
    assert payload1["sub"] == "user_123"
    assert payload1["role"] == "technician"

    # Step 2: Key rotation - promote 'k2' as active signer while retaining 'k1' in keyring
    settings_phase2 = Settings(
        environment="development",
        jwt_active_kid="k2",
        jwt_secret_key=secret_k2,
        jwt_keys={"k1": secret_k1, "k2": secret_k2},
    )
    sec_mgr_2 = SecurityManager(settings=settings_phase2)

    # Issue new token signed with k2
    token_k2 = sec_mgr_2.create_access_token(
        subject="user_456",
        additional_claims={"role": "admin"},
        expires_delta=timedelta(minutes=30),
    )

    # Old token signed with k1 MUST still decode and verify cleanly!
    payload_old = sec_mgr_2.decode_access_token(token_k1)
    assert payload_old["sub"] == "user_123"

    # New token signed with k2 decodes cleanly
    payload_new = sec_mgr_2.decode_access_token(token_k2)
    assert payload_new["sub"] == "user_456"

    # Step 3: Decommission k1 - tokens with retired kid are rejected
    settings_phase3 = Settings(
        environment="development",
        jwt_active_kid="k2",
        jwt_secret_key=secret_k2,
        jwt_keys={"k2": secret_k2},  # k1 removed
    )
    sec_mgr_3 = SecurityManager(settings=settings_phase3)

    with pytest.raises(ValueError, match="untrusted or retired key ID: 'k1'"):
        sec_mgr_3.decode_access_token(token_k1)


def test_license_pepper_rotation_lifecycle() -> None:
    """Verifies HMAC pepper rotation: historical v1 licenses verify while new licenses use v2."""
    pepper_v1 = SecretStr("historical_license_pepper_v1_min_32_characters_12345")
    pepper_v2 = SecretStr("promoted_license_pepper_v2_min_32_characters_12345")

    # Step 1: System active on pepper 'v1'
    settings_phase1 = Settings(
        environment="development",
        pepper_primary_version="v1",
        license_key_pepper=pepper_v1,
        pepper_keyring={"v1": pepper_v1},
    )
    sec_mgr_1 = SecurityManager(settings=settings_phase1)

    license_data = "TENANT_ACME_LAB:EXP_2030-12-31:TIER_ENTERPRISE"
    sig_v1 = sec_mgr_1.sign_license_payload(license_data)
    assert sig_v1.startswith("v1$")
    assert sec_mgr_1.verify_license_signature(license_data, sig_v1) is True

    # Step 2: Pepper rotation - promote 'v2' as primary while retaining 'v1' in keyring
    settings_phase2 = Settings(
        environment="development",
        pepper_primary_version="v2",
        license_key_pepper=pepper_v2,
        pepper_keyring={"v1": pepper_v1, "v2": pepper_v2},
    )
    sec_mgr_2 = SecurityManager(settings=settings_phase2)

    # Old v1 license signature MUST still verify cleanly!
    assert sec_mgr_2.verify_license_signature(license_data, sig_v1) is True

    # New license is signed with v2
    new_license_data = "TENANT_BETA_LAB:EXP_2031-01-01:TIER_PRO"
    sig_v2 = sec_mgr_2.sign_license_payload(new_license_data)
    assert sig_v2.startswith("v2$")
    assert sec_mgr_2.verify_license_signature(new_license_data, sig_v2) is True

    # Tampered license data fails
    assert sec_mgr_2.verify_license_signature("TAMPERED_DATA", sig_v1) is False

    # Signature with unknown version fails
    assert sec_mgr_2.verify_license_signature(license_data, "v99$invalid_digest") is False


# =============================================================================
# 4. Secret Masking & Redaction Tests
# =============================================================================
def test_settings_secret_masking() -> None:
    """Verifies that secrets are masked in str, repr, model_dump, and JSON output."""
    secret_val = "super_secret_value_minimum_32_characters_long_12345"
    settings = Settings(
        environment="development",
        jwt_secret_key=SecretStr(secret_val),
    )

    # str() and repr() on SecretStr must mask
    assert str(settings.jwt_secret_key) == "**********"
    assert secret_val not in str(settings)
    assert secret_val not in repr(settings)

    # model_dump_json() must contain masked representation
    json_repr = settings.model_dump_json()
    assert secret_val not in json_repr
    assert "**********" in json_repr


def test_logging_redaction_filter() -> None:
    """Verifies that RedactingFilter and redact_sensitive_data scrub credentials from logs."""
    from app.core.logging import redact_sensitive_data

    # Redaction on dict payloads
    payload = {
        "user": "test_user",
        "password": "ClearTextPassword123!",
        "authorization": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.dummy.sig",
        "license_key": "1234-5678-9012-3456",
        "otp": "otp: 654321",
    }
    cleaned = redact_sensitive_data(payload)
    assert cleaned["user"] == "test_user"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["license_key"] == "[REDACTED]"

    # Filter on logging.LogRecord
    redactor = RedactingFilter()
    import logging

    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg="User login with password=SecretPassword123 and otp: 123456",
        args=(),
        exc_info=None,
    )
    redactor.filter(record)
    assert "SecretPassword123" not in record.msg
    assert "[REDACTED_OTP]" in record.msg


def test_health_endpoints_do_not_leak_secrets() -> None:
    """Verifies that health check responses never leak database connection strings or secrets."""
    app = create_app()
    with TestClient(app) as client:
        # 1. /health/live
        r_live = client.get("/health/live")
        assert r_live.status_code == 200
        assert r_live.json() == {"status": "alive"}

        # 2. /health/ready
        r_ready = client.get("/health/ready")
        assert r_ready.status_code in (200, 503)
        body_ready = json.dumps(r_ready.json())
        assert "password" not in body_ready.lower()
        assert "postgres://" not in body_ready
        assert "redis://" not in body_ready

        # 3. /api/v1/health
        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 200
        body_health = json.dumps(r_health.json())
        assert "password" not in body_health.lower()
        assert "postgres" not in body_health.lower()
        assert "redis" not in body_health.lower()


def test_openapi_schema_does_not_leak_secrets() -> None:
    """Verifies that OpenAPI documentation does not disclose internal credentials or database URLs."""
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        schema_text = json.dumps(response.json())

        # No database connection strings or secret placeholders in OpenAPI specification
        assert "postgresql+asyncpg" not in schema_text
        assert "local_dev_postgres_password" not in schema_text
        assert "local_dev_redis_password" not in schema_text
        assert "local_jwt_secret" not in schema_text
