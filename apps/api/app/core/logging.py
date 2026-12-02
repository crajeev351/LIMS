"""Structured JSON logging and sensitive credential redaction engine.

Provides RFC 3339 UTC timestamps, correlation ID propagation via ContextVar,
and recursive pattern redaction for credentials, OTPs, license keys, and tokens.
"""

import contextvars
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

# Context variable preserving the active Request / Correlation ID across async tasks
REQUEST_ID_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="system")

# Sensitive patterns that must never appear in application logs
SENSITIVE_KEY_PATTERNS = [
    re.compile(r"password", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"token", re.IGNORECASE),
    re.compile(r"authorization", re.IGNORECASE),
    re.compile(r"license[_-]?key", re.IGNORECASE),
    re.compile(r"otp", re.IGNORECASE),
    re.compile(r"cookie", re.IGNORECASE),
    re.compile(r"api[_-]?key", re.IGNORECASE),
    re.compile(r"webhook[_-]?(secret|signature)", re.IGNORECASE),
    re.compile(r"gateway[_-]?secret", re.IGNORECASE),
    re.compile(r"cvv", re.IGNORECASE),
    re.compile(r"card[_-]?number", re.IGNORECASE),
]

# Sensitive value patterns (e.g. 16-digit numeric license keys:
# "1234 5678 9012 3456" or "1234567890123456")
LICENSE_KEY_REGEX = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b")
BEARER_TOKEN_REGEX = re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.\~\+\/=]+", re.IGNORECASE)
JWT_REGEX = re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")
OTP_REGEX = re.compile(r"\b(otp[:= ]+)[^\s,;&]+", re.IGNORECASE)
PASSWORD_REGEX = re.compile(r"(password[:= ]+)[^\s,;&]+", re.IGNORECASE)
TOKEN_ASSIGNMENT_REGEX = re.compile(r"(token[:= ]+)[^\s,;&]+", re.IGNORECASE)
SECRET_ASSIGNMENT_REGEX = re.compile(r"(secret[:= ]+)[^\s,;&]+", re.IGNORECASE)


def redact_sensitive_data(val: Any) -> Any:
    """Recursively traverses dictionaries, lists, and strings to redact sensitive information."""
    if isinstance(val, dict):
        sanitized: dict[str, Any] = {}
        for k, v in val.items():
            if any(pattern.search(str(k)) for pattern in SENSITIVE_KEY_PATTERNS):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = redact_sensitive_data(v)
        return sanitized
    elif isinstance(val, list | tuple):
        return [redact_sensitive_data(item) for item in val]
    elif isinstance(val, str):
        # Mask 16-digit license keys
        masked = LICENSE_KEY_REGEX.sub("[REDACTED_LICENSE_KEY]", val)
        # Mask Bearer tokens
        masked = BEARER_TOKEN_REGEX.sub(r"\1[REDACTED_TOKEN]", masked)
        # Mask any raw JWT string
        masked = JWT_REGEX.sub("[REDACTED_JWT]", masked)
        # Mask OTPs
        masked = OTP_REGEX.sub(r"\1[REDACTED_OTP]", masked)
        # Mask inline password assignments
        masked = PASSWORD_REGEX.sub(r"\1[REDACTED_PASSWORD]", masked)
        # Mask inline token assignments
        masked = TOKEN_ASSIGNMENT_REGEX.sub(r"\1[REDACTED_TOKEN]", masked)
        # Mask inline secret assignments
        masked = SECRET_ASSIGNMENT_REGEX.sub(r"\1[REDACTED_SECRET]", masked)
        return masked
    return val


class RedactingFilter(logging.Filter):
    """Logging filter that redacts sensitive credentials from log records before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_data(record.msg)
        elif isinstance(record.msg, dict):
            record.msg = redact_sensitive_data(record.msg)

        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_sensitive_data(record.args)
            elif isinstance(record.args, tuple | list):
                record.args = tuple(redact_sensitive_data(arg) for arg in record.args)
        return True


class JSONLogFormatter(logging.Formatter):
    """Formats log records into machine-readable structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": REQUEST_ID_CTX.get(),
        }

        # Include contextual attributes if present
        if hasattr(record, "http_method"):
            log_payload["http_method"] = record.http_method
        if hasattr(record, "http_path"):
            log_payload["http_path"] = record.http_path
        if hasattr(record, "status_code"):
            log_payload["status_code"] = record.status_code
        if hasattr(record, "duration_ms"):
            log_payload["duration_ms"] = record.duration_ms
        if hasattr(record, "client_ip"):
            log_payload["client_ip"] = record.client_ip

        if record.exc_info and record.exc_text:
            log_payload["exception"] = record.exc_text

        return json.dumps(log_payload, default=str)


def setup_logging(level: str = "INFO") -> None:
    """Configures structured JSON logging with redaction for the application root logger."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Clear existing handlers to avoid duplicates
    root_logger.handlers.clear()

    handler = logging.StreamHandler()
    handler.setFormatter(JSONLogFormatter())
    handler.addFilter(RedactingFilter())

    root_logger.addHandler(handler)

    # Suppress verbose third-party logs
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def generate_request_id() -> str:
    """Generates a secure UUID4 string for request tracing."""
    return str(uuid.uuid4())
