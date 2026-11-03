"""Security and invariant verification tests for application settings."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from tests.conftest import get_valid_production_settings


def test_cors_wildcard_rejected_in_production() -> None:
    """Verifies that CORS origins containing '*' are strictly rejected in production."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            environment="production",
            debug=False,
            cors_origins=["*"],
        )
    assert "Wildcard '*' CORS origin is strictly forbidden" in str(exc_info.value)


def test_cors_wildcard_rejected_with_multiple_origins_in_production() -> None:
    """Verifies wildcard is rejected even when mixed with other valid URLs."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            environment="production",
            debug=False,
            cors_origins=["https://platform.imperiumofficial.in", "*"],
        )
    assert "Wildcard '*' CORS origin is strictly forbidden" in str(exc_info.value)


def test_debug_mode_forbidden_in_production() -> None:
    """Verifies that debug mode cannot be enabled in production."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            environment="production",
            debug=True,
        )
    assert "Debug mode (DEBUG=true) is strictly forbidden in production" in str(exc_info.value)


def test_secret_str_masking() -> None:
    """Verifies that SecretStr fields are masked in str and repr."""
    secret_val = "super_confidential_database_password_999"
    settings = Settings(
        environment="development",
        postgres_password=secret_val,
    )

    # Invariant: SecretStr repr or str must NOT show raw password
    assert secret_val not in str(settings.postgres_password)
    assert secret_val not in repr(settings.postgres_password)
    assert "**********" in str(settings.postgres_password) or "**********" in repr(
        settings.postgres_password
    )


def test_openapi_docs_disabled_in_production() -> None:
    """Verifies that /docs, /redoc, and /openapi.json are disabled in production."""
    prod_settings = get_valid_production_settings()
    app = create_app(prod_settings)
    client = TestClient(app)

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_openapi_docs_enabled_in_development() -> None:
    """Verifies that /docs is accessible in development."""
    dev_settings = Settings(environment="development", debug=True)
    app = create_app(dev_settings)
    client = TestClient(app)

    response = client.get("/docs")
    assert response.status_code == 200
