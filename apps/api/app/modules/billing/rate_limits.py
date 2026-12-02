"""Configurable Redis Sliding-Window Rate Limiting for Module 9 Financial Routes.

Enforces limits loaded strictly from LaboratoryOperationalSettings / versioned JSON seed
without hardcoded business thresholds. Reuses `SlidingWindowRateLimiter` (Redis DB 3).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.core.exceptions import RateLimitExceededError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.redis.rate_limiter import SlidingWindowRateLimiter
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.configuration.models import LaboratoryOperationalSettings

logger = logging.getLogger("app.billing.rate_limits")

_BUCKET_POLICY_KEY: dict[str, str] = {
    "payments": "payments_per_minute",
    "webhooks": "webhooks_per_minute",
    "exports": "exports_per_minute",
    "statements": "statements_per_minute",
}

_limiter = SlidingWindowRateLimiter()


async def resolve_billing_rate_limit(
    db: AsyncSession,
    tenant_id: uuid.UUID | None,
    bucket: str,
) -> tuple[int, int]:
    """Resolve (max_requests, window_seconds) from tenant custom_settings or versioned seed."""
    catalogue = await load_policies_and_labels_catalogue()
    defaults = dict(catalogue.get("default_rate_limit_policy", {}))
    merged = dict(defaults)

    if tenant_id is not None:
        settings = await db.scalar(
            select(LaboratoryOperationalSettings).where(
                LaboratoryOperationalSettings.tenant_id == tenant_id
            )
        )
        if settings and isinstance(settings.custom_settings, dict):
            override = settings.custom_settings.get("rate_limit_policy")
            if isinstance(override, dict):
                merged.update(override)

    limit_key = _BUCKET_POLICY_KEY[bucket]
    limit_val = int(merged.get(limit_key, 30))
    window_val = int(merged.get("window_seconds", 60))
    return max(1, limit_val), max(1, window_val)


def enforce_billing_rate_limit(bucket: str) -> Callable[..., Awaitable[None]]:
    """FastAPI dependency enforcing configurable sliding-window rate limits per tenant & IP."""
    if bucket not in _BUCKET_POLICY_KEY:
        raise ValueError(f"Unknown billing rate limit bucket: {bucket}")

    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db_session),
    ) -> None:
        tenant_header = request.headers.get("x-tenant-id") or request.query_params.get("tenant_id")
        tenant_uuid: uuid.UUID | None = None
        if tenant_header:
            try:
                tenant_uuid = uuid.UUID(str(tenant_header))
            except ValueError:
                tenant_uuid = None
        if tenant_uuid is None:
            auth_hdr = request.headers.get("authorization", "")
            if auth_hdr.lower().startswith("bearer "):
                raw_tok = auth_hdr[7:].strip()
                try:
                    claims = get_jwt_service().decode_access_token(
                        raw_tok, expected_audience=AUDIENCE_LAB
                    )
                    tid_claim = claims.get("tenant_id")
                    if tid_claim:
                        tenant_uuid = uuid.UUID(str(tid_claim))
                except Exception:
                    tenant_uuid = None

        if tenant_uuid is not None:
            await set_tenant_context(db, tenant_uuid)

        limit, window = await resolve_billing_rate_limit(db, tenant_uuid, bucket)
        client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
            request.client.host if request.client else "unknown"
        )
        key = f"billing:{bucket}:{tenant_uuid or 'anon'}:{client_ip}"
        try:
            res = await _limiter.check(key=key, limit=limit, window_seconds=window)
        except Exception as exc:
            logger.warning("Billing rate limiter unavailable (%s); continuing.", exc)
            return

        if not res.allowed:
            raise RateLimitExceededError(
                f"Rate limit exceeded for '{bucket}' endpoint; retry after {int(res.retry_after_seconds) + 1}s."
            )

    return _dependency
