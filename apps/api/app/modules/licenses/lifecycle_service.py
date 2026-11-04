"""Business Service Layer for License Key Lifecycle Background Automation.

Handles:
- Expiration of unredeemed single-use activation keys after activation deadline passes.
- Automated reminder notices dispatched to registered administrator email as deadline approaches.
- Complete idempotency and deduplication guarantees against duplicate emails.
- Pluggable clock injection for time-travel simulation testing.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import (
    EmailLogStatus,
    LicenseStatus,
)
from app.modules.laboratories.models import Laboratory
from app.modules.licenses.models import EmailLog, LicenseKey
from app.modules.notifications.email_service import get_email_service

logger = logging.getLogger("app.licenses.lifecycle")


class LicenseLifecycleService:
    """Automates unredeemed license key expiration and activation deadline reminder notices."""

    async def check_license_activation_deadlines(
        self,
        db: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Scans unredeemed license keys and transitions any past expires_at cutoff to EXPIRED.

        Invariants:
        1. Keys in GENERATED or SENT status past their deadline transition to EXPIRED.
        2. Redeemed or Revoked keys are NEVER modified.
        3. Completely idempotent: running repeatedly finds 0 remaining keys.
        """
        await set_super_admin_context(db, True)
        effective_now = clock or datetime.now(UTC)

        query = select(LicenseKey).where(
            LicenseKey.status.in_([LicenseStatus.GENERATED.value, LicenseStatus.SENT.value]),
            LicenseKey.expires_at <= effective_now,
        )
        res = await db.execute(query)
        expired_keys = res.scalars().all()

        expired_ids: list[str] = []
        for key in expired_keys:
            key.status = LicenseStatus.EXPIRED.value
            expired_ids.append(str(key.id))

        await db.commit()

        logger.info(
            "License activation deadline check complete at %s: processed %d, expired %d",
            effective_now.isoformat(),
            len(expired_keys),
            len(expired_ids),
        )

        return {
            "status": "SUCCESS",
            "effective_clock": effective_now.isoformat(),
            "items_processed": len(expired_keys),
            "items_affected": len(expired_ids),
            "expired_license_ids": expired_ids,
        }

    async def send_activation_deadline_reminders(
        self,
        db: AsyncSession,
        clock: datetime | None = None,
        days_ahead: int = 3,
    ) -> dict[str, Any]:
        """Sends reminder emails for unredeemed activation keys approaching their deadline cutoff.

        Invariants:
        1. Targets keys in GENERATED or SENT status with expires_at within days_ahead.
        2. Deduplicated: dispatches at most one activation deadline reminder per key lifecycle.
        """
        await set_super_admin_context(db, True)
        effective_now = clock or datetime.now(UTC)
        window_end = effective_now + timedelta(days=days_ahead)

        query = (
            select(LicenseKey, Laboratory.name)
            .join(Laboratory, LicenseKey.laboratory_id == Laboratory.id)
            .where(
                LicenseKey.status.in_([LicenseStatus.GENERATED.value, LicenseStatus.SENT.value]),
                LicenseKey.expires_at > effective_now,
                LicenseKey.expires_at <= window_end,
            )
        )
        res = await db.execute(query)
        upcoming_keys = res.all()

        reminders_queued: list[str] = []
        email_service = get_email_service()

        for key, lab_name in upcoming_keys:
            # Deduplication check: Has an ACTIVATION_DEADLINE_REMINDER email already been queued?
            dedup_query = select(EmailLog).where(
                EmailLog.recipient_email == key.registered_email,
                EmailLog.template_name == "ACTIVATION_DEADLINE_REMINDER",
                EmailLog.created_at >= key.issued_at,
            )
            existing_email = (await db.execute(dedup_query)).scalars().first()

            if not existing_email:
                lab_display_name = lab_name or "Laboratory"
                deadline_str = key.expires_at.strftime("%Y-%m-%d %H:%M:%S UTC")

                subject, html_content, text_content = (
                    email_service.render_activation_deadline_reminder_email(
                        laboratory_name=lab_display_name,
                        deadline_date=deadline_str,
                        registered_email=key.registered_email,
                    )
                )

                email_log = EmailLog(
                    id=uuid.uuid4(),
                    laboratory_id=key.laboratory_id,
                    tenant_id=key.tenant_id,
                    recipient_email=key.registered_email,
                    template_name="ACTIVATION_DEADLINE_REMINDER",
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
                    recipient_email=key.registered_email,
                    subject=subject,
                    html_content=html_content,
                    text_content=text_content,
                )
                reminders_queued.append(str(email_log.id))

        await db.commit()

        logger.info(
            "Activation deadline reminder check complete at %s: upcoming %d, reminders queued %d",
            effective_now.isoformat(),
            len(upcoming_keys),
            len(reminders_queued),
        )

        return {
            "status": "SUCCESS",
            "effective_clock": effective_now.isoformat(),
            "items_processed": len(upcoming_keys),
            "items_affected": len(reminders_queued),
            "reminders_queued": reminders_queued,
        }


_license_lifecycle_service: LicenseLifecycleService | None = None


def get_license_lifecycle_service() -> LicenseLifecycleService:
    """Singleton provider for LicenseLifecycleService."""
    global _license_lifecycle_service
    if _license_lifecycle_service is None:
        _license_lifecycle_service = LicenseLifecycleService()
    return _license_lifecycle_service
