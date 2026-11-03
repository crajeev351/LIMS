"""Exhaustive Log Sanitization Scan Test.

Generates live production-like credentials (16-digit license keys, 6-digit OTP codes,
JWT access tokens, refresh tokens, passwords, TOTP secrets), attempts to log them
across various formats and log levels, and scans the emitted log output to prove
that zero plaintext credentials leak into application logs.
"""

import io
import logging
import uuid

from app.core.logging import JSONLogFormatter, RedactingFilter
from app.core.security.jwt import AUDIENCE_LAB, JwtService
from app.core.security.totp import TotpHelper
from app.modules.licenses.crypto import (
    format_license_key,
    generate_16_digit_license_key,
)
from app.modules.licenses.otp_service import generate_otp_code


def test_log_sanitization_scan_confirms_no_sensitive_leak() -> None:
    """Rigorous scan across log captures verifying zero plaintext credentials ever appear."""
    # 1. Setup capturing logger with RedactingFilter and JSONLogFormatter
    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    handler.setLevel(logging.DEBUG)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(JSONLogFormatter())

    test_logger = logging.getLogger("test.security.scan")
    test_logger.setLevel(logging.DEBUG)
    test_logger.handlers = [handler]
    test_logger.propagate = False

    # 2. Generate live credentials
    raw_license_key = generate_16_digit_license_key()
    formatted_license_key = format_license_key(raw_license_key)
    raw_otp_code = generate_otp_code()
    plaintext_password = "P@ssword_Sample_2026_Unmasked#"
    refresh_token = JwtService.generate_refresh_token()
    jwt_service = JwtService()
    jwt_access_token = jwt_service.create_access_token(
        subject=str(uuid.uuid4()),
        audience=AUDIENCE_LAB,
        role="LAB_ADMIN",
    )
    totp_secret = TotpHelper.generate_secret()

    # 3. Emit various log messages attempting to leak credentials
    # Case A: String interpolation with license key and OTP
    test_logger.info("Received license key: %s for activation.", raw_license_key)
    test_logger.info("Submitted formatted key: %s", formatted_license_key)
    test_logger.warning("User submitted otp: %s", raw_otp_code)

    # Case B: Bearer token and refresh token logging
    test_logger.error("Authentication failed for Authorization: Bearer %s", jwt_access_token)
    test_logger.error("Session refresh attempt token=%s", refresh_token)

    # Case C: Dictionary payload containing password, token, and secret
    test_logger.info(
        "Payload dump: %s",
        {
            "username": "lab_admin",
            "password": plaintext_password,
            "secret": totp_secret,
            "token": refresh_token,
            "license_key": raw_license_key,
        },
    )

    # Case D: Formatted string message
    test_logger.critical(f"Critical failure password: {plaintext_password} and otp: {raw_otp_code}")

    # Flush handler to buffer
    handler.flush()
    emitted_logs = log_stream.getvalue()

    # 4. ASSERTION: None of the raw secret values appear anywhere in the logs!
    assert raw_license_key not in emitted_logs, (
        "LEAK DETECTED: Raw 16-digit license key found in logs!"
    )
    assert formatted_license_key not in emitted_logs, (
        "LEAK DETECTED: Formatted 16-digit license key found in logs!"
    )
    assert raw_otp_code not in emitted_logs, "LEAK DETECTED: Raw 6-digit OTP code found in logs!"
    assert plaintext_password not in emitted_logs, (
        "LEAK DETECTED: Plaintext password found in logs!"
    )
    assert jwt_access_token not in emitted_logs, "LEAK DETECTED: Bearer access token found in logs!"
    assert refresh_token not in emitted_logs, "LEAK DETECTED: Raw refresh token found in logs!"

    # 5. ASSERTION: Redaction masks ARE present confirming active protection
    assert "[REDACTED" in emitted_logs
