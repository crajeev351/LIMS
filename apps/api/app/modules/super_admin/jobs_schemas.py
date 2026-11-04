"""Pydantic v2 Schemas for Scheduled Job Health, Observability, and Management."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class JobHealthItem(BaseModel):
    """Execution status and performance telemetry for a single scheduled job."""

    job_name: str = Field(description="Unique system identifier for the job")
    display_name: str = Field(description="Human-readable job title")
    description: str = Field(description="Operational summary of job responsibility")
    schedule: str = Field(description="Cron expression or interval schedule")
    queue: str = Field(description="Designated Celery queue")
    status: str = Field(description="Current status (SUCCESS, FAILED, RUNNING, NEVER_RUN)")
    last_run_at: str | None = Field(default=None, description="ISO timestamp of last execution")
    duration_ms: float | None = Field(
        default=None, description="Execution duration in milliseconds"
    )
    items_processed: int = Field(default=0, description="Total entities evaluated in last run")
    items_affected: int = Field(default=0, description="Entities updated or notified in last run")
    consecutive_failures: int = Field(default=0, description="Sequential failed run counter")
    total_runs: int = Field(default=0, description="Cumulative run count")
    total_successes: int = Field(default=0, description="Cumulative success count")
    total_failures: int = Field(default=0, description="Cumulative failure count")
    last_error: str | None = Field(default=None, description="Error message if last run failed")


class JobHealthResponse(BaseModel):
    """Aggregate health status and metrics across all registered background jobs."""

    system_time: str = Field(description="Current platform timestamp (UTC)")
    total_jobs: int = Field(description="Count of all registered background jobs")
    healthy_jobs: int = Field(description="Count of jobs in green / healthy state")
    failing_jobs: int = Field(description="Count of jobs experiencing consecutive failures")
    jobs: list[JobHealthItem] = Field(description="Detailed telemetry per scheduled job")


class JobRunTriggerRequest(BaseModel):
    """Payload to trigger an on-demand scheduled job run with optional simulated clock."""

    simulated_clock: datetime | None = Field(
        default=None,
        description="Optional time-travel UTC clock for date simulation testing",
    )


class JobRunTriggerResponse(BaseModel):
    """Result of triggering an administrative scheduled job execution."""

    job_name: str
    status: str
    message: str
    result: dict[str, Any]
