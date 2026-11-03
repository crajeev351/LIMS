"""Unified Security Manager maintaining backwards compatibility with Level L0.6 interfaces.

Provides consolidated access to JWT token issuance, verification, key rotation,
and versioned HMAC license signing.
"""

import hashlib
import hmac
from datetime import timedelta
from typing import Any

from app.core.config import Settings, get_settings
from app.core.security.jwt import AUDIENCE_SUPER_ADMIN, JwtService


class SecurityManager:
    """Manages JWT creation/verification with kid rotation and license signing with pepper."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._jwt = JwtService(settings=self.settings)

    # =========================================================================
    # JWT Token Operations (with Key ID 'kid' Rotation)
    # =========================================================================
    def create_access_token(
        self,
        subject: str | dict[str, Any],
        expires_delta: timedelta | None = None,
        kid: str | None = None,
        additional_claims: dict[str, Any] | None = None,
        audience: str = AUDIENCE_SUPER_ADMIN,
    ) -> str:
        """Encodes and signs a JWT access token using the active (or requested) key ID."""
        sub_str = subject if isinstance(subject, str) else str(subject.get("sub", ""))
        merged_claims: dict[str, Any] = {}
        if isinstance(subject, dict):
            merged_claims.update({k: v for k, v in subject.items() if k != "sub"})
        if additional_claims:
            merged_claims.update(additional_claims)

        return self._jwt.create_access_token(
            subject=sub_str,
            audience=audience,
            expires_delta=expires_delta,
            kid=kid,
            additional_claims=merged_claims or None,
        )

    def decode_access_token(
        self,
        token: str,
        expected_audience: str = AUDIENCE_SUPER_ADMIN,
    ) -> dict[str, Any]:
        """Decodes and validates a JWT token using the matching key ID from the keyring."""
        return self._jwt.decode_access_token(
            token=token,
            expected_audience=expected_audience,
        )

    # =========================================================================
    # License HMAC Signing (with Pepper Versioning)
    # =========================================================================
    def sign_license_payload(
        self,
        payload: str | bytes,
        version: str | None = None,
    ) -> str:
        """Computes a versioned HMAC-SHA256 signature for a license payload."""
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
        """Verifies a license signature formatted as '<version>$<hex_digest>' in constant time."""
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


_security_manager: SecurityManager | None = None


def get_security_manager(settings: Settings | None = None) -> SecurityManager:
    """Returns the SecurityManager singleton."""
    global _security_manager
    if _security_manager is None or settings is not None:
        _security_manager = SecurityManager(settings=settings)
    return _security_manager
