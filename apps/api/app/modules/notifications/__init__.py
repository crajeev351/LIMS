"""Notifications & Email Dispatch Subsystem."""

from app.modules.notifications.email_service import EmailService, get_email_service
from app.modules.notifications.tasks import send_email_task

__all__ = [
    "EmailService",
    "get_email_service",
    "send_email_task",
]
