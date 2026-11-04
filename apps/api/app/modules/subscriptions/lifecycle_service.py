"""Business Service Layer for Subscription Lifecycle Background Automation.

Handles:
- Expiry enforcement (transitioning ACTIVE -> EXPIRED, logging SubscriptionEvent, evicting cache).
- 30-day and 7-day renewal reminder notifications.
- Complete idempotency and deduplication guarantees against duplicate events and emails.
- Pluggable clock injection for time-travel simulation testing.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.modules.common.enums import (
    ActorType,
    EmailLogStatus,
    SubscriptionEventType,
    SubscriptionStatus,
)
from app.modules.laboratories.models import Laboratory
from app.modules.licenses.models import EmailLog
from app.modules.notifications.email_service import get_email_service
from app.modules.subscriptions.models import Subscription, SubscriptionEvent

logger = logging.getLogger("app.subscriptions.lifecycle")

GATEKEEPER_REDIS_DB = 0


class SubscriptionLifecycleService:
    """Automates subscription expiry transitions and renewal reminder dispatches."""

    async def check_subscription_expiries(
        self,
        db: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Scans active subscriptions and transitions any that passed their end date to EXPIRED.

        Invariants:
        1. Emits an append-only SubscriptionEvent(event_type=EXPIRED, actor_type=SYSTEM).
        2. Immediately invalidates the Redis gatekeeper cache ('tenant:state:{tenant_id}').
        3. Queues an official subscription expired notification email (deduplicated).
        4. Completely idempotent: running repeatedly never duplicates events or emails.
        """
        await set_super_admin_context(db, True)
        effective_now = clock or datetime.now(UTC)

        query = (
            select(Subscription)
            .options(
                selectinload(Subscription.laboratory).selectinload(Laboratory.tenant),
                selectinload(Subscription.laboratory).selectinload(Laboratory.contacts),
                selectinload(Subscription.plan),
            )
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE.value,
                Subscription.end_date.is_not(None),
                Subscription.end_date <= effective_now,
            )
        )
        res = await db.execute(query)
        active_expired_subs = res.scalars().all()

        expired_ids: list[str] = []
        emails_queued: list[str] = []
        redis_client = get_redis_client(db=GATEKEEPER_REDIS_DB)
        email_service = get_email_service()

        for sub in active_expired_subs:
            # 1. Update subscription status
            sub.status = SubscriptionStatus.EXPIRED.value

            # 2. Append SubscriptionEvent
            event = SubscriptionEvent(
                id=uuid.uuid4(),
                subscription_id=sub.id,
                laboratory_id=sub.laboratory_id,
                event_type=SubscriptionEventType.EXPIRED.value,
                previous_status=SubscriptionStatus.ACTIVE.value,
                new_status=SubscriptionStatus.EXPIRED.value,
                effective_date=sub.end_date or effective_now,
                actor_type=ActorType.SYSTEM.value,
                actor_id=None,
                metadata_={
                    "expired_at": effective_now.isoformat(),
                    "end_date": sub.end_date.isoformat() if sub.end_date else None,
                    "simulated_clock": bool(clock),
                },
                created_at=effective_now,
            )
            db.add(event)
            expired_ids.append(str(sub.id))

            # 3. Immediately invalidate Redis gatekeeper cache
            if sub.tenant_id:
                cache_key = f"tenant:state:{str(sub.tenant_id)}"
                try:
                    await redis_client.delete(cache_key)
                except Exception as exc:
                    logger.warning("Failed evicting gatekeeper cache key %s: %s", cache_key, exc)

            # 4. Dispatch Expiry Email Notification (Deduplicated)
            recipient_email = sub.laboratory.official_email
            if not recipient_email and sub.laboratory.contacts:
                primary = next((c for c in sub.laboratory.contacts if c.is_primary), None)
                if primary:
                    recipient_email = primary.email

            if recipient_email:
                # Deduplication check: Has SUBSCRIPTION_EXPIRED email already been logged for this period?
                cutoff = sub.start_date or (effective_now - timedelta(days=365))
                dedup_query = select(EmailLog).where(
                    EmailLog.laboratory_id == sub.laboratory_id,
                    EmailLog.template_name == "SUBSCRIPTION_EXPIRED",
                    EmailLog.created_at >= cutoff,
                )
                existing_email = (await db.execute(dedup_query)).scalars().first()

                if not existing_email:
                    subject, html_content, text_content = (
                        email_service.render_subscription_expired_email(
                            laboratory_name=sub.laboratory.name,
                            plan_name=sub.plan.name if sub.plan else "Standard Tier",
                            expired_at=(sub.end_date or effective_now).strftime(
                                "%Y-%m-%d %H:%M:%S UTC"
                            ),
                        )
                    )
                    email_log = EmailLog(
                        id=uuid.uuid4(),
                        laboratory_id=sub.laboratory_id,
                        tenant_id=sub.tenant_id,
                        recipient_email=recipient_email,
                        template_name="SUBSCRIPTION_EXPIRED",
                        subject=subject,
                        status=EmailLogStatus.QUEUED.value,
                        retry_count=0,
                        created_at=effective_now,
                    )
                    db.add(email_log)
                    await db.flush()

                    from app.modules.notifications.tasks import send_email_task

                    send_email_task.delay(
                        email_log_id_str=str(email_log.id),
                        recipient_email=recipient_email,
                        subject=subject,
                        html_content=html_content,
                        text_content=text_content,
                    )
                    emails_queued.append(str(email_log.id))

        await db.commit()

        logger.info(
            "Subscription expiry check complete at %s: processed %d, expired %d, emails %d",
            effective_now.isoformat(),
            len(active_expired_subs),
            len(expired_ids),
            len(emails_queued),
        )

        return {
            "status": "SUCCESS",
            "effective_clock": effective_now.isoformat(),
            "items_processed": len(active_expired_subs),
            "items_affected": len(expired_ids),
            "expired_subscription_ids": expired_ids,
            "emails_queued": emails_queued,
        }

    async def send_renewal_reminders(
        self,
        db: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Dispatches automated 30-day and 7-day renewal reminder notices for active subscriptions.

        Invariants:
        1. 30-day reminder dispatched when end_date <= clock + 30 days.
        2. 7-day reminder dispatched when end_date <= clock + 7 days.
        3. Strict deduplication: each reminder template is dispatched at most once per billing term.
        """
        await set_super_admin_context(db, True)
        effective_now = clock or datetime.now(UTC)

        # Query all active subscriptions with future end date within 30 days
        window_end = effective_now + timedelta(days=30)
        query = (
            select(Subscription)
            .options(
                selectinload(Subscription.laboratory).selectinload(Laboratory.contacts),
                selectinload(Subscription.plan),
            )
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE.value,
                Subscription.end_date.is_not(None),
                Subscription.end_date > effective_now,
                Subscription.end_date <= window_end,
            )
        )
        res = await db.execute(query)
        upcoming_subs = res.scalars().all()

        reminders_30d_queued: list[str] = []
        reminders_7d_queued: list[str] = []
        email_service = get_email_service()

        for sub in upcoming_subs:
            recipient_email = sub.laboratory.official_email
            if not recipient_email and sub.laboratory.contacts:
                primary = next((c for c in sub.laboratory.contacts if c.is_primary), None)
                if primary:
                    recipient_email = primary.email

            if not recipient_email:
                continue

            days_remaining = max(1, (sub.end_date - effective_now).days)
            cutoff = sub.start_date or (effective_now - timedelta(days=365))

            # 1. Check 7-Day Window (Triggered when <= 7 days remaining)
            if sub.end_date <= effective_now + timedelta(days=7):
                dedup_7d_query = select(EmailLog).where(
                    EmailLog.laboratory_id == sub.laboratory_id,
                    EmailLog.template_name == "RENEWAL_REMINDER_7D",
                    EmailLog.created_at >= cutoff,
                )
                existing_7d = (await db.execute(dedup_7d_query)).scalars().first()

                if not existing_7d:
                    subject, html_content, text_content = (
                        email_service.render_renewal_reminder_email(
                            laboratory_name=sub.laboratory.name,
                            days_remaining=days_remaining,
                            end_date=sub.end_date.strftime("%Y-%m-%d %H:%M:%S UTC"),
                            plan_name=sub.plan.name if sub.plan else "Standard Tier",
                        )
                    )
                    email_log = EmailLog(
                        id=uuid.uuid4(),
                        laboratory_id=sub.laboratory_id,
                        tenant_id=sub.tenant_id,
                        recipient_email=recipient_email,
                        template_name="RENEWAL_REMINDER_7D",
                        subject=subject,
                        status=EmailLogStatus.QUEUED.value,
                        retry_count=0,
                        created_at=effective_now,
                    )
                    db.add(email_log)
                    await db.flush()

                    from app.modules.notifications.tasks import send_email_task

                    send_email_task.delay(
                        email_log_id_str=str(email_log.id),
                        recipient_email=recipient_email,
                        subject=subject,
                        html_content=html_content,
                        text_content=text_content,
                    )
                    reminders_7d_queued.append(str(email_log.id))

            # 2. Check 30-Day Window (Triggered when <= 30 days remaining)
            if sub.end_date <= effective_now + timedelta(days=30):
                dedup_30d_query = select(EmailLog).where(
                    EmailLog.laboratory_id == sub.laboratory_id,
                    EmailLog.template_name == "RENEWAL_REMINDER_30D",
                    EmailLog.created_at >= cutoff,
                )
                existing_30d = (await db.execute(dedup_30d_query)).scalars().first()

                if not existing_30d:
                    subject, html_content, text_content = (
                        email_service.render_renewal_reminder_email(
                            laboratory_name=sub.laboratory.name,
                            days_remaining=days_remaining,
                            end_date=sub.end_date.strftime("%Y-%m-%d %H:%M:%S UTC"),
                            plan_name=sub.plan.name if sub.plan else "Standard Tier",
                        )
                    )
                    email_log = EmailLog(
                        id=uuid.uuid4(),
                        laboratory_id=sub.laboratory_id,
                        tenant_id=sub.tenant_id,
                        recipient_email=recipient_email,
                        template_name="RENEWAL_REMINDER_30D",
                        subject=subject,
                        status=EmailLogStatus.QUEUED.value,
                        retry_count=0,
                        created_at=effective_now,
                    )
                    db.add(email_log)
                    await db.flush()

                    from app.modules.notifications.tasks import send_email_task

                    send_email_task.delay(
                        email_log_id_str=str(email_log.id),
                        recipient_email=recipient_email,
                        subject=subject,
                        html_content=html_content,
                        text_content=text_content,
                    )
                    reminders_30d_queued.append(str(email_log.id))

        await db.commit()

        logger.info(
            "Renewal reminder check complete at %s: upcoming %d, 30d queued %d, 7d queued %d",
            effective_now.isoformat(),
            len(upcoming_subs),
            len(reminders_30d_queued),
            len(reminders_7d_queued),
        )

        return {
            "status": "SUCCESS",
            "effective_clock": effective_now.isoformat(),
            "items_processed": len(upcoming_subs),
            "items_affected": len(reminders_30d_queued) + len(reminders_7d_queued),
            "reminders_30d_queued": reminders_30d_queued,
            "reminders_7d_queued": reminders_7d_queued,
        }


_subscription_lifecycle_service: SubscriptionLifecycleService | None = None


def get_subscription_lifecycle_service() -> SubscriptionLifecycleService:
    """Singleton provider for SubscriptionLifecycleService."""
    global _subscription_lifecycle_service
    if _subscription_lifecycle_service is None:
        _subscription_lifecycle_service = SubscriptionLifecycleService()
    return _subscription_lifecycle_service
