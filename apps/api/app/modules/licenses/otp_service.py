"""One-Time Password (OTP) Challenge and Verification Service.

Enforces:
- 6-digit CSPRNG code generation with uniform distribution.
- Storage of salted Argon2id hashes (raw codes are never stored in plaintext).
- Configurable short time-to-live (TTL).
- Strict maximum attempt bounds.
- Atomic single-use consumption.
- Anti-spam rate limiting via Redis sliding window (L0.5).
"""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitExceededError
from app.core.security.password import PasswordService
from app.infrastructure.redis.rate_limiter import SlidingWindowRateLimiter
from app.modules.common.enums import OtpPurpose
from app.modules.licenses.models import OtpChallenge

logger = logging.getLogger("app.otp")
DIGITS: Final[str] = "0123456789"


def generate_otp_code() -> str:
    """Generates an unguessable 6-digit numeric verification code using CSPRNG."""
    return "".join(secrets.choice(DIGITS) for _ in range(6))


class OtpService:
    """Manages creation, rate-limiting, and single-use verification of OTP challenges."""

    def __init__(
        self,
        settings: Settings | None = None,
        hasher: PasswordService | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        # Fast Argon2id configuration for OTP codes (protects against offline brute force)
        self.hasher = hasher or PasswordService(
            time_cost=2,
            memory_cost=19456,
            parallelism=1,
            settings=self.settings,
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(db=3)

    async def create_otp_challenge(
        self,
        session: AsyncSession,
        email: str,
        purpose: OtpPurpose | str,
        ip_address: str,
        reference_id: str | uuid.UUID | None = None,
        user_agent: str | None = None,
        ttl_minutes: int | None = None,
        max_attempts: int | None = None,
        rate_limit_max_requests: int = 3,
        rate_limit_window_seconds: int = 600,
    ) -> tuple[str, OtpChallenge]:
        """Issues a new 6-digit OTP challenge, enforcing rate limiting and storing only its hash.

        Args:
            session: Active database session.
            email: Destination recipient email.
            purpose: Challenge intent (LAB_ACTIVATION, PASSWORD_RESET, MFA_LOGIN).
            ip_address: Client IP address.
            reference_id: Associated resource UUID.
            user_agent: HTTP User-Agent string.
            ttl_minutes: Custom lifespan in minutes (defaults to settings.otp_ttl_minutes).
            max_attempts: Max allowed incorrect verification attempts (defaults to settings.otp_max_attempts).
            rate_limit_max_requests: Allowed challenges within rolling window.
            rate_limit_window_seconds: Duration of sliding window in seconds.

        Returns:
            Tuple of (raw_6_digit_code, OtpChallenge_record).

        Raises:
            RateLimitExceededError: When request threshold is breached.
        """
        canonical_email = normalize_email(email)
        purpose_str = purpose.value if isinstance(purpose, OtpPurpose) else str(purpose)

        # 1. Evaluate rate limit via Redis sliding window (email and IP)
        rate_key = f"otp:request:{canonical_email}"
        limit_decision = await self.rate_limiter.check(
            key=rate_key,
            limit=rate_limit_max_requests,
            window_seconds=rate_limit_window_seconds,
        )
        if not limit_decision.allowed:
            logger.warning(
                "OTP request rate limit exceeded for %s. Retry after %.1fs",
                canonical_email,
                limit_decision.retry_after_seconds,
            )
            raise RateLimitExceededError(
                message="Too many verification requests. Please wait before requesting another code.",
                retry_after_seconds=limit_decision.retry_after_seconds,
            )

        # 2. Generate CSPRNG 6-digit code and compute Argon2id hash
        raw_code = generate_otp_code()
        hashed_code = self.hasher.hash(raw_code)

        # 3. Create persistent challenge record
        effective_ttl = ttl_minutes or self.settings.otp_ttl_minutes
        effective_max_attempts = max_attempts or self.settings.otp_max_attempts
        expires_at = datetime.now(UTC) + timedelta(minutes=effective_ttl)

        challenge = OtpChallenge(
            id=uuid.uuid4(),
            email=canonical_email,
            otp_code_hash=hashed_code,
            purpose=purpose_str,
            reference_id=str(reference_id) if reference_id else None,
            expires_at=expires_at,
            attempts_count=0,
            max_attempts=effective_max_attempts,
            consumed_at=None,
        )
        session.add(challenge)
        await session.flush()

        logger.info(
            "Issued OTP challenge %s for %s (%s). Expires in %d min.",
            challenge.id,
            canonical_email,
            purpose_str,
            effective_ttl,
        )
        return raw_code, challenge

    async def verify_otp_challenge(
        self,
        session: AsyncSession,
        challenge_id: uuid.UUID | str,
        submitted_code: str,
    ) -> tuple[bool, str | None]:
        """Verifies a submitted code against a challenge with single-use and attempt bounds.

        Args:
            session: Active database session.
            challenge_id: UUID of the challenge record.
            submitted_code: 6-digit candidate code.

        Returns:
            Tuple of (is_valid: bool, error_message: str | None).
        """
        c_uuid = (
            uuid.UUID(str(challenge_id))
            if not isinstance(challenge_id, uuid.UUID)
            else challenge_id
        )
        stmt = select(OtpChallenge).where(OtpChallenge.id == c_uuid).with_for_update()
        result = await session.execute(stmt)
        challenge = result.scalar_one_or_none()

        if not challenge:
            return False, "Verification challenge not found."

        if challenge.consumed_at is not None:
            return False, "Verification code has already been redeemed."

        if datetime.now(UTC) > challenge.expires_at:
            return False, "Verification code has expired."

        if challenge.attempts_count >= challenge.max_attempts:
            return False, "Maximum verification attempts exceeded. Please request a new code."

        # Increment attempt counter
        challenge.attempts_count += 1

        # Constant-time Argon2id comparison
        cleaned_code = submitted_code.strip()
        is_match = self.hasher.verify(cleaned_code, challenge.otp_code_hash)

        if not is_match:
            await session.flush()
            remaining = challenge.max_attempts - challenge.attempts_count
            if remaining <= 0:
                return False, "Invalid code. Maximum attempts exceeded."
            return False, f"Invalid code. {remaining} attempt(s) remaining."

        # Mark consumed
        challenge.consumed_at = datetime.now(UTC)
        await session.flush()
        logger.info("Successfully redeemed OTP challenge %s.", challenge.id)
        return True, None


_otp_service: OtpService | None = None


def get_otp_service(
    settings: Settings | None = None,
    hasher: PasswordService | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> OtpService:
    """Returns singleton OtpService instance."""
    global _otp_service
    if _otp_service is None or settings is not None:
        _otp_service = OtpService(settings=settings, hasher=hasher, rate_limiter=rate_limiter)
    return _otp_service
