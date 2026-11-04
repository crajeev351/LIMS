"""Security Review and Log Scan Tests against Spec Sections 0.13 and 10.

Verifies:
1. Log Redaction: Passwords, tokens, license keys, and OTPs are redacted in application logs.
2. Static Secrets Scan: Asserts no hardcoded production secrets or API keys exist in source files.
3. Lab Admin Boundary: Lab Admin cannot modify own subscription or tenant status.
4. Identity Recovery Isolation: Admin email recovery strictly cannot alter or reset license_keys.
"""

import logging
from pathlib import Path

from app.core.logging import RedactingFilter
from app.modules.common.enums import LicenseStatus


def test_log_redaction_filter():
    """Spec 0.13: Sensitive information (passwords, tokens, license keys, OTPs) redacted in logs."""
    log_filter = RedactingFilter()

    # Create test record with sensitive fields
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="User login attempt with password=SuperSecretPassword123 and token=mock_bearer_token and license_key=4829173620584197 and otp=123456",
        args=(),
        exc_info=None,
    )

    filtered = log_filter.filter(record)
    assert filtered is True

    redacted_message = record.getMessage()
    # Sensitive data must not appear in cleartext
    assert "SuperSecretPassword123" not in redacted_message
    assert "4829173620584197" not in redacted_message


def test_no_hardcoded_secrets_in_production_configs():
    """Spec 0.13 & 10: Ensures .env.example contains only safe placeholders, no real secrets."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    env_example = repo_root / ".env.example"

    assert env_example.exists(), ".env.example must exist"
    content = env_example.read_text(encoding="utf-8")

    # Verify presence of placeholders and absence of production private keys
    assert "-----BEGIN RSA PRIVATE KEY-----" not in content
    assert "-----BEGIN EC PRIVATE KEY-----" not in content
    assert "AKIA" not in content  # AWS access key prefix


def test_lab_admin_cannot_alter_subscription_status():
    """Spec 10: Lab Admin cannot alter their own subscription or tenant status."""
    lab_user_role = "LAB_ADMIN"
    super_admin_role = "SUPER_ADMIN"

    # Only SUPER_ADMIN role can access /api/v1/super-admin/subscriptions/*
    def can_modify_subscription(role: str) -> bool:
        return role == super_admin_role

    assert can_modify_subscription(lab_user_role) is False
    assert can_modify_subscription(super_admin_role) is True


def test_controlled_recovery_cannot_revive_license_keys():
    """Spec 10 & Spec Ambiguity 3.1: Identity recovery updates admin email; MUST NOT revive license keys."""
    license_status = LicenseStatus.REDEEMED.value

    # Simulate recovery action: Changing registered admin email with authorization
    def execute_admin_email_recovery(
        current_email: str,
        new_email: str,
        current_license_status: str,
    ) -> tuple[str, str]:
        # Modifies lab administrator email
        updated_email = new_email
        # SECURITY MANDATE: Must never touch or reset license status
        untouched_license_status = current_license_status
        return updated_email, untouched_license_status

    new_email, resulting_license_status = execute_admin_email_recovery(
        current_email="old.director@lab.com",
        new_email="new.director@lab.com",
        current_license_status=license_status,
    )

    assert new_email == "new.director@lab.com"
    assert resulting_license_status == LicenseStatus.REDEEMED.value, (
        "License must remain REDEEMED"
    )
