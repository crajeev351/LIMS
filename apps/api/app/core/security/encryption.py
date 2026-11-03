"""AES-256-GCM Authenticated Symmetric Encryption Utility.

Provides cryptographically authenticated encryption at rest for sensitive credentials
such as TOTP secrets, recovery codes, and integration keys.
"""

import base64
import hashlib
import os
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

DEFAULT_AAD: Final[bytes] = b"imperium:authenticated-data"


class AesGcmEncryption:
    """AES-256-GCM authenticated cipher with SHA-256 key normalization and CSPRNG nonces."""

    @staticmethod
    def _normalize_key(secret_key: SecretStr | str | bytes) -> bytes:
        """Derives a fixed 32-byte (256-bit) key via SHA-256 digest."""
        if isinstance(secret_key, SecretStr):
            raw = secret_key.get_secret_value().encode("utf-8")
        elif isinstance(secret_key, str):
            raw = secret_key.encode("utf-8")
        elif isinstance(secret_key, bytes):
            raw = secret_key
        else:
            raise TypeError("secret_key must be SecretStr, str, or bytes.")

        if len(raw) == 32:
            return raw
        return hashlib.sha256(raw).digest()

    @classmethod
    def encrypt(
        cls,
        plaintext: str | bytes,
        secret_key: SecretStr | str | bytes,
        associated_data: bytes = DEFAULT_AAD,
    ) -> str:
        """Encrypts plaintext using AES-256-GCM and returns a URL-safe base64 string.

        Payload structure: base64( 12-byte nonce + ciphertext + 16-byte GCM tag )

        Args:
            plaintext: Data to encrypt (string or bytes).
            secret_key: Secret key or passphrase.
            associated_data: Additional authenticated data (AAD) preventing ciphertext substitution.

        Returns:
            URL-safe base64-encoded encrypted string.
        """
        key_bytes = cls._normalize_key(secret_key)
        aesgcm = AESGCM(key_bytes)

        # 96-bit (12-byte) unique CSPRNG nonce per encryption
        nonce = os.urandom(12)
        data_bytes = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext

        ciphertext = aesgcm.encrypt(nonce, data_bytes, associated_data)
        return base64.urlsafe_b64encode(nonce + ciphertext).decode("utf-8")

    @classmethod
    def decrypt(
        cls,
        encrypted_b64: str,
        secret_key: SecretStr | str | bytes,
        associated_data: bytes = DEFAULT_AAD,
    ) -> str:
        """Decrypts and authenticates a base64 ciphertext string.

        Args:
            encrypted_b64: Base64 string produced by encrypt().
            secret_key: Secret key or passphrase used during encryption.
            associated_data: Matching additional authenticated data.

        Returns:
            Decrypted plaintext string.

        Raises:
            ValueError: If payload is corrupted, truncated, or authentication tag fails.
        """
        key_bytes = cls._normalize_key(secret_key)
        aesgcm = AESGCM(key_bytes)

        try:
            raw_payload = base64.urlsafe_b64decode(encrypted_b64.encode("utf-8"))
        except Exception as exc:
            raise ValueError("Malformed base64 encrypted payload.") from exc

        if len(raw_payload) < 28:  # 12-byte nonce + 16-byte tag minimum
            raise ValueError("Encrypted payload is truncated.")

        nonce = raw_payload[:12]
        ciphertext = raw_payload[12:]

        try:
            plaintext_bytes = aesgcm.decrypt(nonce, ciphertext, associated_data)
            return plaintext_bytes.decode("utf-8")
        except InvalidTag as exc:
            raise ValueError(
                "Decryption failed: authentication tag mismatch or corrupted ciphertext."
            ) from exc
