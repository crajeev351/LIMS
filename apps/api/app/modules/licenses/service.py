"""Laboratory License Key Management Service.

Handles collision detection against historical key hashes, unique key issuance,
and safe diagnostic masking.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    generate_16_digit_license_key,
    normalize_license_key,
)
from app.modules.licenses.models import LicenseKey

logger = logging.getLogger("app.licenses")


def mask_license_key(raw_key: str) -> str:
    """Masks a license key for safe operational logging (e.g. 'XXXX-XXXX-XXXX-1234')."""
    try:
        cleaned = normalize_license_key(raw_key)
        return f"XXXX-XXXX-XXXX-{cleaned[-4:]}"
    except ValueError:
        return "XXXX-XXXX-XXXX-XXXX"


class LicenseService:
    """High-level service for license key generation and verifier collision checks."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def is_key_hash_collision(
        self,
        session: AsyncSession,
        key_hash: str,
    ) -> bool:
        """Checks if a generated key verifier hash already exists in the database.

        Args:
            session: Active database session.
            key_hash: 64-character HMAC-SHA256 hash.

        Returns:
            True if key_hash already exists, False otherwise.
        """
        stmt = select(LicenseKey.id).where(LicenseKey.key_hash == key_hash).limit(1)
        result = await session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def generate_unique_license_key(
        self,
        session: AsyncSession,
        pepper_version: str | None = None,
        max_retries: int = 5,
    ) -> tuple[str, str]:
        """Generates an unguessable 16-digit license key guaranteed to have zero verifier hash collisions.

        Args:
            session: Active database session.
            pepper_version: Optional specific pepper version to use for hashing.
            max_retries: Max collision retry attempts before error.

        Returns:
            Tuple of (raw_16_digit_key, 64_char_key_hash).

        Raises:
            RuntimeError: If collision retry threshold is exceeded.
        """
        for attempt in range(1, max_retries + 1):
            raw_key = generate_16_digit_license_key()
            key_hash = compute_license_key_hash(
                raw_key=raw_key,
                pepper_version=pepper_version,
                settings=self.settings,
            )

            is_duplicate = await self.is_key_hash_collision(session, key_hash)
            if not is_duplicate:
                logger.info(
                    "Generated unique license key verifier (attempt %d). Prefix: %s",
                    attempt,
                    raw_key[:4],
                )
                return raw_key, key_hash

            logger.warning(
                "License key hash collision detected on attempt %d. Regenerating...",
                attempt,
            )

        raise RuntimeError(f"Failed to generate unique license key after {max_retries} attempts.")


_license_service: LicenseService | None = None


def get_license_service(settings: Settings | None = None) -> LicenseService:
    """Returns singleton LicenseService instance."""
    global _license_service
    if _license_service is None or settings is not None:
        _license_service = LicenseService(settings=settings)
    return _license_service
