"""FastAPI Router for Module 6 Part L6.7: Sample Handover & Chain of Custody.

Endpoints:
- POST /api/v1/lab/sample-handovers: Initiate physical sample handover to technician
- GET  /api/v1/lab/sample-handovers: List sample handovers with query filters
- GET  /api/v1/lab/sample-handovers/{handover_id}: Single handover details
- POST /api/v1/lab/sample-handovers/{handover_id}/acknowledge: Technician receipt acknowledgment
- POST /api/v1/lab/sample-handovers/{handover_id}/return: Sample return, disposal, or consumption
- GET  /api/v1/lab/sample-handovers/samples/{sample_id}/timeline: Full chain-of-custody timeline
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.scheduling.sample_handover_schemas import (
    SampleCustodyHistoryResponse,
    SampleCustodyTimelineResponse,
    SampleHandoverAcknowledgeRequest,
    SampleHandoverCreateRequest,
    SampleHandoverListResponse,
    SampleHandoverResponse,
    SampleReturnRequest,
)
from app.modules.scheduling.sample_handover_service import SampleHandoverService

__test__ = False

sample_handover_router = APIRouter(
    prefix="/lab/sample-handovers",
    tags=["Sample Handover & Chain of Custody (Module 6)"],
)


@sample_handover_router.post(
    "",
    response_model=SampleHandoverResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate Sample Handover",
)
async def create_sample_handover(
    payload: SampleHandoverCreateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleHandoverResponse:
    """Initiates custody transfer from laboratory store/custodian to designated technician."""
    return await SampleHandoverService.create_handover(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        user_id=user_id,
    )


@sample_handover_router.get(
    "",
    response_model=SampleHandoverListResponse,
    summary="List Sample Handovers",
)
async def list_sample_handovers(
    job_card_id: uuid.UUID | None = Query(None, description="Filter by Job Card ID"),
    sample_id: uuid.UUID | None = Query(None, description="Filter by Sample ID"),
    received_by_user_id: uuid.UUID | None = Query(
        None, description="Filter by recipient technician"
    ),
    is_acknowledged: bool | None = Query(None, description="Filter by acknowledgment status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> SampleHandoverListResponse:
    """Returns paginated list of sample handover events."""
    return await SampleHandoverService.list_handovers(
        db=db,
        tenant_id=tenant_id,
        job_card_id=job_card_id,
        sample_id=sample_id,
        received_by_user_id=received_by_user_id,
        is_acknowledged=is_acknowledged,
        limit=limit,
        offset=offset,
    )


@sample_handover_router.get(
    "/{handover_id}",
    response_model=SampleHandoverResponse,
    summary="Get Handover Details",
)
async def get_sample_handover(
    handover_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> SampleHandoverResponse:
    """Retrieves full details of a physical handover record."""
    return await SampleHandoverService.get_handover(
        db=db,
        tenant_id=tenant_id,
        handover_id=handover_id,
    )


@sample_handover_router.post(
    "/{handover_id}/acknowledge",
    response_model=SampleHandoverResponse,
    summary="Acknowledge Sample Handover",
)
async def acknowledge_sample_handover(
    handover_id: uuid.UUID,
    payload: SampleHandoverAcknowledgeRequest | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleHandoverResponse:
    """Records physical acceptance of sample custody by the technician."""
    return await SampleHandoverService.acknowledge_handover(
        db=db,
        tenant_id=tenant_id,
        handover_id=handover_id,
        payload=payload,
        user_id=user_id,
    )


@sample_handover_router.post(
    "/{handover_id}/return",
    response_model=SampleCustodyHistoryResponse,
    summary="Return / Dispose Sample",
)
async def return_or_dispose_sample(
    handover_id: uuid.UUID,
    payload: SampleReturnRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleCustodyHistoryResponse:
    """Transfers sample from technician back to storage, consumption, retention, or disposal."""
    return await SampleHandoverService.return_or_dispose_sample(
        db=db,
        tenant_id=tenant_id,
        handover_id=handover_id,
        payload=payload,
        user_id=user_id,
    )


@sample_handover_router.get(
    "/samples/{sample_id}/timeline",
    response_model=SampleCustodyTimelineResponse,
    summary="Get Sample Custody Timeline",
)
async def get_sample_custody_timeline(
    sample_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> SampleCustodyTimelineResponse:
    """Returns complete chronological chain of custody history for a specific sample."""
    return await SampleHandoverService.get_sample_custody_timeline(
        db=db,
        tenant_id=tenant_id,
        sample_id=sample_id,
    )


@sample_handover_router.get(
    "/custody-history/{sample_id}",
    response_model=SampleCustodyTimelineResponse,
    summary="Get Sample Custody History (Alias)",
)
async def get_sample_custody_history(
    sample_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> SampleCustodyTimelineResponse:
    """Returns complete chronological chain of custody history for a specific sample (alias)."""
    return await SampleHandoverService.get_sample_custody_timeline(
        db=db,
        tenant_id=tenant_id,
        sample_id=sample_id,
    )
