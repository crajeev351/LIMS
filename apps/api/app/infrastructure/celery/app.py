"""Celery Application Instance and Queue Configuration.

Dedicated Application Queues:
- default: General operational background tasks.
- reports: Heavy analytical PDF/Excel report generation.
- notifications: Transactional emails, SMS alerts, and webhooks.
- billing: Subscription renewals, payment processing, invoice generation.
- ai: Machine learning inference and AI assisted validation.
- scheduled: Periodic recurring tasks driven by Celery Beat.
"""

from celery import Celery
from celery.schedules import crontab
from kombu import Queue

from app.core.config import get_settings
from app.infrastructure.celery import signals  # noqa: F401 - Register signal hooks
from app.infrastructure.celery.tasks import register_tasks


def create_celery_app() -> Celery:
    """Creates and configures the Celery application instance."""
    settings = get_settings()

    broker = settings.celery_broker_url.get_secret_value()
    backend = settings.celery_result_backend.get_secret_value()

    app = Celery("lims_tasks", broker=broker, backend=backend)

    # 1. Queue Definitions
    queues = (
        Queue("default", routing_key="default"),
        Queue("reports", routing_key="reports"),
        Queue("notifications", routing_key="notifications"),
        Queue("billing", routing_key="billing"),
        Queue("ai", routing_key="ai"),
        Queue("scheduled", routing_key="scheduled"),
    )

    # 2. Strict Queue Routing
    task_routes = {
        "app.infrastructure.celery.tasks.heartbeat_default": {"queue": "default"},
        "app.infrastructure.celery.tasks.heartbeat_reports": {"queue": "reports"},
        "app.infrastructure.celery.tasks.heartbeat_notifications": {"queue": "notifications"},
        "app.infrastructure.celery.tasks.heartbeat_billing": {"queue": "billing"},
        "app.infrastructure.celery.tasks.heartbeat_ai": {"queue": "ai"},
        "app.infrastructure.celery.tasks.heartbeat_scheduled": {"queue": "scheduled"},
        "subscriptions.check_expiries": {"queue": "scheduled"},
        "subscriptions.send_renewal_reminders": {"queue": "scheduled"},
        "licenses.check_activation_deadlines": {"queue": "scheduled"},
        "licenses.send_activation_deadline_reminders": {"queue": "scheduled"},
        "users.process_invitation_expiry": {"queue": "scheduled"},
        "users.send_invitation_reminders": {"queue": "scheduled"},
        "users.cleanup_idle_sessions": {"queue": "scheduled"},
        "users.send_suspension_notice": {"queue": "notifications"},
        "equipment.check_calibration_expiries": {"queue": "scheduled"},
        "equipment.send_calibration_reminders": {"queue": "scheduled"},
        "scheduling.generate_daily_job_cards": {"queue": "scheduled"},
        "scheduling.check_overdue_schedules": {"queue": "scheduled"},
        "scheduling.send_upcoming_deadline_reminders": {"queue": "scheduled"},
        "scheduling.sync_calibration_lockout": {"queue": "scheduled"},
        "notifications.send_email": {"queue": "notifications"},
        "notifications.escalate_overdue_workflows": {"queue": "scheduled"},
        "reports.notify_report_event": {"queue": "notifications"},
        "billing.check_quotation_expiries": {"queue": "billing"},
        "billing.send_overdue_reminders": {"queue": "billing"},
        "billing.reconcile_gateway_webhooks": {"queue": "billing"},
        "billing.send_monthly_closing_summary": {"queue": "billing"},
    }

    # 3. Beat Schedule (Periodic lifecycle and heartbeat execution)
    beat_schedule = {
        "heartbeat-default-every-5m": {
            "task": "app.infrastructure.celery.tasks.heartbeat_default",
            "schedule": 300.0,
        },
        "heartbeat-scheduled-every-5m": {
            "task": "app.infrastructure.celery.tasks.heartbeat_scheduled",
            "schedule": 300.0,
        },
        "subscriptions-check-expiries-hourly": {
            "task": "subscriptions.check_expiries",
            "schedule": 3600.0,
        },
        "subscriptions-send-renewal-reminders-daily": {
            "task": "subscriptions.send_renewal_reminders",
            "schedule": 86400.0,
        },
        "licenses-check-activation-deadlines-hourly": {
            "task": "licenses.check_activation_deadlines",
            "schedule": 3600.0,
        },
        "licenses-send-activation-reminders-daily": {
            "task": "licenses.send_activation_deadline_reminders",
            "schedule": 86400.0,
        },
        "users-process-invitation-expiry-hourly": {
            "task": "users.process_invitation_expiry",
            "schedule": 3600.0,
        },
        "users-send-invitation-reminders-daily": {
            "task": "users.send_invitation_reminders",
            "schedule": 86400.0,
        },
        "users-cleanup-idle-sessions-every-15m": {
            "task": "users.cleanup_idle_sessions",
            "schedule": 900.0,
        },
        "equipment-check-calibration-expiries-daily": {
            "task": "equipment.check_calibration_expiries",
            "schedule": 86400.0,
        },
        "equipment-send-calibration-reminders-daily": {
            "task": "equipment.send_calibration_reminders",
            "schedule": 86400.0,
        },
        "scheduling-generate-daily-job-cards-daily": {
            "task": "scheduling.generate_daily_job_cards",
            "schedule": 86400.0,
        },
        "scheduling-check-overdue-schedules-hourly": {
            "task": "scheduling.check_overdue_schedules",
            "schedule": 3600.0,
        },
        "scheduling-send-upcoming-deadline-reminders-every-2h": {
            "task": "scheduling.send_upcoming_deadline_reminders",
            "schedule": 7200.0,
        },
        "scheduling-sync-calibration-lockout-daily": {
            "task": "scheduling.sync_calibration_lockout",
            "schedule": 86400.0,
        },
        "notifications-escalate-overdue-workflows-hourly": {
            "task": "notifications.escalate_overdue_workflows",
            "schedule": 3600.0,
        },
        "billing-check-quotation-expiries-daily": {
            "task": "billing.check_quotation_expiries",
            "schedule": 86400.0,
        },
        "billing-send-overdue-reminders-daily": {
            "task": "billing.send_overdue_reminders",
            "schedule": 86400.0,
        },
        "billing-reconcile-gateway-webhooks-hourly": {
            "task": "billing.reconcile_gateway_webhooks",
            "schedule": 3600.0,
        },
        "billing-send-monthly-closing-summary": {
            "task": "billing.send_monthly_closing_summary",
            "schedule": crontab(day_of_month="1", hour="6", minute="0"),
        },
    }

    # 4. Celery Invariants & Execution Hardening
    app.conf.update(
        timezone="UTC",
        enable_utc=True,
        task_default_queue="default",
        task_queues=queues,
        task_routes=task_routes,
        beat_schedule=beat_schedule,
        # Resilience & Fault-Tolerance Invariants
        task_acks_late=True,  # Acknowledge only after successful completion
        task_reject_on_worker_lost=True,  # Re-queue task if worker process crashes
        worker_prefetch_multiplier=1,  # 1 task per worker concurrency slot
        task_time_limit=300,  # 5 minutes hard kill limit
        task_soft_time_limit=240,  # 4 minutes soft timeout raising SoftTimeLimitExceeded
        result_expires=86400,  # 24-hour result expiration
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
    )

    if settings.celery_task_always_eager:
        app.conf.update(
            task_always_eager=True,
            task_eager_propagates=True,
        )

    # Register standard tasks
    register_tasks(app)

    return app


celery_app = create_celery_app()

# Import task modules to ensure task registration with Celery application
import app.modules.billing.automation_tasks  # noqa: E402, F401
import app.modules.notifications.tasks  # noqa: E402, F401
import app.modules.scheduling.automation_tasks  # noqa: E402, F401
import app.modules.subscriptions.lifecycle_tasks  # noqa: E402, F401
