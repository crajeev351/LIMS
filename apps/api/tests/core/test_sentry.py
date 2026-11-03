"""Unit tests for Sentry error telemetry integration in FastAPI."""

from unittest.mock import patch

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app, lifespan
from tests.core.test_environments_and_secrets import make_valid_production_kwargs


@pytest.mark.asyncio
async def test_sentry_disabled_when_dsn_empty() -> None:
    """When sentry_dsn is empty, sentry_sdk.init must not be invoked."""
    settings = Settings(
        environment="development",
        sentry_dsn=SecretStr(""),
    )
    app = create_app(settings=settings)
    app.state.settings = settings

    with patch("sentry_sdk.init") as mock_init:
        async with lifespan(app):
            pass
        mock_init.assert_not_called()


@pytest.mark.asyncio
async def test_sentry_initialized_when_dsn_configured() -> None:
    """When sentry_dsn is provided, sentry_sdk.init must be invoked with send_default_pii=False."""
    dummy_dsn = "https://public@sentry.example.com/12345"
    kwargs = make_valid_production_kwargs()
    kwargs["sentry_dsn"] = SecretStr(dummy_dsn)
    kwargs["sentry_environment"] = "production-prod"
    kwargs["sentry_traces_sample_rate"] = 0.25

    settings = Settings(**kwargs)
    app = create_app(settings=settings)
    app.state.settings = settings

    with patch("sentry_sdk.init") as mock_init:
        async with lifespan(app):
            pass
        mock_init.assert_called_once()
        _, call_kwargs = mock_init.call_args
        assert call_kwargs["dsn"] == dummy_dsn
        assert call_kwargs["environment"] == "production-prod"
        assert call_kwargs["traces_sample_rate"] == 0.25
        assert call_kwargs["send_default_pii"] is False
