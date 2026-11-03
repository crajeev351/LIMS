"""Unit and integration tests for OTP generation, Argon2id hashing, TTL expiry, attempt limits, and rate limiting."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import RateLimitExceededError
from app.modules.common.enums import OtpPurpose
from app.modules.licenses.otp_service import OtpService, generate_otp_code


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated AsyncSession with NullPool engine for OTP challenge testing."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def test_otp_code_generator_properties() -> None:
    """Verifies that generated OTP codes are 6 decimal digits with high entropy."""
    codes = [generate_otp_code() for _ in range(100)]
    assert len(set(codes)) == 100
    for code in codes:
        assert len(code) == 6
        assert code.isdigit()


@pytest.mark.asyncio
async def test_otp_challenge_creation_and_hashing(db_session: AsyncSession) -> None:
    """Verifies challenge issuance stores salted Argon2id hashes, never raw codes."""
    service = OtpService()
    email = f"user_{uuid.uuid4().hex[:6]}@domain.local"

    raw_code, challenge = await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.100",
        ttl_minutes=15,
        max_attempts=3,
    )

    assert len(raw_code) == 6
    assert challenge.email == email.lower()
    assert challenge.otp_code_hash != raw_code
    assert challenge.otp_code_hash.startswith("$argon2id$")
    assert challenge.attempts_count == 0
    assert challenge.max_attempts == 3
    assert challenge.consumed_at is None
    assert challenge.expires_at > datetime.now(UTC)


@pytest.mark.asyncio
async def test_otp_successful_single_use_redemption(db_session: AsyncSession) -> None:
    """Verifies successful verification marks challenge consumed and blocks second redemption."""
    service = OtpService()
    email = f"user_{uuid.uuid4().hex[:6]}@domain.local"

    raw_code, challenge = await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.100",
    )

    # First verification succeeds
    is_valid, error = await service.verify_otp_challenge(
        session=db_session,
        challenge_id=challenge.id,
        submitted_code=raw_code,
    )
    assert is_valid is True
    assert error is None
    assert challenge.consumed_at is not None

    # Immediate second verification attempt fails (single-use invariant)
    is_valid_again, error_again = await service.verify_otp_challenge(
        session=db_session,
        challenge_id=challenge.id,
        submitted_code=raw_code,
    )
    assert is_valid_again is False
    assert "already been redeemed" in error_again


@pytest.mark.asyncio
async def test_otp_attempt_limits_and_invalidation(db_session: AsyncSession) -> None:
    """Verifies that exceeding max_attempts invalidates the OTP challenge."""
    service = OtpService()
    email = f"user_{uuid.uuid4().hex[:6]}@domain.local"

    raw_code, challenge = await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.100",
        max_attempts=2,
    )

    # Attempt 1: wrong code
    ok_1, err_1 = await service.verify_otp_challenge(
        session=db_session, challenge_id=challenge.id, submitted_code="000000"
    )
    assert ok_1 is False
    assert challenge.attempts_count == 1
    assert "1 attempt(s) remaining" in err_1

    # Attempt 2: wrong code (reaches max_attempts)
    ok_2, err_2 = await service.verify_otp_challenge(
        session=db_session, challenge_id=challenge.id, submitted_code="111111"
    )
    assert ok_2 is False
    assert challenge.attempts_count == 2
    assert "Maximum attempts exceeded" in err_2

    # Attempt 3: even with the correct code, verification is rejected due to max_attempts
    ok_3, err_3 = await service.verify_otp_challenge(
        session=db_session, challenge_id=challenge.id, submitted_code=raw_code
    )
    assert ok_3 is False
    assert "Maximum verification attempts exceeded" in err_3


@pytest.mark.asyncio
async def test_otp_ttl_expiration(db_session: AsyncSession) -> None:
    """Verifies expired OTP challenges are rejected."""
    service = OtpService()
    email = f"user_{uuid.uuid4().hex[:6]}@domain.local"

    raw_code, challenge = await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.100",
        ttl_minutes=10,
    )

    # Manually simulate expired timestamp
    challenge.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    await db_session.flush()

    is_valid, error = await service.verify_otp_challenge(
        session=db_session,
        challenge_id=challenge.id,
        submitted_code=raw_code,
    )
    assert is_valid is False
    assert "expired" in error.lower()


@pytest.mark.asyncio
async def test_otp_rate_limiting_exceeded(db_session: AsyncSession) -> None:
    """Verifies that exceeding the sliding window request quota triggers RateLimitExceededError."""
    service = OtpService()
    email = f"ratelimit_{uuid.uuid4().hex[:6]}@domain.local"

    # Permitted requests (max 2 for test)
    await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.200",
        rate_limit_max_requests=2,
        rate_limit_window_seconds=60,
    )
    await service.create_otp_challenge(
        session=db_session,
        email=email,
        purpose=OtpPurpose.LAB_ACTIVATION,
        ip_address="192.168.1.200",
        rate_limit_max_requests=2,
        rate_limit_window_seconds=60,
    )

    # Third request must be rejected by sliding window limiter
    with pytest.raises(RateLimitExceededError) as exc_info:
        await service.create_otp_challenge(
            session=db_session,
            email=email,
            purpose=OtpPurpose.LAB_ACTIVATION,
            ip_address="192.168.1.200",
            rate_limit_max_requests=2,
            rate_limit_window_seconds=60,
        )

    assert exc_info.value.code == "RATE_LIMIT_EXCEEDED"
    assert "Too many verification requests" in exc_info.value.message
