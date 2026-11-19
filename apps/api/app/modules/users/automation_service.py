"""Automated Background Services for Invitation Lifecycles, Reminders, and Session Eviction."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import InvitationStatus, MembershipStatus
from app.modules.laboratories.models import Laboratory
from app.modules.notifications.email_service import EmailService
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LabSecurityPolicy,
    UserInvitation,
    UserSession,
    UserTenantMembership,
)

logger = logging.getLogger("app.users.automation")


class UserAutomationService:
    """Orchestrates scheduled automation jobs for employee lifecycle and session hygiene."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.email_service = EmailService(self.settings)

    # --------------------------------------------------------------------------
    # 1. Process Invitation Expiries
    # --------------------------------------------------------------------------
    async def process_invitation_expiries(
        self,
        session: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Scans for past-deadline pending invitations, marks them EXPIRED, and deactivates invited memberships."""
        await set_super_admin_context(session, True)
        now = clock or datetime.now(UTC)

        query = select(UserInvitation).where(
            UserInvitation.status == InvitationStatus.PENDING.value,
            UserInvitation.expires_at < now,
        )
        expired_invitations = (await session.execute(query)).scalars().all()

        items_affected = 0
        for inv in expired_invitations:
            inv.status = InvitationStatus.EXPIRED.value
            items_affected += 1

            # Update associated membership if still in INVITED state
            mem = (
                await session.execute(
                    select(UserTenantMembership).where(
                        UserTenantMembership.id == inv.membership_id,
                        UserTenantMembership.status == MembershipStatus.INVITED.value,
                    )
                )
            ).scalar_one_or_none()

            if mem:
                mem.status = MembershipStatus.INVITATION_EXPIRED.value

            audit = AccessAuditLog(
                tenant_id=inv.tenant_id,
                actor_user_id=None,
                actor_name="SYSTEM_SCHEDULER",
                target_membership_id=inv.membership_id,
                target_user_name=inv.email,
                event_type="INVITATION_EXPIRED",
                details={
                    "invitation_id": str(inv.id),
                    "expired_at_cutoff": inv.expires_at.isoformat(),
                    "processed_at": now.isoformat(),
                },
            )
            session.add(audit)

        await session.commit()
        logger.info(
            "Processed invitation expiries: %d processed, %d expired.",
            len(expired_invitations),
            items_affected,
        )
        return {"items_processed": len(expired_invitations), "items_affected": items_affected}

    # --------------------------------------------------------------------------
    # 2. Send Invitation Expiration Reminders (Within 24 Hours of Expiry)
    # --------------------------------------------------------------------------
    async def send_invitation_reminders(
        self,
        session: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Dispatches automated reminder emails to prospective employees with invitations expiring in < 24h."""
        await set_super_admin_context(session, True)
        now = clock or datetime.now(UTC)
        reminder_window = now + timedelta(hours=24)

        query = select(UserInvitation).where(
            UserInvitation.status == InvitationStatus.PENDING.value,
            UserInvitation.expires_at > now,
            UserInvitation.expires_at <= reminder_window,
        )
        pending_invitations = (await session.execute(query)).scalars().all()

        items_affected = 0
        for inv in pending_invitations:
            meta = dict(inv.invitation_metadata or {})
            if meta.get("reminder_sent"):
                continue

            lab = (
                await session.execute(select(Laboratory).where(Laboratory.id == inv.laboratory_id))
            ).scalar_one_or_none()
            lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

            expires_str = inv.expires_at.strftime("%Y-%m-%d %H:%M UTC")
            invitation_url = f"{self.settings.lab_portal_url}/invitations/accept"

            try:
                subject, html_body, text_body = self.email_service.render_employee_invitation_email(
                    laboratory_name=lab_name,
                    invitation_url=invitation_url,
                    expires_at=expires_str,
                    designation=meta.get("designation"),
                    personal_message="Reminder: Your onboarding invitation is scheduled to expire in less than 24 hours.",
                )
                self.email_service.send_smtp_email(
                    recipient_email=inv.email,
                    subject=f"Urgent Reminder: {subject}",
                    html_content=html_body,
                    text_content=text_body,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed sending invitation reminder to %s: %s", inv.email, exc)

            meta["reminder_sent"] = True
            meta["reminder_sent_at"] = now.isoformat()
            inv.invitation_metadata = meta
            items_affected += 1

        await session.commit()
        return {"items_processed": len(pending_invitations), "items_affected": items_affected}

    # --------------------------------------------------------------------------
    # 3. Cleanup Idle and Expired Sessions
    # --------------------------------------------------------------------------
    async def cleanup_idle_sessions(
        self,
        session: AsyncSession,
        clock: datetime | None = None,
    ) -> dict[str, Any]:
        """Evicts expired and inactive browser/device sessions according to tenant idle timeout policies."""
        await set_super_admin_context(session, True)
        now = clock or datetime.now(UTC)

        # Batch load active sessions
        sessions = (
            (await session.execute(select(UserSession).where(UserSession.is_active.is_(True))))
            .scalars()
            .all()
        )

        # Cache policies by tenant
        policy_cache: dict[uuid.UUID, int] = {}

        items_affected = 0
        for s in sessions:
            # 1. Absolute expiration check
            if s.expires_at < now:
                s.is_active = False
                items_affected += 1
                continue

            # 2. Inactivity idle timeout check
            if s.tenant_id not in policy_cache:
                policy = (
                    await session.execute(
                        select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == s.tenant_id)
                    )
                ).scalar_one_or_none()
                policy_cache[s.tenant_id] = policy.session_idle_timeout_minutes if policy else 60

            timeout_minutes = policy_cache[s.tenant_id]
            if timeout_minutes and timeout_minutes > 0:
                idle_cutoff = now - timedelta(minutes=timeout_minutes)
                if s.last_activity_at < idle_cutoff:
                    s.is_active = False
                    items_affected += 1

        await session.commit()
        logger.info(
            "Cleaned up idle sessions: %d evaluated, %d evicted.",
            len(sessions),
            items_affected,
        )
        return {"items_processed": len(sessions), "items_affected": items_affected}

    # --------------------------------------------------------------------------
    # 4. Suspension & Reactivation Notice Dispatch
    # --------------------------------------------------------------------------
    async def send_suspension_notice(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        is_suspended: bool,
        reason: str | None = None,
    ) -> bool:
        """Dispatches an email alert to the employee notifying them of an administrative status change."""
        await set_super_admin_context(session, True)

        mem = (
            await session.execute(
                select(UserTenantMembership).where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not mem:
            return False

        prof = (
            await session.execute(
                select(EmployeeProfile).where(EmployeeProfile.membership_id == mem.id)
            )
        ).scalar_one_or_none()

        if not prof:
            return False

        lab = (
            await session.execute(select(Laboratory).where(Laboratory.id == mem.laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

        status_text = "Suspended" if is_suspended else "Reactivated"
        subject = f"Account Notice: Your account has been {status_text} - {lab_name}"
        reason_text = f"\nReason: {reason}" if reason else ""

        body = (
            f"Hello {prof.full_name},\n\n"
            f"This is an automated notification from {lab_name} on the Imperium LIMS platform.\n"
            f"Your employee account status has been updated to: {status_text.upper()}.{reason_text}\n\n"
            f"If you believe this is in error, please contact your laboratory administrator.\n\n"
            f"Imperium Official Team"
        )

        try:
            self.email_service.send_smtp_email(
                recipient_email=prof.official_email,
                subject=subject,
                html_content=f"<pre style='font-family: Arial, sans-serif;'>{body}</pre>",
                text_content=body,
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed sending suspension notice to %s: %s", prof.official_email, exc)
            return False


_automation_service: UserAutomationService | None = None


def get_user_automation_service() -> UserAutomationService:
    global _automation_service
    if _automation_service is None:
        _automation_service = UserAutomationService()
    return _automation_service
