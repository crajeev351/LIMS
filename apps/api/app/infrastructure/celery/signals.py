"""Celery Signal Handlers for Structured Logging and Correlation ID Propagation."""

import logging
from typing import Any

from celery.signals import task_failure, task_postrun, task_prerun

from app.core.logging import REQUEST_ID_CTX, generate_request_id, redact_sensitive_data

logger = logging.getLogger("app.celery.signals")


@task_prerun.connect
def on_task_prerun(
    task_id: str,
    task: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    **_kwargs: Any,
) -> None:
    """Binds incoming correlation ID or generates a new one for asynchronous execution."""
    headers = getattr(task.request, "headers", None) or {}
    correlation_id = (
        headers.get("correlation_id") or headers.get("request_id") or generate_request_id()
    )
    REQUEST_ID_CTX.set(correlation_id)

    sanitized_kwargs = redact_sensitive_data(kwargs)
    logger.info(
        "Celery task starting: %s (id: %s, queue: %s)",
        task.name,
        task_id,
        getattr(task.request, "delivery_info", {}).get("routing_key", "unknown"),
        extra={
            "task_id": task_id,
            "task_name": task.name,
            "correlation_id": correlation_id,
            "task_kwargs": sanitized_kwargs,
        },
    )


@task_postrun.connect
def on_task_postrun(
    task_id: str,
    task: Any,
    retval: Any,
    state: str,
    **_kwargs: Any,
) -> None:
    """Emits structured log when a task completes execution."""
    logger.info(
        "Celery task finished: %s (id: %s, state: %s)",
        task.name,
        task_id,
        state,
        extra={
            "task_id": task_id,
            "task_name": task.name,
            "state": state,
        },
    )


@task_failure.connect
def on_task_failure(
    task_id: str,
    exception: Exception,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    traceback: Any,
    einfo: Any,
    **_kwargs: Any,
) -> None:
    """Captures and logs task execution failures without leaking sensitive arguments."""
    sanitized_kwargs = redact_sensitive_data(kwargs)
    logger.error(
        "Celery task failed: %s (id: %s) -> %s",
        _kwargs.get("sender", "unknown"),
        task_id,
        str(exception),
        exc_info=exception,
        extra={
            "task_id": task_id,
            "error_type": type(exception).__name__,
            "error_message": str(exception),
            "task_kwargs": sanitized_kwargs,
        },
    )
