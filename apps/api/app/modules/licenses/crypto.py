"""Cryptographic Primitives for 16-Digit Laboratory License Activation Keys.

Security Properties:
1. CSPRNG Uniformity: Exactly 16 decimal digits generated via python `secrets.choice`
   with rejection-sampling guarantees (zero modulo bias).
2. Non-Derivation: Pure randomness; never derived from IDs, emails, timestamps, or sequences.
3. Versioned HMAC-SHA256: Verifier hashes are keyed with versioned server-side peppers.
4. Constant-Time Verification: Compares hashes via `hmac.compare_digest` to prevent timing attacks.
5. Strict Confidentiality: Plaintext keys are never logged or stored at rest.
"""

import hashlib
import hmac
import re
import secrets
from typing import Final

from app.core.config import Settings, get_settings

DIGITS: Final[str] = "0123456789"
KEY_FORMAT_REGEX: Final[re.Pattern[str]] = re.compile(r"^\d{16}$")
STRIP_SEPARATORS_REGEX: Final[re.Pattern[str]] = re.compile(r"[\s\-]")


def generate_16_digit_license_key() -> str:
    """Generates an unguessable 16-digit numeric license key with uniform entropy.

    Uses `secrets.choice` across '0123456789' to guarantee zero modulo bias.
    Total search space: 10^16 possible keys (~53.1 bits of entropy).
    """
    return "".join(secrets.choice(DIGITS) for _ in range(16))


def format_license_key(raw_key: str) -> str:
    """Formats a 16-digit license key into human-readable 4-character groups ('XXXX XXXX XXXX XXXX').

    Args:
        raw_key: Normalized 16-digit string.

    Returns:
        Formatted string: '1234 5678 9012 3456'.
    """
    cleaned = normalize_license_key(raw_key)
    return f"{cleaned[:4]} {cleaned[4:8]} {cleaned[8:12]} {cleaned[12:16]}"


def normalize_license_key(input_key: str) -> str:
    """Strips formatting separators and asserts the key contains exactly 16 decimal digits.

    Args:
        input_key: License key input with optional spaces or dashes.

    Returns:
        16-digit continuous string.

    Raises:
        ValueError: If key is malformed, contains non-digits, or length != 16.
    """
    if not isinstance(input_key, str):
        raise ValueError("License key must be a string.")

    cleaned = STRIP_SEPARATORS_REGEX.sub("", input_key).strip()

    if not KEY_FORMAT_REGEX.match(cleaned):
        raise ValueError(
            f"Invalid license key format: expected exactly 16 decimal digits, received {len(cleaned)} chars."
        )

    return cleaned


def compute_license_key_hash(
    raw_key: str,
    pepper_version: str | None = None,
    settings: Settings | None = None,
) -> str:
    """Computes a versioned HMAC-SHA256 verifier digest for a 16-digit license key.

    Args:
        raw_key: Raw or formatted 16-digit license key.
        pepper_version: Optional version tag from settings.pepper_keyring.
        settings: Optional Settings instance override.

    Returns:
        64-character hexadecimal HMAC-SHA256 digest string.
    """
    app_settings = settings or get_settings()
    normalized = normalize_license_key(raw_key)

    version = pepper_version or app_settings.pepper_primary_version
    pepper = app_settings.get_pepper(version)
    if not pepper:
        raise ValueError(f"Pepper version '{version}' not found in configuration keyring.")

    secret_bytes = pepper.get_secret_value().encode("utf-8")
    data_bytes = normalized.encode("utf-8")

    return hmac.new(secret_bytes, data_bytes, hashlib.sha256).hexdigest()


def verify_license_key_hash(
    raw_key: str,
    stored_hash: str,
    pepper_version: str | None = None,
    settings: Settings | None = None,
) -> bool:
    """Verifies a license key against its stored HMAC-SHA256 hash in constant time.

    Supports:
    - Direct verification against a specific pepper version.
    - Zero-downtime rotation: verifies against historical peppers in keyring.
    - Versioned hash strings formatted as '<version>$<hex_digest>'.

    Args:
        raw_key: Submitted candidate key.
        stored_hash: Stored 64-char hex hash or '<version>$<hex>' string.
        pepper_version: Optional explicit pepper version to enforce.
        settings: Optional Settings override.

    Returns:
        True if the candidate key matches the stored hash, False otherwise.
    """
    try:
        normalized = normalize_license_key(raw_key)
    except ValueError:
        return False

    app_settings = settings or get_settings()

    # Parse version if embedded in stored hash
    version_tag: str | None = pepper_version
    expected_digest: str = stored_hash

    if "$" in stored_hash:
        parts = stored_hash.split("$", 1)
        version_tag = parts[0]
        expected_digest = parts[1]

    # If a specific version is specified or parsed, verify only against that version
    if version_tag:
        pepper = app_settings.get_pepper(version_tag)
        if not pepper:
            return False
        candidate_digest = hmac.new(
            pepper.get_secret_value().encode("utf-8"),
            normalized.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(candidate_digest, expected_digest)

    # Otherwise, check across all active and historical peppers in the keyring
    for _ver, pepper in app_settings.pepper_keyring.items():
        candidate_digest = hmac.new(
            pepper.get_secret_value().encode("utf-8"),
            normalized.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if hmac.compare_digest(candidate_digest, expected_digest):
            return True

    return False
