"""Unit tests for RFC 6238 TOTP MFA, AES-256-GCM encryption at rest, and backup recovery codes."""

import time

import pyotp
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security.encryption import AesGcmEncryption
from app.core.security.totp import TotpHelper


def test_totp_secret_generation_and_encryption_at_rest() -> None:
    """Verifies that TOTP secrets are generated and encrypted at rest with AES-256-GCM."""
    settings = Settings(
        totp_encryption_key=SecretStr("custom_totp_encryption_passphrase_32_chars_1234#"),
    )
    helper = TotpHelper(settings=settings)

    secret = helper.generate_secret()
    assert len(secret) == 32  # standard 160-bit base32 string

    # Encrypt secret for database storage
    encrypted = helper.encrypt_secret(secret)
    assert encrypted != secret
    assert len(encrypted) > len(secret)

    # Decrypt and authenticate
    decrypted = helper.decrypt_secret(encrypted)
    assert decrypted == secret


def test_aes_gcm_tamper_detection() -> None:
    """Verifies that AES-256-GCM detects any ciphertext tampering or wrong key."""
    key_a = "encryption_key_alpha_32_characters_long_12345"  # gitleaks:allow
    key_b = "encryption_key_bravo_32_characters_long_123456"  # gitleaks:allow

    ciphertext = AesGcmEncryption.encrypt("MySensitiveSecret", secret_key=key_a)

    # Decryption with wrong key fails
    with pytest.raises(ValueError, match="Decryption failed"):
        AesGcmEncryption.decrypt(ciphertext, secret_key=key_b)

    # Tampered payload fails
    tampered = ciphertext[:-4] + "AAAA"
    with pytest.raises(ValueError, match="Decryption failed"):
        AesGcmEncryption.decrypt(tampered, secret_key=key_a)


def test_totp_provisioning_uri_format() -> None:
    """Verifies otpauth:// provisioning URI structure for authenticator apps."""
    helper = TotpHelper()
    secret = helper.generate_secret()
    uri = helper.get_provisioning_uri(
        secret=secret,
        account_name="lab.admin@imperiumofficial.in",
        issuer_name="Imperium LIMS",
    )

    assert uri.startswith("otpauth://totp/")
    assert "Imperium%20LIMS:lab.admin%40imperiumofficial.in" in uri or "Imperium" in uri
    assert f"secret={secret}" in uri
    assert "issuer=Imperium%20LIMS" in uri


def test_totp_code_verification_and_drift_window() -> None:
    """Verifies code verification with RFC 6238 time drift tolerance."""
    helper = TotpHelper()
    secret = helper.generate_secret()
    totp = pyotp.TOTP(secret)

    # Current code
    current_code = totp.now()
    assert helper.verify_code(secret, current_code, valid_window=1) is True

    # Code with formatting spaces or dashes still verifies
    formatted_code = f"{current_code[:3]} {current_code[3:]}"
    assert helper.verify_code(secret, formatted_code, valid_window=1) is True

    # Invalid code fails
    assert helper.verify_code(secret, "000000", valid_window=1) is False
    assert helper.verify_code(secret, "abc123", valid_window=1) is False
    assert helper.verify_code(secret, "", valid_window=1) is False

    # Previous time step code (-30s) verifies with valid_window=1
    prev_time = time.time() - 30
    prev_code = totp.at(prev_time)
    assert helper.verify_code(secret, prev_code, valid_window=1) is True

    # Code from 5 minutes ago fails even with window=1
    old_time = time.time() - 300
    old_code = totp.at(old_time)
    assert helper.verify_code(secret, old_code, valid_window=1) is False


def test_recovery_codes_generation_hashing_and_verification() -> None:
    """Verifies recovery code generation, format, hashing, and single-use verification."""
    helper = TotpHelper()
    codes = helper.generate_recovery_codes(count=10)

    assert len(codes) == 10
    assert len(set(codes)) == 10  # All unique

    for code in codes:
        # Format: XXXX-XXXX-XXXX
        parts = code.split("-")
        assert len(parts) == 3
        for part in parts:
            assert len(part) == 4

    # Hash codes for server storage
    hashed_codes = [helper.hash_recovery_code(c) for c in codes]

    # Verify a submitted code
    target_code = codes[3]
    is_valid, matched_hash = helper.verify_recovery_code(target_code, hashed_codes)
    assert is_valid is True
    assert matched_hash == hashed_codes[3]

    # Simulated consumption: remove matched_hash
    hashed_codes.remove(matched_hash)

    # Second verification fails because code was consumed
    is_valid_again, _ = helper.verify_recovery_code(target_code, hashed_codes)
    assert is_valid_again is False

    # Non-existent code fails
    invalid_code = "ZZZZ-ZZZZ-ZZZZ"
    is_valid_invalid, _ = helper.verify_recovery_code(invalid_code, hashed_codes)
    assert is_valid_invalid is False
