"""FastAPI Router for Test Request Management (Spec Section 2).

Endpoints:
- GET  /api/v1/lab/test-requests: Paginated and filtered test requests
- POST /api/v1/lab/test-requests/from-inward/{inward_id}: Idempotent conversion from accepted inward
- GET  /api/v1/lab/test-requests/{request_id}: Full detail view with lines, suitability, and methods
- POST /api/v1/lab/test-requests/{request_id}/verify: Technical review & section allocation (-> UNDER_REVIEW)
- POST /api/v1/lab/test-requests/{request_id}/confirm: Confirm suitable items (-> CONFIRMED / PARTIALLY_CONFIRMED)
- POST /api/v1/lab/test-requests/{request_id}/hold: Place request on hold with reason catalogue
- POST /api/v1/lab/test-requests/{request_id}/reject: Reject request with reason catalogue
- POST /api/v1/lab/test-requests/{request_id}/amend: Controlled amendment tracking (ISO 17025 Cl 7.1)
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
from app.core.exceptions import ForbiddenError
from app.modules.scheduling.test_request_schemas import (
    TestRequestAmendRequest,
    TestRequestConfirmRequest,
    TestRequestDispatchRequest,
    TestRequestDispatchResponse,
    TestRequestHoldRequest,
    TestRequestListResponse,
    TestRequestRejectRequest,
    TestRequestResponse,
    TestRequestVerifyRequest,
)
from app.modules.scheduling.test_request_service import TestRequestService

test_request_router = APIRouter(
    prefix="/lab/test-requests",
    tags=["Test Requests (Module 6)"],
)


@test_request_router.get(
    "",
    response_model=TestRequestListResponse,
    summary="List and filter test requests",
)
async def list_test_requests(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None, description="Filter by status (e.g. PENDING, CONFIRMED)"),
    section_id: uuid.UUID | None = Query(None, description="Filter by laboratory section"),
    search: str | None = Query(None, description="Search request or inward number"),
    start_date: date | None = Query(None, description="Filter from creation date"),
    end_date: date | None = Query(None, description="Filter to creation date"),
) -> TestRequestListResponse:
    """Retrieves paginated test requests with multi-parameter filtering."""
    return await TestRequestService.list_test_requests(
        db=db,
        tenant_id=tenant_id,
        page=page,
        size=size,
        status=status,
        section_id=section_id,
        search=search,
        start_date=start_date,
        end_date=end_date,
    )


@test_request_router.post(
    "/from-inward/{inward_id}",
    response_model=TestRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create or retrieve Test Request from accepted inward consignment",
)
async def create_from_inward(
    inward_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Idempotently generates a TestRequest header and items from accepted inward samples."""
    req = await TestRequestService.create_from_inward(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
        created_by_id=user_id,
    )
    return await TestRequestService.get_test_request(db, tenant_id, req.id)


@test_request_router.get(
    "/{request_id}",
    response_model=TestRequestResponse,
    summary="Get test request by ID with line items and verification status",
)
async def get_test_request(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestRequestResponse:
    """Retrieves comprehensive test request details."""
    return await TestRequestService.get_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
    )


@test_request_router.post(
    "/{request_id}/verify",
    response_model=TestRequestResponse,
    summary="Perform technical verification and allocate testing sections",
)
async def verify_test_request(
    request_id: uuid.UUID,
    payload: TestRequestVerifyRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Transitions status towards review, confirms method suitability and allocates sections."""
    return await TestRequestService.verify_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )


@test_request_router.post(
    "/{request_id}/confirm",
    response_model=TestRequestResponse,
    summary="Confirm test request items (CONFIRMED or PARTIALLY_CONFIRMED)",
)
async def confirm_test_request(
    request_id: uuid.UUID,
    payload: TestRequestConfirmRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Finalizes verification and confirms requested tests for downstream scheduling."""
    return await TestRequestService.confirm_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )


@test_request_router.post(
    "/{request_id}/hold",
    response_model=TestRequestResponse,
    summary="Place test request on hold with reason catalogue code",
)
async def put_on_hold(
    request_id: uuid.UUID,
    payload: TestRequestHoldRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Places request on hold pending clarification from customer or Technical Manager."""
    return await TestRequestService.put_on_hold(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )


@test_request_router.post(
    "/{request_id}/reject",
    response_model=TestRequestResponse,
    summary="Reject test request with reason catalogue code",
)
async def reject_test_request(
    request_id: uuid.UUID,
    payload: TestRequestRejectRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Rejects test request due to sample inadequacy, capability limits or documentation defect."""
    return await TestRequestService.reject_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )


@test_request_router.post(
    "/{request_id}/amend",
    response_model=TestRequestResponse,
    summary="Controlled amendment of requested tests (ISO 17025 Cl 7.1)",
)
async def amend_test_request(
    request_id: uuid.UUID,
    payload: TestRequestAmendRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestResponse:
    """Applies formal revision to requested tests, preserving immutable historical snapshots."""
    return await TestRequestService.amend_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )


@test_request_router.post(
    "/{request_id}/dispatch",
    response_model=TestRequestDispatchResponse,
    status_code=status.HTTP_200_OK,
    summary="One-Click Admin Dispatch: Verify, Confirm, Schedule, Sample Handover & Generate Job Card",
)
async def dispatch_test_request(
    request_id: uuid.UUID,
    payload: TestRequestDispatchRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestRequestDispatchResponse:
    """Streamlined workflow endpoint allowing Lab Admin to accept, schedule, and assign a technician in one step."""
    from app.modules.testing_execution.service import ExecutionService

    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Lab Administrators or Technical/Quality Managers can dispatch test requests."
        )
    return await TestRequestService.dispatch_test_request(
        db=db,
        tenant_id=tenant_id,
        request_id=request_id,
        payload=payload,
        user_id=user_id,
    )
