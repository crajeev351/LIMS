"""JWT Token Lifecycle, Audience Isolation, and Refresh Token Rotation Management.

Enforces:
- Strict audience isolation between "super-admin" and "lab" portals.
- JOSE header Key ID (kid) zero-downtime key rotation.
- Payload purity: only subject id, audience, issuer, session id, role, expiry. No credentials/emails.
- Refresh token generation (512-bit CSPRNG), SHA-256 storage, and reuse detection.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import jwt

from app.core.config import Settings, get_settings

# Portal Audience Constants
AUDIENCE_SUPER_ADMIN: Final[str] = "imperium:super-admin"
AUDIENCE_LAB: Final[str] = "imperium:lab"
AUDIENCE_CUSTOMER: Final[str] = "imperium:customer"
ALLOWED_AUDIENCES: Final[set[str]] = {AUDIENCE_SUPER_ADMIN, AUDIENCE_LAB, AUDIENCE_CUSTOMER}
TOKEN_ISSUER: Final[str] = "imperium:auth"  # noqa: S105

# Forbidden sensitive fields that must never exist in JWT claims
FORBIDDEN_PAYLOAD_FIELDS: Final[set[str]] = {
    "password",
    "password_hash",
    "secret",
    "token",
    "refresh_token",
    "otp",
    "otp_code",
    "license_key",
    "pepper",
    "email",  # Privacy: emails are looked up via subject UUID, not broadcast in token
}


class TokenReuseDetectedError(Exception):
    """Raised when a previously rotated or revoked refresh token is presented."""


class CompromisedSessionError(Exception):
    """Raised when authentication is attempted on a revoked or compromised session."""


class JwtService:
    """Enterprise JWT service with audience boundary separation and key rotation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def create_access_token(
        self,
        subject: str,
        audience: str,
        session_id: str | uuid.UUID | None = None,
        role: str | None = None,
        user_type: str | None = None,
        tenant_id: str | uuid.UUID | None = None,
        membership_id: str | uuid.UUID | None = None,
        permission_version: int | None = None,
        laboratory_id: str | uuid.UUID | None = None,
        expires_delta: timedelta | None = None,
        kid: str | None = None,
        additional_claims: dict[str, Any] | None = None,
    ) -> str:
        """Issues a signed JWT access token for the specified portal audience.

        Args:
            subject: Unique user identifier (UUID string).
            audience: Target audience ('imperium:super-admin' or 'imperium:lab').
            session_id: Refresh session reference UUID.
            role: Assigned role code (e.g. 'SUPER_ADMIN', 'LAB_ADMIN').
            user_type: Actor category ('PLATFORM_ADMIN', 'LAB_USER').
            tenant_id: Tenant UUID if lab-scoped.
            membership_id: User tenant membership UUID ('mid').
            permission_version: Monotonically incremented counter ('pv') for cache invalidation.
            laboratory_id: Laboratory facility UUID ('lab_id').
            expires_delta: Optional custom lifetime.
            kid: Optional key ID override. Defaults to active kid.
            additional_claims: Optional non-sensitive custom claims.

        Returns:
            Encoded and signed JWT string with 'kid' in header.
        """
        if audience not in ALLOWED_AUDIENCES:
            raise ValueError(f"Invalid audience '{audience}'. Must be one of: {ALLOWED_AUDIENCES}")

        active_kid = kid or self.settings.jwt_active_kid
        secret = self.settings.get_jwt_secret(active_kid)
        if not secret:
            raise ValueError(f"Signing key with kid '{active_kid}' not found in configuration.")

        now = datetime.now(UTC)
        lifetime = expires_delta or timedelta(minutes=self.settings.access_token_expire_minutes)
        expire = now + lifetime

        claims: dict[str, Any] = {
            "sub": str(subject),
            "aud": audience,
            "iss": TOKEN_ISSUER,
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
            "jti": uuid.uuid4().hex,
        }

        if session_id:
            claims["sid"] = str(session_id)
        if role:
            claims["role"] = str(role)
        if user_type:
            claims["user_type"] = str(user_type)
        if tenant_id:
            claims["tenant_id"] = str(tenant_id)
            claims["tid"] = str(tenant_id)
        if membership_id:
            claims["mid"] = str(membership_id)
        if permission_version is not None:
            claims["pv"] = int(permission_version)
        if laboratory_id:
            claims["lab_id"] = str(laboratory_id)

        if additional_claims:
            for k, v in additional_claims.items():
                if k.lower() in FORBIDDEN_PAYLOAD_FIELDS:
                    raise ValueError(
                        f"Security violation: Sensitive claim '{k}' cannot be included in JWT payload."
                    )
                claims[k] = v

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

    def decode_access_token(
        self,
        token: str,
        expected_audience: str,
    ) -> dict[str, Any]:
        """Decodes, verifies signature, and strictly asserts portal audience matching.

        Enforces zero-downtime key rotation: tokens signed with retired or alternate
        keys present in the keyring continue to verify successfully.

        Args:
            token: Raw JWT string.
            expected_audience: The portal context requiring validation ('imperium:super-admin' or 'imperium:lab').

        Returns:
            Validated payload dictionary.

        Raises:
            ValueError: On invalid audience, expired token, unknown key ID, or malformed signature.
        """
        if expected_audience not in ALLOWED_AUDIENCES:
            raise ValueError(f"Invalid expected audience: '{expected_audience}'.")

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
                audience=expected_audience,
                issuer=TOKEN_ISSUER,
                options={
                    "require": ["exp", "iat", "sub", "aud", "iss"],
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
            return payload
        except jwt.ExpiredSignatureError as exc:
            raise ValueError("Token signature has expired.") from exc
        except jwt.InvalidAudienceError as exc:
            raise ValueError(
                f"Audience mismatch: Token was not issued for portal audience '{expected_audience}'."
            ) from exc
        except jwt.InvalidTokenError as exc:
            raise ValueError(f"Invalid token signature or payload: {exc}") from exc

    # =========================================================================
    # Refresh Token Primitives
    # =========================================================================
    @staticmethod
    def generate_refresh_token() -> str:
        """Generates an opaque, high-entropy 512-bit URL-safe refresh token."""
        return secrets.token_urlsafe(64)

    @staticmethod
    def hash_refresh_token(token: str) -> str:
        """Computes SHA-256 digest of an opaque refresh token for server storage."""
        if not token:
            raise ValueError("Refresh token cannot be empty.")
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def verify_refresh_token(cls, token: str, stored_hash: str) -> bool:
        """Verifies a submitted refresh token against a stored hash in constant time."""
        if not token or not stored_hash:
            return False
        candidate_hash = cls.hash_refresh_token(token)
        return hmac.compare_digest(candidate_hash, stored_hash)


_jwt_service: JwtService | None = None


def get_jwt_service(settings: Settings | None = None) -> JwtService:
    """Returns the singleton JwtService instance."""
    global _jwt_service
    if _jwt_service is None or settings is not None:
        _jwt_service = JwtService(settings=settings)
    return _jwt_service
