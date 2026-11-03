"""Common cross-cutting utilities, pagination models, and base classes."""

from app.common.audit import record_audit_log
from app.common.email import is_valid_email, normalize_email

__all__ = ["is_valid_email", "normalize_email", "record_audit_log"]
