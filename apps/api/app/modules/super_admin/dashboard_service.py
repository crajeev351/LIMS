"""Domain Service for Super Admin Dashboard Aggregations, Caching & Telemetry."""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.modules.common.enums import (
    LicenseStatus,
    PaymentStatus,
    SubscriptionStatus,
)
from app.modules.laboratories.models import Laboratory
from app.modules.licenses.models import LicenseKey
from app.modules.platform.models import AuditLog
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionTransaction,
)
from app.modules.super_admin.dashboard_schemas import (
    RecentActivityItem,
    SuperAdminDashboardResponse,
)

logger = logging.getLogger("app.super_admin.dashboard")

DASHBOARD_CACHE_KEY = "cache:super_admin:dashboard"
DASHBOARD_CACHE_TTL_SECONDS = 30  # 30-second TTL to balance freshness with query load


class SuperAdminDashboardService:
    """Computes and caches platform-wide aggregate indicators for the Super Admin dashboard."""

    def __init__(self, cache_db: int = 0) -> None:
        self.cache_db = cache_db

    def _get_redis(self):
        return get_redis_client(db=self.cache_db)

    async def invalidate_dashboard_cache(self) -> None:
        """Evicts cached dashboard telemetry."""
        try:
            redis = self._get_redis()
            await redis.delete(DASHBOARD_CACHE_KEY)
            logger.debug("Super Admin dashboard cache invalidated")
        except Exception as exc:
            logger.warning("Failed to invalidate dashboard cache: %s", exc)

    async def get_dashboard_metrics(
        self,
        db: AsyncSession,
        bypass_cache: bool = False,
    ) -> SuperAdminDashboardResponse:
        """Retrieves dashboard aggregates, serving from Redis cache if valid."""
        redis = self._get_redis()

        # 1. Check Redis Cache
        if not bypass_cache:
            try:
                cached_json = await redis.get(DASHBOARD_CACHE_KEY)
                if cached_json:
                    data = json.loads(cached_json)
                    return SuperAdminDashboardResponse.model_validate(data)
            except Exception as exc:
                logger.warning("Dashboard cache read error (falling back to database): %s", exc)

        # 2. Database Computation with Super Admin Context
        await set_super_admin_context(db, True)
        now_utc = datetime.now(UTC)

        # Aggregate A: Total Laboratories
        total_labs_res = await db.execute(select(func.count(Laboratory.id)))
        total_labs = total_labs_res.scalar() or 0

        # Aggregate B: Active Licenses (Redeemed)
        active_licenses_res = await db.execute(
            select(func.count(LicenseKey.id)).where(
                LicenseKey.status == LicenseStatus.REDEEMED.value
            )
        )
        active_licenses = active_licenses_res.scalar() or 0

        # Aggregate C: Subscriptions Expiring Soon (Within 30 Days)
        window_end = now_utc + timedelta(days=30)
        expiring_res = await db.execute(
            select(func.count(Subscription.id)).where(
                Subscription.status == SubscriptionStatus.ACTIVE.value,
                Subscription.end_date.is_not(None),
                Subscription.end_date > now_utc,
                Subscription.end_date <= window_end,
            )
        )
        expiring_soon = expiring_res.scalar() or 0

        # Aggregate D: Payments Pending Count
        pending_payments_res = await db.execute(
            select(func.count(SubscriptionTransaction.id)).where(
                SubscriptionTransaction.payment_status == PaymentStatus.PENDING.value
            )
        )
        payments_pending_count = pending_payments_res.scalar() or 0

        # Aggregate E: Outstanding Amount (Sum of PENDING transaction total amounts)
        outstanding_sum_res = await db.execute(
            select(func.sum(SubscriptionTransaction.total_amount)).where(
                SubscriptionTransaction.payment_status == PaymentStatus.PENDING.value
            )
        )
        raw_outstanding = outstanding_sum_res.scalar()
        outstanding_amount = (
            f"{Decimal(raw_outstanding):.2f}" if raw_outstanding is not None else "0.00"
        )

        # Aggregate F: Recent Platform Activity (Latest 15 Audit Logs with Laboratory details)
        recent_query = (
            select(AuditLog, Laboratory.name)
            .outerjoin(Laboratory, AuditLog.laboratory_id == Laboratory.id)
            .order_by(AuditLog.created_at.desc())
            .limit(15)
        )
        recent_rows = (await db.execute(recent_query)).all()

        recent_items: list[RecentActivityItem] = []
        for audit_log, lab_name in recent_rows:
            description = (
                audit_log.details.get("message")
                if isinstance(audit_log.details, dict) and "message" in audit_log.details
                else f"Operation {audit_log.action} executed on {audit_log.entity_type}"
            )
            recent_items.append(
                RecentActivityItem(
                    id=str(audit_log.id),
                    action=audit_log.action,
                    description=description,
                    created_at=audit_log.created_at,
                    actor_type=audit_log.actor_type,
                    laboratory_name=lab_name,
                    metadata=audit_log.details if isinstance(audit_log.details, dict) else None,
                )
            )

        response = SuperAdminDashboardResponse(
            total_laboratories=total_labs,
            active_licenses=active_licenses,
            expiring_soon=expiring_soon,
            payments_pending_count=payments_pending_count,
            outstanding_amount=outstanding_amount,
            recent_activity=recent_items,
            cached_at=now_utc,
        )

        # 3. Store in Redis Cache
        try:
            serialized = response.model_dump_json()
            await redis.set(
                DASHBOARD_CACHE_KEY,
                serialized,
                ex=DASHBOARD_CACHE_TTL_SECONDS,
            )
        except Exception as exc:
            logger.warning("Failed to store dashboard metrics in Redis cache: %s", exc)

        return response


_dashboard_service = SuperAdminDashboardService()


def get_dashboard_service() -> SuperAdminDashboardService:
    """Returns singleton instance of SuperAdminDashboardService."""
    return _dashboard_service
