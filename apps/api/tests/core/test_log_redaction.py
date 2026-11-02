"""Tests for sensitive parameter redaction and log sanitization."""

from app.core.logging import redact_sensitive_data


def test_redact_sensitive_dict_keys() -> None:
    """Verifies that dictionary keys containing password, secret, token, or otp are redacted."""
    payload = {
        "user_email": "admin@example.com",
        "password": "ClearTextPassword123!",
        "access_token": "eyJhbGciOi...",
        "license_key": "4829173620584197",
        "otp": "654321",
        "nested": {
            "api_key": "secret-api-key-value",
            "safe_metadata": "lab_registration",
        },
    }

    sanitized = redact_sensitive_data(payload)

    assert sanitized["user_email"] == "admin@example.com"
    assert sanitized["password"] == "[REDACTED]"
    assert sanitized["access_token"] == "[REDACTED]"
    assert sanitized["license_key"] == "[REDACTED]"
    assert sanitized["otp"] == "[REDACTED]"
    assert sanitized["nested"]["api_key"] == "[REDACTED]"
    assert sanitized["nested"]["safe_metadata"] == "lab_registration"


def test_redact_16_digit_license_keys_in_text() -> None:
    """Verifies that 16-digit license keys in plain text logs are masked."""
    msg_spaced = "Issued license key 4829 1736 2058 4197 to lab"
    sanitized_spaced = redact_sensitive_data(msg_spaced)
    assert "4829" not in sanitized_spaced
    assert "[REDACTED_LICENSE_KEY]" in sanitized_spaced

    msg_compact = "Activation attempt with key 4829173620584197 failed"
    sanitized_compact = redact_sensitive_data(msg_compact)
    assert "4829173620584197" not in sanitized_compact
    assert "[REDACTED_LICENSE_KEY]" in sanitized_compact


def test_redact_bearer_tokens_in_text() -> None:
    """Verifies Bearer authorization tokens in log strings are masked."""
    log_line = "Headers: Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
    sanitized = redact_sensitive_data(log_line)
    assert "eyJhbGci" not in sanitized
    assert "Bearer [REDACTED_TOKEN]" in sanitized


def test_redact_otp_in_text() -> None:
    """Verifies OTP strings in log messages are masked."""
    log_line = "Dispatching notification email with otp: 987654 to customer"
    sanitized = redact_sensitive_data(log_line)
    assert "987654" not in sanitized
    assert "[REDACTED_OTP]" in sanitized
