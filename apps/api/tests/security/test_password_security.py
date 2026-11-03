"""Unit tests for Argon2id password hashing, verification, rehash detection, and strength validation."""

from app.core.security.password import (
    PasswordService,
    validate_password_strength,
)


def test_password_strength_valid_passwords() -> None:
    """Verifies that strong passwords meeting all requirements pass validation."""
    valid_passwords = [
        "Str0ng!P@ssword2026",
        "Correct-Horse-Battery-Staple#99",
        "K33p_It_S3cur3!Enterprise",
        "Alpha$Omega#2026!Laboratory",
    ]
    for pw in valid_passwords:
        result = validate_password_strength(pw)
        assert result.is_valid is True, f"Expected '{pw}' to be valid, got errors: {result.errors}"
        assert len(result.errors) == 0


def test_password_strength_rejects_too_short() -> None:
    """Verifies that passwords under 12 characters are rejected."""
    result = validate_password_strength("Str0ng!1a")
    assert result.is_valid is False
    assert any("at least 12 characters" in err for err in result.errors)


def test_password_strength_rejects_missing_character_classes() -> None:
    """Verifies that missing character classes (uppercase, lowercase, digit, symbol) are caught."""
    # Missing uppercase
    res_no_upper = validate_password_strength("str0ng!password123")
    assert res_no_upper.is_valid is False
    assert any("uppercase" in err for err in res_no_upper.errors)

    # Missing lowercase
    res_no_lower = validate_password_strength("STR0NG!PASSWORD123")
    assert res_no_lower.is_valid is False
    assert any("lowercase" in err for err in res_no_lower.errors)

    # Missing digit
    res_no_digit = validate_password_strength("Strong!PasswordABC")
    assert res_no_digit.is_valid is False
    assert any("digit" in err for err in res_no_digit.errors)

    # Missing symbol
    res_no_symbol = validate_password_strength("StrongPassword1234")
    assert res_no_symbol.is_valid is False
    assert any("symbol" in err for err in res_no_symbol.errors)


def test_password_strength_rejects_whitespace_edges() -> None:
    """Verifies that passwords with leading or trailing whitespace are rejected."""
    result = validate_password_strength("  Str0ng!Password2026  ")
    assert result.is_valid is False
    assert any("whitespace" in err for err in result.errors)


def test_password_strength_rejects_common_weak_passwords() -> None:
    """Verifies that common passwords matching the blacklist are rejected."""
    blacklisted = ["Password123!", "Admin123456!", "welcome1234!", "p@ssw0rd1234!"]
    for pw in blacklisted:
        result = validate_password_strength(pw)
        assert result.is_valid is False
        assert any("too common" in err for err in result.errors)


def test_argon2id_hash_and_verify() -> None:
    """Verifies that Argon2id generates standard hashes and verifies passwords in constant time."""
    service = PasswordService(time_cost=2, memory_cost=19456, parallelism=1)
    password = "CorrectHorseBatteryStaple!2026"

    hashed = service.hash(password)
    assert hashed.startswith("$argon2id$")

    # Correct password verifies
    assert service.verify(password, hashed) is True

    # Incorrect password fails
    assert service.verify("WrongPassword!2026", hashed) is False
    assert service.verify("", hashed) is False
    assert service.verify(password, "") is False
    assert service.verify(password, "corrupted_hash") is False


def test_argon2id_needs_rehash_detection() -> None:
    """Verifies that needs_rehash identifies when a hash was computed with older parameters."""
    old_service = PasswordService(time_cost=1, memory_cost=16384, parallelism=1)
    upgraded_service = PasswordService(time_cost=3, memory_cost=32768, parallelism=2)

    password = "UpgradeMySecurity!2026"
    old_hash = old_service.hash(password)

    # Should not need rehash under old service
    assert old_service.needs_rehash(old_hash) is False

    # Upgraded service should recognize that old_hash needs re-hashing
    assert upgraded_service.needs_rehash(old_hash) is True

    # Re-hashing produces fresh hash that upgraded service approves
    new_hash = upgraded_service.hash(password)
    assert upgraded_service.needs_rehash(new_hash) is False
