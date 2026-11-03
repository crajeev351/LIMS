"""Unit tests for canonical email normalization and format validation."""

import pytest

from app.common.email import is_valid_email, normalize_email


def test_normalize_email_canonical_conversions() -> None:
    """Verifies lowercase conversion, whitespace trimming, and canonical outputs."""
    cases = [
        ("  User.Admin@ImperiumOfficial.IN  ", "user.admin@imperiumofficial.in"),
        ("TEST.LAB@subdomain.example.org", "test.lab@subdomain.example.org"),
        ("john+qa@lab.co.in", "john+qa@lab.co.in"),
        ("SIMPLE@TEST.COM", "simple@test.com"),
    ]
    for raw, expected in cases:
        assert normalize_email(raw) == expected
        assert is_valid_email(raw) is True


def test_normalize_email_rejection_of_invalid_formats() -> None:
    """Verifies that malformed and invalid email strings raise ValueError."""
    invalid_cases = [
        "",
        "   ",
        "missingatsign.com",
        "multiple@@signs.com",
        "user@with spaces.com",
        "@missinglocal.com",
        "missingdomain@",
        "user@nodotdomain",
        None,
        12345,
    ]
    for invalid in invalid_cases:
        assert is_valid_email(invalid) is False  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            normalize_email(invalid)  # type: ignore[arg-type]
