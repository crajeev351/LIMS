"""FastAPI Router for Module 6 Part L6.6: Job Card Generation & Lifecycle Management.

Endpoints:
- POST /api/v1/lab/job-cards/generate: Generate job cards by grouping mode & date
- GET  /api/v1/lab/job-cards: List job cards with filters & pagination
- GET  /api/v1/lab/job-cards/{job_card_id}: Complete job card detail with items and history
- POST /api/v1/lab/job-cards/{job_card_id}/acknowledge: Technician acknowledgment
- POST /api/v1/lab/job-cards/{job_card_id}/cancel: Cancel job card with reason audit
- GET  /api/v1/lab/job-cards/{job_card_id}/print: Printable job card sheet with reprint tracking
- POST /api/v1/lab/job-cards/batch/daily: Execute daily scheduled batch generation
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.scheduling.job_card_schemas import (
    JobCardCancelRequest,
    JobCardGenerateRequest,
    JobCardGenerateResponse,
    JobCardListResponse,
    JobCardPrintPayload,
    JobCardResponse,
)
from app.modules.scheduling.job_card_service import JobCardService

__test__ = False

job_card_router = APIRouter(
    prefix="/lab/job-cards",
    tags=["Job Cards (Module 6)"],
)


@job_card_router.post(
    "/generate",
    response_model=JobCardGenerateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Job Cards",
)
async def generate_job_cards(
    payload: JobCardGenerateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardGenerateResponse:
    """Generates job cards based on selected grouping mode, date, and schedule filters."""
    return await JobCardService.generate_job_cards(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        user_id=user_id,
    )


@job_card_router.get(
    "",
    response_model=JobCardListResponse,
    summary="List Job Cards",
)
async def list_job_cards(
    section_id: uuid.UUID | None = Query(None, description="Filter by section ID"),
    technician_id: uuid.UUID | None = Query(None, description="Filter by technician ID"),
    scheduled_date: date | None = Query(None, description="Filter by scheduled date"),
    status: str | None = Query(None, description="Filter by job card status"),
    grouping_mode: str | None = Query(None, description="Filter by grouping mode"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> JobCardListResponse:
    """Returns paginated list of Job Cards matching query parameters."""
    return await JobCardService.list_job_cards(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        technician_id=technician_id,
        scheduled_date=scheduled_date,
        status=status,
        grouping_mode=grouping_mode,
        limit=limit,
        offset=offset,
    )


@job_card_router.get(
    "/{job_card_id}",
    response_model=JobCardResponse,
    summary="Get Job Card Details",
)
async def get_job_card(
    job_card_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> JobCardResponse:
    """Fetches single Job Card with nested line items and lifecycle history."""
    return await JobCardService.get_job_card(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
    )


@job_card_router.post(
    "/{job_card_id}/acknowledge",
    response_model=JobCardResponse,
    summary="Acknowledge Job Card",
)
async def acknowledge_job_card(
    job_card_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardResponse:
    """Marks job card acknowledged by technician and synchronizes underlying assignments."""
    return await JobCardService.acknowledge_job_card(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
        user_id=user_id,
    )


@job_card_router.post(
    "/{job_card_id}/cancel",
    response_model=JobCardResponse,
    summary="Cancel Job Card",
)
async def cancel_job_card(
    job_card_id: uuid.UUID,
    payload: JobCardCancelRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardResponse:
    """Cancels a job card with mandatory reason code from ReasonCatalogue."""
    return await JobCardService.cancel_job_card(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
        payload=payload,
        user_id=user_id,
    )


@job_card_router.get(
    "/{job_card_id}/print",
    response_model=JobCardPrintPayload,
    summary="Print Job Card Sheet",
)
async def print_job_card(
    job_card_id: uuid.UUID,
    is_reprint: bool = Query(False, description="Explicit reprint flag"),
    reason: str | None = Query(None, description="Reprint justification reason"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardPrintPayload:
    """Compiles printable payload with sample/method/standard traceability and tracks reprint counters."""
    return await JobCardService.print_job_card(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
        user_id=user_id,
        is_reprint=is_reprint,
        reason=reason,
    )


@job_card_router.post(
    "/batch/daily",
    response_model=JobCardGenerateResponse,
    summary="Trigger Daily Job Card Batch",
)
async def trigger_daily_batch(
    target_date: date | None = Query(None, description="Optional target date"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> JobCardGenerateResponse:
    """Invokes the automated daily batch generation routine for tomorrow or specified date."""
    return await JobCardService.generate_daily_batch(
        db=db,
        tenant_id=tenant_id,
        target_date=target_date,
        user_id=user_id,
    )
