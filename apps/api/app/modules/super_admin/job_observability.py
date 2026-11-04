"""Job Observability, Metrics Tracking, and Health Monitoring for Scheduled Tasks."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.infrastructure.redis.client import get_redis_client

logger = logging.getLogger("app.jobs.observability")

REDIS_JOBS_DB = 0
KEY_REGISTERED_JOBS = "platform:jobs:registered"
KEY_JOB_LAST_RUN_PREFIX = "platform:jobs"


class JobObservabilityService:
    """Manages scheduled background task health, execution telemetry, and failure tracking."""

    @staticmethod
    def _get_redis():
        return get_redis_client(db=REDIS_JOBS_DB)

    async def register_job(
        self,
        job_name: str,
        display_name: str,
        schedule: str,
        description: str,
        queue: str = "scheduled",
    ) -> None:
        """Registers metadata for a known scheduled platform job."""
        redis_client = self._get_redis()
        meta = {
            "job_name": job_name,
            "display_name": display_name,
            "schedule": schedule,
            "description": description,
            "queue": queue,
        }
        await redis_client.sadd(KEY_REGISTERED_JOBS, job_name)
        await redis_client.set(f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:meta", json.dumps(meta))

    async def record_execution_start(self, job_name: str) -> None:
        """Records the beginning of a job execution."""
        redis_client = self._get_redis()
        now_iso = datetime.now(UTC).isoformat()
        await redis_client.hset(
            f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:state",
            mapping={"current_status": "RUNNING", "started_at": now_iso},
        )

    async def record_execution_completion(
        self,
        job_name: str,
        status: str,
        duration_ms: float,
        items_processed: int = 0,
        items_affected: int = 0,
        error: str | None = None,
        clock_simulated: str | None = None,
    ) -> dict[str, Any]:
        """Records completion telemetry for a scheduled job and updates its health profile."""
        redis_client = self._get_redis()
        now_iso = datetime.now(UTC).isoformat()

        # Read previous consecutive failures
        prev_data_raw = await redis_client.get(f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:last_run")
        prev_failures = 0
        total_runs = 0
        total_successes = 0
        total_failures = 0

        if prev_data_raw:
            try:
                prev_data = json.loads(prev_data_raw)
                prev_failures = prev_data.get("consecutive_failures", 0)
                total_runs = prev_data.get("total_runs", 0)
                total_successes = prev_data.get("total_successes", 0)
                total_failures = prev_data.get("total_failures", 0)
            except Exception as exc:
                logger.debug("Failed parsing previous last_run json for '%s': %s", job_name, exc)

        total_runs += 1
        if status == "SUCCESS":
            consecutive_failures = 0
            total_successes += 1
        else:
            consecutive_failures = prev_failures + 1
            total_failures += 1
            logger.error(
                "[SCHEDULED_JOB_FAILURE] Job '%s' failed (consecutive failures: %d): %s",
                job_name,
                consecutive_failures,
                error,
            )

        run_record = {
            "job_name": job_name,
            "status": status,
            "last_run_at": now_iso,
            "duration_ms": round(duration_ms, 2),
            "items_processed": items_processed,
            "items_affected": items_affected,
            "consecutive_failures": consecutive_failures,
            "total_runs": total_runs,
            "total_successes": total_successes,
            "total_failures": total_failures,
            "last_error": error,
            "clock_simulated": clock_simulated,
        }

        # Update last run entry and history
        await redis_client.set(
            f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:last_run",
            json.dumps(run_record),
        )
        await redis_client.lpush(
            f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:history",
            json.dumps(run_record),
        )
        await redis_client.ltrim(f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:history", 0, 49)

        # Clear running state
        await redis_client.hset(
            f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:state",
            mapping={"current_status": status, "completed_at": now_iso},
        )

        return run_record

    async def get_job_health_summary(self) -> dict[str, Any]:
        """Aggregates status, metrics, and health across all registered scheduled jobs."""
        redis_client = self._get_redis()
        job_names = await redis_client.smembers(KEY_REGISTERED_JOBS)

        jobs_list: list[dict[str, Any]] = []
        healthy_count = 0
        failing_count = 0

        for j_name in sorted(job_names):
            meta_raw = await redis_client.get(f"{KEY_JOB_LAST_RUN_PREFIX}:{j_name}:meta")
            last_run_raw = await redis_client.get(f"{KEY_JOB_LAST_RUN_PREFIX}:{j_name}:last_run")
            state_raw = await redis_client.hgetall(f"{KEY_JOB_LAST_RUN_PREFIX}:{j_name}:state")

            meta = json.loads(meta_raw) if meta_raw else {"job_name": j_name}
            last_run = json.loads(last_run_raw) if last_run_raw else {}

            consecutive_failures = last_run.get("consecutive_failures", 0)
            status = state_raw.get("current_status", last_run.get("status", "NEVER_RUN"))

            if consecutive_failures > 0 or status == "FAILED":
                failing_count += 1
            else:
                healthy_count += 1

            jobs_list.append(
                {
                    "job_name": j_name,
                    "display_name": meta.get("display_name", j_name),
                    "description": meta.get("description", ""),
                    "schedule": meta.get("schedule", "Periodic"),
                    "queue": meta.get("queue", "scheduled"),
                    "status": status,
                    "last_run_at": last_run.get("last_run_at"),
                    "duration_ms": last_run.get("duration_ms"),
                    "items_processed": last_run.get("items_processed", 0),
                    "items_affected": last_run.get("items_affected", 0),
                    "consecutive_failures": consecutive_failures,
                    "total_runs": last_run.get("total_runs", 0),
                    "total_successes": last_run.get("total_successes", 0),
                    "total_failures": last_run.get("total_failures", 0),
                    "last_error": last_run.get("last_error"),
                }
            )

        return {
            "system_time": datetime.now(UTC).isoformat(),
            "total_jobs": len(jobs_list),
            "healthy_jobs": healthy_count,
            "failing_jobs": failing_count,
            "jobs": jobs_list,
        }

    async def get_job_history(self, job_name: str, limit: int = 10) -> list[dict[str, Any]]:
        """Returns the recent execution history records for a specific scheduled job."""
        redis_client = self._get_redis()
        history_raw = await redis_client.lrange(
            f"{KEY_JOB_LAST_RUN_PREFIX}:{job_name}:history", 0, limit - 1
        )
        history = []
        for item in history_raw:
            try:
                history.append(json.loads(item))
            except Exception as exc:
                logger.debug("Failed parsing previous last_run json for '%s': %s", job_name, exc)
        return history


_job_observability_service: JobObservabilityService | None = None


def get_job_observability_service() -> JobObservabilityService:
    """Singleton provider for JobObservabilityService."""
    global _job_observability_service
    if _job_observability_service is None:
        _job_observability_service = JobObservabilityService()
    return _job_observability_service
