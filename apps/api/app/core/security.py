"""Cryptographic operations, JWT token lifecycle, and HMAC pepper verification with key rotation.

Architecture & Security:
- Zero-Downtime JWT Key Rotation: Tokens carry a Key ID (`kid`) in their JOSE header.
  Old valid tokens continue to verify against secondary keyring entries while new tokens
  are signed exclusively with the active primary key.
- Versioned HMAC License Pepper: Licenses carry a pepper version prefix (`v1$...`).
  Signatures are validated against the corresponding historical pepper in the keyring.
- Constant-Time Comparison: Timing attacks are prevented via `hmac.compare_digest`.
"""

import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import Settings, get_settings


class SecurityManager:
    """Manages JWT creation/verification with kid rotation and license signing with pepper."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # =========================================================================
    # JWT Token Operations (with Key ID 'kid' Rotation)
    # =========================================================================
    def create_access_token(
        self,
        subject: str | dict[str, Any],
        expires_delta: timedelta | None = None,
        kid: str | None = None,
        additional_claims: dict[str, Any] | None = None,
    ) -> str:
        """Encodes and signs a JWT access token using the active (or requested) key ID.

        Args:
            subject: Unique subject identifier (user UUID string or subject payload dict).
            expires_delta: Optional custom lifetime. Defaults to access_token_expire_minutes.
            kid: Optional key ID override. Defaults to settings.jwt_active_kid.
            additional_claims: Optional custom claims (e.g. tenant_id, role, permissions).

        Returns:
            Encoded and signed JWT string with 'kid' embedded in the JOSE header.
        """
        active_kid = kid or self.settings.jwt_active_kid
        secret = self.settings.get_jwt_secret(active_kid)
        if not secret:
            raise ValueError(f"Signing key with kid '{active_kid}' not found in configuration.")

        now = datetime.now(UTC)
        lifetime = expires_delta or timedelta(minutes=self.settings.access_token_expire_minutes)
        expire = now + lifetime

        claims: dict[str, Any] = {}
        if additional_claims:
            claims.update(additional_claims)

        if isinstance(subject, str):
            claims["sub"] = subject
        elif isinstance(subject, dict):
            claims.update(subject)

        claims.setdefault("jti", uuid.uuid4().hex)
        claims["iat"] = int(now.timestamp())
        claims["exp"] = int(expire.timestamp())

        headers = {
            "typ": "JWT",
            "alg": self.settings.jwt_algorithm,
            "kid": active_kid,
        }

        return jwt.encode(
            payload=claims,
            key=secret.get_secret_value(),
            algorithm=self.settings.jwt_algorithm,
            headers=headers,
        )

    def decode_access_token(self, token: str) -> dict[str, Any]:
        """Decodes and validates a JWT token using the matching key ID from the keyring.

        Supports seamless zero-downtime key rotation: an older key present in the keyring
        will still successfully verify existing tokens even if a new active key has been promoted.

        Args:
            token: The raw JWT string to decode and verify.

        Returns:
            Decoded payload dictionary.

        Raises:
            ValueError: If the token is expired, invalid, signed by an unknown key, or malformed.
        """
        try:
            unverified_headers = jwt.get_unverified_header(token)
        except Exception as exc:
            raise ValueError(f"Malformed JWT header: {exc}") from exc

        kid = unverified_headers.get("kid") or self.settings.jwt_active_kid
        secret = self.settings.get_jwt_secret(kid)
        if not secret:
            raise ValueError(f"Token signed with untrusted or retired key ID: '{kid}'.")

        try:
            payload = jwt.decode(
                token,
                key=secret.get_secret_value(),
                algorithms=[self.settings.jwt_algorithm],
                options={"require": ["exp", "iat", "sub"]},
            )
            return payload
        except jwt.ExpiredSignatureError as exc:
            raise ValueError("Token signature has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise ValueError(f"Invalid token signature or payload: {exc}") from exc

    # =========================================================================
    # License HMAC Signing (with Pepper Versioning)
    # =========================================================================
    def sign_license_payload(
        self,
        payload: str | bytes,
        version: str | None = None,
    ) -> str:
        """Computes a versioned HMAC-SHA256 signature for a license payload.

        Args:
            payload: String or bytes representation of license data.
            version: Optional pepper version override. Defaults to settings.pepper_primary_version.

        Returns:
            Formatted signature string: '<version>$<hex_digest>'.
        """
        ver = version or self.settings.pepper_primary_version
        pepper = self.settings.get_pepper(ver)
        if not pepper:
            raise ValueError(f"Pepper version '{ver}' not found in configuration keyring.")

        payload_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
        secret_bytes = pepper.get_secret_value().encode("utf-8")

        digest = hmac.new(secret_bytes, payload_bytes, hashlib.sha256).hexdigest()
        return f"{ver}${digest}"

    def verify_license_signature(
        self,
        payload: str | bytes,
        signed_token: str,
    ) -> bool:
        """Verifies a license signature formatted as '<version>$<hex_digest>' in constant time.

        Args:
            payload: String or bytes representation of original license data.
            signed_token: The formatted signature string ('<version>$<hex_digest>').

        Returns:
            True if the signature is valid for the corresponding pepper version, False otherwise.
        """
        if "$" not in signed_token:
            return False

        version, signature = signed_token.split("$", 1)
        pepper = self.settings.get_pepper(version)
        if not pepper:
            return False

        payload_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
        secret_bytes = pepper.get_secret_value().encode("utf-8")

        expected_digest = hmac.new(secret_bytes, payload_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected_digest, signature)


# Global singleton instance
_security_manager: SecurityManager | None = None


def get_security_manager(settings: Settings | None = None) -> SecurityManager:
    """Returns the SecurityManager singleton."""
    global _security_manager
    if _security_manager is None or settings is not None:
        _security_manager = SecurityManager(settings=settings)
    return _security_manager
