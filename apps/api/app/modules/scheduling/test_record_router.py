"""FastAPI Router for Test ID Allocation and Test Records Lifecycle Management (Spec Section 3).

Endpoints:
- POST /api/v1/lab/test-records/generate-from-request/{request_id}: Generate test records from confirmed test request
- GET  /api/v1/lab/test-records: List and filter test records with pagination
- GET  /api/v1/lab/test-records/{record_id}: Full detail view with pinned version snapshots and specimen links
- POST /api/v1/lab/test-records/{record_id}/status: Advance workflow state with reason checking
- POST /api/v1/lab/test-records/{record_id}/retest: Create a retest linked to parent with inherited pins
- GET  /api/v1/lab/test-records/{record_id}/history: Immutable status audit timeline
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.scheduling.test_record_schemas import (
    TestRecordListResponse,
    TestRecordResponse,
    TestRecordRetestRequest,
    TestRecordStatusUpdateRequest,
    TestStatusHistoryResponse,
)
from app.modules.scheduling.test_record_service import TestRecordService

# Prevent pytest from collecting this file as tests
__test__ = False

test_record_router = APIRouter(
    prefix="/lab/test-records",
    tags=["Test Records (Module 6)"],
)


@test_record_router.post(
    "/generate-from-request/{request_id}",
    response_model=list[TestRecordResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Generate Test Records from Confirmed Test Request",
)
async def generate_records_from_request(
    request_id: uuid.UUID,
    priority: str | None = Query(None, description="Optional override priority"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> list[TestRecordResponse]:
    """Generates immutable TestRecords with unique Test IDs, specimen mapping, and version pins."""
    return await TestRecordService.generate_records_from_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        user_id=user_id,
        priority=priority,
    )


@test_record_router.get(
    "",
    response_model=TestRecordListResponse,
    summary="List and filter test records",
)
async def list_test_records(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: str | None = Query(
        None, description="Filter by status (e.g. CREATED, SCHEDULED, IN_PROGRESS)"
    ),
    section_id: uuid.UUID | None = Query(None, description="Filter by laboratory section"),
    priority: str | None = Query(None, description="Filter by priority (e.g. NORMAL, URGENT)"),
    inward_id: uuid.UUID | None = Query(None, description="Filter by inward consignment"),
    search: str | None = Query(None, description="Search Test ID number"),
    start_date: datetime | None = Query(None, description="Filter from creation date"),
    end_date: datetime | None = Query(None, description="Filter to creation date"),
) -> TestRecordListResponse:
    """Retrieves paginated test records with multi-parameter filtering."""
    return await TestRecordService.list_test_records(
        db=db,
        tenant_id=tenant_id,
        page=page,
        page_size=size,
        status=status,
        section_id=section_id,
        priority=priority,
        inward_id=inward_id,
        search=search,
        start_date=start_date,
        end_date=end_date,
    )


@test_record_router.get(
    "/{record_id}",
    response_model=TestRecordResponse,
    summary="Get single test record detail",
)
async def get_test_record(
    record_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestRecordResponse:
    """Retrieves a single test record with specimen associations and immutable version pins."""
    return await TestRecordService.get_test_record(
        db=db,
        tenant_id=tenant_id,
        record_id=record_id,
    )


@test_record_router.post(
    "/{record_id}/status",
    response_model=TestRecordResponse,
    summary="Advance test record workflow status",
)
async def update_test_record_status(
    record_id: uuid.UUID,
    payload: TestRecordStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRecordResponse:
    """Validates and advances the state of a test record, checking reason requirements."""
    return await TestRecordService.update_test_record_status(
        db=db,
        tenant_id=tenant_id,
        record_id=record_id,
        payload=payload,
        user_id=user_id,
    )


@test_record_router.post(
    "/{record_id}/retest",
    response_model=TestRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Retest Record linked to parent",
)
async def create_retest(
    record_id: uuid.UUID,
    payload: TestRecordRetestRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRecordResponse:
    """Creates a new test record marked as a retest, inheriting parent version pins."""
    return await TestRecordService.create_retest(
        db=db,
        tenant_id=tenant_id,
        parent_test_id=record_id,
        payload=payload,
        user_id=user_id,
    )


@test_record_router.get(
    "/{record_id}/history",
    response_model=list[TestStatusHistoryResponse],
    summary="Get test record status transition history",
)
async def get_test_record_history(
    record_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[TestStatusHistoryResponse]:
    """Retrieves the chronological audit log of all status transitions for a test record."""
    return await TestRecordService.get_test_record_history(
        db=db,
        tenant_id=tenant_id,
        record_id=record_id,
    )
