"""Customer Data Protection, AES-256-GCM Field Encryption, HMAC Blind Indexing, and Masking."""

import hashlib
import hmac
import re
from typing import Final

from app.core.config import get_settings
from app.core.security.encryption import AesGcmEncryption

CUSTOMER_AAD: Final[bytes] = b"lims:customer:sensitive-field"


class CustomerCrypto:
    """Cryptographic utility for Customer PII/financial data protection and exact-match search."""

    @classmethod
    def encrypt_field(cls, plaintext: str | None) -> str | None:
        """Encrypts a sensitive plaintext field using AES-256-GCM authenticated cipher."""
        if not plaintext or not plaintext.strip():
            return None
        settings = get_settings()
        return AesGcmEncryption.encrypt(
            plaintext=plaintext.strip(),
            secret_key=settings.totp_encryption_key,
            associated_data=CUSTOMER_AAD,
        )

    @classmethod
    def decrypt_field(cls, ciphertext: str | None) -> str | None:
        """Decrypts and authenticates an AES-256-GCM ciphertext field."""
        if not ciphertext or not ciphertext.strip():
            return None
        settings = get_settings()
        return AesGcmEncryption.decrypt(
            encrypted_b64=ciphertext.strip(),
            secret_key=settings.totp_encryption_key,
            associated_data=CUSTOMER_AAD,
        )

    @classmethod
    def normalize_for_blind_index(cls, value: str, field_type: str = "DEFAULT") -> str:
        """Normalizes field values into a canonical format before hashing."""
        clean = value.strip()
        ft = field_type.upper()
        if ft in ("GSTIN", "PAN"):
            # Uppercase, remove spaces and hyphens
            return re.sub(r"[\s\-]", "", clean).upper()
        elif ft in ("EMAIL",):
            # Lowercase, trimmed
            return clean.lower()
        elif ft in ("MOBILE", "PHONE"):
            # Strip spaces, hyphens, parentheses, and leading zeros / country code prefixes for standard 10-digit matching
            digits = re.sub(r"\D", "", clean)
            if len(digits) > 10 and digits.startswith("91"):
                digits = digits[2:]
            return digits
        return clean.lower()

    @classmethod
    def compute_blind_index(cls, value: str | None, field_type: str = "DEFAULT") -> str | None:
        """Computes a deterministic HMAC-SHA256 blind index hash for exact-match searches."""
        if not value or not value.strip():
            return None
        normalized = cls.normalize_for_blind_index(value, field_type)
        if not normalized:
            return None
        settings = get_settings()
        pepper = settings.license_key_pepper.get_secret_value().encode("utf-8")
        h = hmac.new(pepper, normalized.encode("utf-8"), hashlib.sha256)
        return h.hexdigest()

    @classmethod
    def mask_field(cls, value: str | None, field_type: str = "DEFAULT") -> str | None:
        """Masks sensitive values for secure UI rendering unless user has view_sensitive permission."""
        if not value:
            return None
        v = value.strip()
        ft = field_type.upper()

        if ft == "GSTIN":
            # e.g. 27AAPCU1234F1Z5 -> 27AAP****1Z5
            if len(v) >= 10:
                return f"{v[:5]}****{v[-3:]}"
            return f"{v[:2]}****"

        elif ft == "PAN":
            # e.g. AAPCU1234F -> AA***34F
            if len(v) >= 8:
                return f"{v[:2]}***{v[-3:]}"
            return f"{v[:2]}***"

        elif ft == "EMAIL":
            # e.g. john.doe@example.com -> j***e@example.com
            if "@" in v:
                user_part, domain = v.split("@", 1)
                if len(user_part) <= 2:
                    masked_user = f"{user_part[:1]}*"
                else:
                    masked_user = f"{user_part[0]}***{user_part[-1]}"
                return f"{masked_user}@{domain}"
            return f"{v[:1]}***"

        elif ft in ("MOBILE", "PHONE"):
            # e.g. +919876543210 -> +91 98****3210
            digits = re.sub(r"\D", "", v)
            if len(digits) >= 10:
                last4 = digits[-4:]
                first2 = digits[-10:-8]
                return f"+91 {first2}****{last4}"
            return f"****{v[-4:]}" if len(v) >= 4 else "****"

        # Default masking
        if len(v) > 6:
            return f"{v[:2]}****{v[-2:]}"
        return "****"
