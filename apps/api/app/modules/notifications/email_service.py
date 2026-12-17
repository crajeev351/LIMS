"""Email Dispatch and Template Rendering Service.

Implements:
- Jinja2 template rendering with strict HTML auto-escaping.
- SMTP delivery supporting standard STARTTLS, SSL, and local Mailpit relay.
- Database auditing in `email_logs` with zero-leak error summaries.
- Safe operational logging without exposing full secrets or keys.
"""

import logging
import smtplib
import uuid
from datetime import UTC, datetime
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, make_msgid
from pathlib import Path

import jinja2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.modules.common.enums import EmailLogStatus
from app.modules.licenses.models import EmailLog

logger = logging.getLogger("app.notifications")

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class EmailService:
    """Service handling template rendering, delivery logging, and SMTP dispatch."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.jinja_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
            autoescape=jinja2.select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def render_activation_email(
        self,
        laboratory_name: str,
        registered_email: str,
        formatted_key: str,
        activation_deadline: str | None = None,
        activation_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the standard Laboratory Activation Email (Spec Section 5.1).

        Returns:
            Tuple of (subject, html_content, text_content).
        """
        subject = f"Action Required: Laboratory Activation Key for {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "registered_email": registered_email,
            "formatted_key": formatted_key,
            "activation_deadline": activation_deadline,
            "activation_url": activation_url or self.settings.activation_portal_url,
        }

        html_template = self.jinja_env.get_template("activation_email.html")
        text_template = self.jinja_env.get_template("activation_email.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_instructions_email(
        self,
        laboratory_name: str,
        registered_email: str,
        activation_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the companion activation instructions email."""
        subject = f"Activation Instructions for {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "registered_email": registered_email,
            "activation_url": activation_url or self.settings.activation_portal_url,
        }

        html_template = self.jinja_env.get_template("activation_instructions.html")
        text_template = self.jinja_env.get_template("activation_instructions.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_activation_otp_email(
        self,
        otp_code: str,
        valid_minutes: int = 10,
    ) -> tuple[str, str, str]:
        """Renders the single-use OTP challenge verification email."""
        subject = "Your Laboratory Activation Verification Code"
        context = {
            "otp_code": otp_code,
            "valid_minutes": valid_minutes,
        }

        html_template = self.jinja_env.get_template("activation_otp.html")
        text_template = self.jinja_env.get_template("activation_otp.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_welcome_email(
        self,
        laboratory_name: str,
        registered_email: str,
        start_date: str,
        end_date: str,
        admin_name: str | None = None,
        login_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the welcome email following successful laboratory activation."""
        subject = f"Welcome to Imperium LIMS — Activation Complete for {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "registered_email": registered_email,
            "start_date": start_date,
            "end_date": end_date,
            "admin_name": admin_name or "Administrator",
            "login_url": login_url or f"{self.settings.lab_portal_url.rstrip('/')}/lab/login",
        }

        html_template = self.jinja_env.get_template("welcome_email.html")
        text_template = self.jinja_env.get_template("welcome_email.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_password_reset_email(
        self,
        recipient_email: str,
        otp_code: str,
        valid_minutes: int = 15,
    ) -> tuple[str, str, str]:
        """Renders the password reset verification email."""
        subject = "Reset Your Imperium LIMS Password"
        context = {
            "recipient_email": recipient_email,
            "otp_code": otp_code,
            "valid_minutes": valid_minutes,
        }

        html_template = self.jinja_env.get_template("password_reset.html")
        text_template = self.jinja_env.get_template("password_reset.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_lab_suspended_email(
        self,
        laboratory_name: str,
        reason: str,
        suspended_at: str,
    ) -> tuple[str, str, str]:
        """Renders the laboratory suspension notice email."""
        subject = f"Urgent: Laboratory Access Suspended - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "reason": reason,
            "suspended_at": suspended_at,
        }

        html_template = self.jinja_env.get_template("lab_suspended.html")
        text_template = self.jinja_env.get_template("lab_suspended.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_lab_reactivated_email(
        self,
        laboratory_name: str,
        reactivated_at: str,
        login_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the laboratory reactivation notification email."""
        subject = f"Notice: Laboratory Access Reinstated - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "reactivated_at": reactivated_at,
            "login_url": login_url or self.settings.lab_portal_url,
        }

        html_template = self.jinja_env.get_template("lab_reactivated.html")
        text_template = self.jinja_env.get_template("lab_reactivated.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_identity_recovery_otp_email(
        self,
        laboratory_name: str,
        new_email: str,
        otp_code: str,
        valid_minutes: int = 15,
    ) -> tuple[str, str, str]:
        """Renders the identity recovery verification OTP email."""
        subject = f"Verification Code for Administrator Identity Recovery - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "new_email": new_email,
            "otp_code": otp_code,
            "valid_minutes": valid_minutes,
        }

        html_template = self.jinja_env.get_template("identity_recovery_otp.html")
        text_template = self.jinja_env.get_template("identity_recovery_otp.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_identity_recovery_complete_email(
        self,
        laboratory_name: str,
        new_email: str,
        old_email: str | None = None,
        updated_at: str | None = None,
        completed_at: str | None = None,
        login_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the identity recovery completion notification email."""
        effective_updated_at = updated_at or completed_at or ""
        subject = f"Administrator Email Re-Bound - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "old_email": old_email or "",
            "new_email": new_email,
            "updated_at": effective_updated_at,
            "login_url": login_url or self.settings.lab_portal_url,
        }

        html_template = self.jinja_env.get_template("identity_recovery_complete.html")
        text_template = self.jinja_env.get_template("identity_recovery_complete.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_employee_invitation_email(
        self,
        laboratory_name: str,
        invitation_url: str,
        expires_at: str,
        designation: str | None = None,
        personal_message: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the employee onboarding invitation email."""
        subject = f"Invitation to join {laboratory_name} on Imperium LIMS"
        context = {
            "laboratory_name": laboratory_name,
            "invitation_url": invitation_url,
            "expires_at": expires_at,
            "designation": designation,
            "personal_message": personal_message,
        }

        html_template = self.jinja_env.get_template("employee_invitation.html")
        text_template = self.jinja_env.get_template("employee_invitation.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_customer_portal_invitation_email(
        self,
        laboratory_name: str,
        customer_name: str,
        customer_code: str,
        contact_name: str,
        activation_url: str,
        expires_at: str,
        invitation_type: str = "ONBOARDING",
        personal_message: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the customer portal onboarding / password setup invitation email."""
        subject = (
            f"Reset Your Customer Portal Password - {laboratory_name}"
            if invitation_type == "PASSWORD_RESET"
            else f"Your Customer Portal Login Access for {laboratory_name}"
        )
        context = {
            "laboratory_name": laboratory_name,
            "customer_name": customer_name,
            "customer_code": customer_code,
            "contact_name": contact_name,
            "activation_url": activation_url,
            "expires_at": expires_at,
            "invitation_type": invitation_type,
            "personal_message": personal_message,
        }

        html_template = self.jinja_env.get_template("customer_portal_invitation.html")
        text_template = self.jinja_env.get_template("customer_portal_invitation.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_payment_confirmation_email(
        self,
        laboratory_name: str,
        transaction_id: str,
        transaction_type: str,
        total_amount: str,
        currency: str = "INR",
        payment_method: str | None = None,
        payment_reference: str | None = None,
        payment_date: str | None = None,
        balance_due: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the payment received confirmation email."""
        subject = f"Payment Received Confirmation - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "transaction_id": transaction_id,
            "transaction_type": transaction_type,
            "total_amount": total_amount,
            "currency": currency,
            "payment_method": payment_method,
            "payment_reference": payment_reference,
            "payment_date": payment_date,
            "balance_due": balance_due,
        }

        html_template = self.jinja_env.get_template("payment_confirmation.html")
        text_template = self.jinja_env.get_template("payment_confirmation.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_renewal_confirmation_email(
        self,
        laboratory_name: str,
        plan_name: str,
        duration_label: str,
        new_end_date: str,
        reactivated: bool = False,
        login_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the subscription renewal confirmation email."""
        subject = f"Subscription Renewal Confirmation - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "plan_name": plan_name,
            "duration_label": duration_label,
            "new_end_date": new_end_date,
            "reactivated": reactivated,
            "login_url": login_url or self.settings.lab_portal_url,
        }

        html_template = self.jinja_env.get_template("renewal_confirmation.html")
        text_template = self.jinja_env.get_template("renewal_confirmation.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_subscription_expired_email(
        self,
        laboratory_name: str,
        plan_name: str,
        expired_at: str,
        renewal_contact_url: str | None = None,
        support_email: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the subscription expiration notice email."""
        subject = f"Notice: Laboratory Subscription Expired - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "plan_name": plan_name,
            "expired_at": expired_at,
            "renewal_contact_url": renewal_contact_url
            or f"{self.settings.lab_portal_url.rstrip('/')}/lab/subscription-expired",
            "support_email": support_email or "support@imperiumofficial.in",
        }

        html_template = self.jinja_env.get_template("subscription_expired.html")
        text_template = self.jinja_env.get_template("subscription_expired.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_renewal_reminder_email(
        self,
        laboratory_name: str,
        days_remaining: int,
        end_date: str,
        plan_name: str,
        renewal_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the subscription renewal reminder email (30-day or 7-day)."""
        subject = (
            f"Subscription Renewal Reminder — {days_remaining} Days Remaining: {laboratory_name}"
        )
        context = {
            "laboratory_name": laboratory_name,
            "days_remaining": days_remaining,
            "end_date": end_date,
            "plan_name": plan_name,
            "renewal_url": renewal_url
            or f"{self.settings.lab_portal_url.rstrip('/')}/lab/dashboard",
        }

        html_template = self.jinja_env.get_template("renewal_reminder.html")
        text_template = self.jinja_env.get_template("renewal_reminder.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_activation_deadline_reminder_email(
        self,
        laboratory_name: str,
        deadline_date: str,
        registered_email: str,
        activation_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the activation deadline reminder email for unredeemed single-use keys."""
        subject = f"Action Required: Laboratory Activation Deadline Approaching - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "deadline_date": deadline_date,
            "registered_email": registered_email,
            "activation_url": activation_url
            or f"{self.settings.lab_portal_url.rstrip('/')}/lab/activate",
        }

        html_template = self.jinja_env.get_template("activation_deadline_reminder.html")
        text_template = self.jinja_env.get_template("activation_deadline_reminder.txt")

        html_content = html_template.render(**context)
        text_content = text_template.render(**context)

        return subject, html_content, text_content

    def render_payment_receipt_html(
        self,
        receipt_number: str,
        payment_date: str,
        payment_status: str,
        laboratory_name: str,
        legal_name: str | None,
        gst_number: str | None,
        pan_number: str | None,
        official_email: str | None,
        contact_number: str | None,
        transaction_id: str,
        transaction_type: str,
        payment_method: str | None,
        payment_reference: str | None,
        recorded_by_admin: str | None,
        description: str,
        notes: str | None,
        currency: str,
        amount: str,
        discount_amount: str,
        tax_amount: str,
        total_amount: str,
    ) -> str:
        """Renders the official payment receipt HTML document."""
        context = {
            "receipt_number": receipt_number,
            "payment_date": payment_date,
            "payment_status": payment_status,
            "laboratory_name": laboratory_name,
            "legal_name": legal_name,
            "gst_number": gst_number,
            "pan_number": pan_number,
            "official_email": official_email,
            "contact_number": contact_number,
            "transaction_id": transaction_id,
            "transaction_type": transaction_type,
            "payment_method": payment_method,
            "payment_reference": payment_reference,
            "recorded_by_admin": recorded_by_admin,
            "description": description,
            "notes": notes,
            "currency": currency,
            "amount": amount,
            "discount_amount": discount_amount,
            "tax_amount": tax_amount,
            "total_amount": total_amount,
        }
        html_template = self.jinja_env.get_template("payment_receipt.html")
        return html_template.render(**context)

    def render_report_ready_email(
        self,
        customer_name: str,
        laboratory_name: str,
        report_number: str,
        ulr_number: str,
        version_number: int,
        released_at: str,
        pdf_hash_sha256: str,
        portal_url: str,
        verify_url: str,
        sample_code: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders the customer notification email when a signed test report is released (L8.11)."""
        subject = f"Test Report Ready: {report_number} ({ulr_number}) - {laboratory_name}"
        context = {
            "customer_name": customer_name,
            "laboratory_name": laboratory_name,
            "report_number": report_number,
            "ulr_number": ulr_number,
            "version_number": version_number,
            "released_at": released_at,
            "pdf_hash_sha256": pdf_hash_sha256,
            "portal_url": portal_url,
            "verify_url": verify_url,
            "sample_code": sample_code,
        }
        html_template = self.jinja_env.get_template("report_ready.html")
        text_template = self.jinja_env.get_template("report_ready.txt")
        return subject, html_template.render(**context), text_template.render(**context)

    def render_workflow_notification_email(
        self,
        laboratory_name: str,
        title: str,
        message: str,
        event_code: str,
        severity: str,
        entity_type: str,
        entity_reference: str,
        action_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders internal workflow alert emails for lab staff (L8.12)."""
        subject = f"[{severity}] {title} - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "title": title,
            "message": message,
            "event_code": event_code,
            "severity": severity,
            "entity_type": entity_type,
            "entity_reference": entity_reference,
            "action_url": action_url,
        }
        html_template = self.jinja_env.get_template("workflow_notification.html")
        text_template = self.jinja_env.get_template("workflow_notification.txt")
        return subject, html_template.render(**context), text_template.render(**context)

    def render_sla_escalation_email(
        self,
        laboratory_name: str,
        escalation_level: str,
        stage_label: str,
        entity_reference: str,
        current_status: str,
        threshold_hours: int,
        elapsed_hours: float,
        escalated_to_role: str,
        action_url: str | None = None,
    ) -> tuple[str, str, str]:
        """Renders SLA breach escalation emails for Section Head / QM / Lab Director (L8.12)."""
        subject = f"SLA Escalation ({escalation_level}): Overdue {stage_label} [{entity_reference}] - {laboratory_name}"
        context = {
            "laboratory_name": laboratory_name,
            "escalation_level": escalation_level,
            "stage_label": stage_label,
            "entity_reference": entity_reference,
            "current_status": current_status,
            "threshold_hours": threshold_hours,
            "elapsed_hours": round(elapsed_hours, 1),
            "escalated_to_role": escalated_to_role,
            "action_url": action_url,
        }
        html_template = self.jinja_env.get_template("sla_escalation.html")
        text_template = self.jinja_env.get_template("sla_escalation.txt")
        return subject, html_template.render(**context), text_template.render(**context)

    def send_smtp_email(
        self,
        recipient_email: str,
        subject: str,
        html_content: str,
        text_content: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> str:
        """Synchronously transmits an email via configured SMTP relay.

        Supports:
        - Mailpit dev container (port 1025).
        - Explicit STARTTLS or direct SSL.
        - Optional binary attachments as (filename, data, mime_subtype).
        - Returns upstream message ID.

        Raises:
            Exception: If connection, authentication, or transmission fails.
        """
        alt_part = MIMEMultipart("alternative")
        alt_part.attach(MIMEText(text_content, "plain", "utf-8"))
        alt_part.attach(MIMEText(html_content, "html", "utf-8"))

        if attachments:
            msg: MIMEMultipart = MIMEMultipart("mixed")
            msg.attach(alt_part)
            for filename, data, mime_subtype in attachments:
                att = MIMEApplication(data, _subtype=mime_subtype or "octet-stream")
                att.add_header("Content-Disposition", "attachment", filename=filename)
                msg.attach(att)
        else:
            msg = alt_part

        msg["Subject"] = Header(subject, "utf-8")
        from_display = formataddr((self.settings.smtp_from_name, self.settings.smtp_from_email))
        msg["From"] = from_display
        msg["To"] = recipient_email
        message_id = make_msgid(domain="imperiumofficial.in")
        msg["Message-ID"] = message_id

        host = self.settings.smtp_host
        port = self.settings.smtp_port
        user = self.settings.smtp_user
        password = self.settings.smtp_password.get_secret_value()

        if self.settings.smtp_use_ssl:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=15)
        else:
            server = smtplib.SMTP(host, port, timeout=15)

        try:
            if not self.settings.smtp_use_ssl and self.settings.smtp_use_tls:
                # Attempt STARTTLS only if announced by server
                try:
                    server.starttls()
                except smtplib.SMTPNotSupportedError:
                    logger.debug(
                        "SMTP server does not support STARTTLS (e.g. Mailpit), proceeding unencrypted."
                    )

            if user and password:
                server.login(user, password)

            server.sendmail(self.settings.smtp_from_email, [recipient_email], msg.as_string())
            logger.info(
                "Email delivered via SMTP to %s [Message-ID: %s]", recipient_email, message_id
            )
            return message_id
        finally:
            try:
                server.quit()
            except Exception:  # noqa: S110
                pass

    async def create_email_log(
        self,
        session: AsyncSession,
        recipient_email: str,
        template_name: str,
        subject: str,
        laboratory_id: uuid.UUID | None = None,
        tenant_id: uuid.UUID | None = None,
    ) -> EmailLog:
        """Inserts an initial queued record into `email_logs`."""
        email_log = EmailLog(
            recipient_email=recipient_email,
            template_name=template_name,
            subject=subject,
            laboratory_id=laboratory_id,
            tenant_id=tenant_id,
            status=EmailLogStatus.QUEUED.value,
            retry_count=0,
        )
        session.add(email_log)
        await session.flush()
        return email_log

    async def mark_email_sent(
        self,
        session: AsyncSession,
        email_log_id: uuid.UUID,
        provider_message_id: str,
    ) -> None:
        """Updates email log status to SENT."""
        log = await session.get(EmailLog, email_log_id)
        if log:
            log.status = EmailLogStatus.SENT.value
            log.sent_at = datetime.now(UTC)
            log.provider_message_id = provider_message_id
            await session.commit()

    async def mark_email_failed(
        self,
        session: AsyncSession,
        email_log_id: uuid.UUID,
        error_message: str,
    ) -> None:
        """Updates email log status to FAILED with sanitized error summary."""
        log = await session.get(EmailLog, email_log_id)
        if log:
            log.status = EmailLogStatus.FAILED.value
            log.error_message = error_message[:950]
            log.retry_count += 1
            await session.commit()

    async def get_email_logs_for_laboratory(
        self,
        session: AsyncSession,
        laboratory_id: uuid.UUID,
    ) -> list[EmailLog]:
        """Queries email communication history for a specific laboratory."""
        stmt = (
            select(EmailLog)
            .where(EmailLog.laboratory_id == laboratory_id)
            .order_by(EmailLog.created_at.desc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())


_email_service: EmailService | None = None


def get_email_service(settings=None) -> EmailService:
    """Returns singleton instance of EmailService.

    If settings is provided and no service exists yet, creates a new service with those settings.
    If a service already exists, returns it (settings parameter is ignored).
    """
    global _email_service
    if _email_service is None:
        _email_service = EmailService(settings=settings)
    return _email_service


def reset_email_service() -> None:
    """Resets the email service singleton (for testing purposes)."""
    global _email_service
    _email_service = None
