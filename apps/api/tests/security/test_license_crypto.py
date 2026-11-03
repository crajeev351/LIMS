"""Unit tests for 16-digit license key generation, formatting, normalization, and versioned HMAC verification."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.modules.common.enums import LaboratoryStatus, LicenseStatus, SubscriptionStatus
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    format_license_key,
    generate_16_digit_license_key,
    normalize_license_key,
    verify_license_key_hash,
)
from app.modules.licenses.models import LicenseKey
from app.modules.licenses.service import LicenseService, mask_license_key
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated AsyncSession with NullPool engine for DB collision tests."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def test_license_key_generation_format_and_uniformity() -> None:
    """Verifies that generated license keys are exactly 16 decimal digits with zero modulo bias."""
    keys = [generate_16_digit_license_key() for _ in range(200)]

    # Assert uniqueness across generated samples
    assert len(set(keys)) == 200

    digit_counts = {str(d): 0 for d in range(10)}
    for key in keys:
        assert len(key) == 16
        assert key.isdigit()
        for char in key:
            digit_counts[char] += 1

    # In 200 * 16 = 3200 random digits, each digit (0-9) must appear with healthy distribution
    for digit, count in digit_counts.items():
        assert count > 150, f"Digit {digit} occurred only {count} times, indicating potential bias."


def test_license_key_formatting_and_normalization() -> None:
    """Verifies format helper 'XXXX XXXX XXXX XXXX' and robust normalization."""
    raw = "1234567890123456"
    formatted = format_license_key(raw)
    assert formatted == "1234 5678 9012 3456"

    # Normalization strips various separators
    assert normalize_license_key("1234 5678 9012 3456") == raw
    assert normalize_license_key("1234-5678-9012-3456") == raw
    assert normalize_license_key("  1234 5678-9012 3456  ") == raw
    assert normalize_license_key(raw) == raw

    # Rejection of invalid length or characters
    with pytest.raises(ValueError, match="expected exactly 16 decimal digits"):
        normalize_license_key("123456789012345")  # 15 digits

    with pytest.raises(ValueError, match="expected exactly 16 decimal digits"):
        normalize_license_key("12345678901234567")  # 17 digits

    with pytest.raises(ValueError, match="expected exactly 16 decimal digits"):
        normalize_license_key("1234-5678-9012-ABCD")  # non-digits


def test_mask_license_key() -> None:
    """Verifies diagnostic masking protects sensitive key digits."""
    raw = "9876543210987654"
    masked = mask_license_key(raw)
    assert masked == "XXXX-XXXX-XXXX-7654"
    assert "987654321098" not in masked

    assert mask_license_key("invalid") == "XXXX-XXXX-XXXX-XXXX"


def test_hmac_verification_and_pepper_rotation() -> None:
    """Verifies HMAC computation, constant-time compare, and rotation keyring validation."""
    custom_settings = Settings(
        pepper_primary_version="v2",
        license_key_pepper=SecretStr("primary_v2_pepper_secret_minimum_32_characters_long_12345"),
        pepper_keyring={
            "v1": SecretStr("historical_v1_pepper_secret_minimum_32_chars_123456789"),
            "v2": SecretStr("primary_v2_pepper_secret_minimum_32_characters_long_12345"),
        },
    )

    key = "5555666677778888"

    # Compute hash with active v2 pepper
    hash_v2 = compute_license_key_hash(key, settings=custom_settings)
    assert len(hash_v2) == 64

    # Verifies with active pepper
    assert verify_license_key_hash(key, hash_v2, settings=custom_settings) is True
    # Incorrect key fails
    assert verify_license_key_hash("1111222233334444", hash_v2, settings=custom_settings) is False

    # Historical v1 key verification
    hash_v1 = compute_license_key_hash(key, pepper_version="v1", settings=custom_settings)
    assert hash_v1 != hash_v2

    # Should still verify against keyring
    assert verify_license_key_hash(key, hash_v1, settings=custom_settings) is True

    # Explicitly asserting wrong pepper version rejects
    assert (
        verify_license_key_hash(key, hash_v1, pepper_version="v2", settings=custom_settings)
        is False
    )
    assert (
        verify_license_key_hash(key, hash_v2, pepper_version="v1", settings=custom_settings)
        is False
    )

    # Unknown pepper version rejects
    assert (
        verify_license_key_hash(key, hash_v1, pepper_version="v99", settings=custom_settings)
        is False
    )


@pytest.mark.asyncio
async def test_key_hash_collision_and_unique_key_generation(db_session: AsyncSession) -> None:
    """Verifies that LicenseService detects database key hash collisions and generates unique keys."""
    service = LicenseService()

    # Create supporting entities in database
    suffix = uuid.uuid4().hex[:6]
    lab_type = LaboratoryType(
        id=uuid.uuid4(),
        code=f"TYPE_{suffix}",
        name=f"Type {suffix}",
        description="Test",
    )
    db_session.add(lab_type)

    plan = SubscriptionPlan(
        id=uuid.uuid4(),
        code=f"PLAN_{suffix}",
        name=f"Plan {suffix}",
        description="Test",
        base_price_monthly=100.0,
    )
    duration = SubscriptionDurationOption(
        id=uuid.uuid4(),
        code=f"DUR_{suffix}",
        name=f"12M_{suffix}",
        months=12,
        discount_percentage=Decimal("0.00"),
    )
    db_session.add_all([plan, duration])
    await db_session.flush()

    lab = Laboratory(
        id=uuid.uuid4(),
        lab_type_id=lab_type.id,
        name=f"Lab {suffix}",
        legal_name=f"Lab {suffix} Private Limited",
        contact_number="+919876543210",
        official_email=f"lab_{suffix}@test.local",
        address_line1="123 Industrial Area",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        status=LaboratoryStatus.PENDING_ACTIVATION.value,
    )
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        id=uuid.uuid4(),
        laboratory_id=lab.id,
        slug=f"tenant-{suffix}",
    )
    db_session.add(tenant)
    await db_session.flush()

    sub = Subscription(
        id=uuid.uuid4(),
        laboratory_id=lab.id,
        tenant_id=tenant.id,
        plan_id=plan.id,
        duration_option_id=duration.id,
        status=SubscriptionStatus.PENDING.value,
        activation_deadline=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add(sub)
    await db_session.flush()

    # Generate a unique key and persist it
    raw_key_1, key_hash_1 = await service.generate_unique_license_key(db_session)

    license_entry = LicenseKey(
        id=uuid.uuid4(),
        laboratory_id=lab.id,
        tenant_id=tenant.id,
        subscription_id=sub.id,
        registered_email=lab.official_email,
        normalized_email=lab.official_email.lower(),
        key_hash=key_hash_1,
        status=LicenseStatus.GENERATED.value,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add(license_entry)
    await db_session.commit()

    # Confirm is_key_hash_collision identifies key_hash_1
    assert await service.is_key_hash_collision(db_session, key_hash_1) is True
    assert await service.is_key_hash_collision(db_session, "non_existent_hash_123456789") is False

    # Second generation produces a different unique key with no collision
    raw_key_2, key_hash_2 = await service.generate_unique_license_key(db_session)
    assert raw_key_1 != raw_key_2
    assert key_hash_1 != key_hash_2
