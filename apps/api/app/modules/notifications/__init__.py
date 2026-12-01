"""Notifications, Escalation & Email Dispatch Subsystem."""

from app.modules.notifications.email_service import EmailService, get_email_service
from app.modules.notifications.models import EscalationLog, InAppNotification

__all__ = [
    "EmailService",
    "EscalationLog",
    "InAppNotification",
    "get_email_service",
]
