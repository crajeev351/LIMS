"""FastAPI Router for Test Scheduling Engine, Conflict Detection, and Calendar (Spec Section 4).

Endpoints:
- POST /api/v1/lab/schedules: Book a test slot
- GET  /api/v1/lab/schedules: List and filter schedules
- GET  /api/v1/lab/schedules/calendar: Calendar schedule feed (Daily, Weekly, Resource)
- POST /api/v1/lab/schedules/conflicts: Diagnose conflicts before booking
- GET  /api/v1/lab/schedules/{schedule_id}: Schedule details
- POST /api/v1/lab/schedules/{schedule_id}/reschedule: Reschedule with mandatory reason
- POST /api/v1/lab/schedules/{schedule_id}/cancel: Cancel schedule with mandatory reason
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
from app.modules.scheduling.schedule_schemas import (
    CalendarFeedResponse,
    ScheduleConflictCheckRequest,
    ScheduleConflictCheckResponse,
    TestScheduleCancelRequest,
    TestScheduleCreateRequest,
    TestScheduleListResponse,
    TestScheduleRescheduleRequest,
    TestScheduleResponse,
)
from app.modules.scheduling.schedule_service import TestScheduleService

# Prevent pytest from collecting this file as tests
__test__ = False

schedule_router = APIRouter(
    prefix="/lab/schedules",
    tags=["Test Scheduling (Module 6)"],
)


@schedule_router.post(
    "",
    response_model=TestScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Schedule a Test Record Slot",
)
async def create_schedule(
    payload: TestScheduleCreateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestScheduleResponse:
    """Creates a new scheduling booking, reserving equipment and assigning technicians."""
    return await TestScheduleService.create_schedule(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        user_id=user_id,
    )


@schedule_router.get(
    "",
    response_model=TestScheduleListResponse,
    summary="List and Filter Schedules",
)
async def list_schedules(
    section_id: uuid.UUID | None = Query(None, description="Filter by section ID"),
    technician_id: uuid.UUID | None = Query(None, description="Filter by assigned technician"),
    date_from: date | None = Query(None, description="Start date (inclusive)"),
    date_to: date | None = Query(None, description="End date (inclusive)"),
    status: str | None = Query(None, description="Filter by schedule status"),
    priority: str | None = Query(None, description="Filter by priority"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestScheduleListResponse:
    """Lists scheduled slots matching filters."""
    return await TestScheduleService.list_schedules(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        technician_id=technician_id,
        date_from=date_from,
        date_to=date_to,
        status=status,
        priority=priority,
        limit=limit,
        offset=offset,
    )


@schedule_router.get(
    "/calendar",
    response_model=CalendarFeedResponse,
    summary="Get Calendar Schedule Feed",
)
async def get_calendar_feed(
    date_from: date = Query(..., description="Feed start date"),
    date_to: date = Query(..., description="Feed end date"),
    section_id: uuid.UUID | None = Query(None, description="Optional section filter"),
    technician_id: uuid.UUID | None = Query(None, description="Optional technician filter"),
    equipment_id: uuid.UUID | None = Query(None, description="Optional equipment filter"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> CalendarFeedResponse:
    """Returns calendar event objects compatible with full-calendar and timeline components."""
    return await TestScheduleService.get_calendar_feed(
        db=db,
        tenant_id=tenant_id,
        date_from=date_from,
        date_to=date_to,
        section_id=section_id,
        technician_id=technician_id,
        equipment_id=equipment_id,
    )


@schedule_router.post(
    "/conflicts",
    response_model=ScheduleConflictCheckResponse,
    summary="Check Scheduling Conflicts",
)
async def check_conflicts(
    payload: ScheduleConflictCheckRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> ScheduleConflictCheckResponse:
    """Diagnoses equipment, technician, calibration, holiday, and working hour conflicts."""
    return await TestScheduleService.check_conflicts(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        exclude_schedule_id=payload.exclude_schedule_id,
    )


@schedule_router.get(
    "/{schedule_id}",
    response_model=TestScheduleResponse,
    summary="Get Schedule Details",
)
async def get_schedule(
    schedule_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestScheduleResponse:
    """Retrieves full details for a scheduled slot."""
    return await TestScheduleService.get_schedule(
        db=db,
        tenant_id=tenant_id,
        schedule_id=schedule_id,
    )


@schedule_router.post(
    "/{schedule_id}/reschedule",
    response_model=TestScheduleResponse,
    summary="Reschedule Test Slot",
)
async def reschedule_test(
    schedule_id: uuid.UUID,
    payload: TestScheduleRescheduleRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestScheduleResponse:
    """Reschedules test slot with mandatory ReasonCatalogue reference."""
    return await TestScheduleService.reschedule_test(
        db=db,
        tenant_id=tenant_id,
        schedule_id=schedule_id,
        payload=payload,
        user_id=user_id,
    )


@schedule_router.post(
    "/{schedule_id}/cancel",
    response_model=TestScheduleResponse,
    summary="Cancel Test Schedule",
)
async def cancel_schedule(
    schedule_id: uuid.UUID,
    payload: TestScheduleCancelRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestScheduleResponse:
    """Cancels a scheduled test slot, releasing reservations with reason logging."""
    return await TestScheduleService.cancel_schedule(
        db=db,
        tenant_id=tenant_id,
        schedule_id=schedule_id,
        payload=payload,
        user_id=user_id,
    )
