"""FastAPI Router for Module 6 Part L6.5: Workload Calculation & Section Allocation (Spec Section 5).

Endpoints:
- GET  /api/v1/lab/workload/technicians: List technician workload metrics and dynamic load bands
- GET  /api/v1/lab/workload/sections/{section_id}/dashboard: Real-time Section Manager dashboard KPIs
- GET  /api/v1/lab/workload/sections/{section_id}/rebalance: AI/rule-based workload rebalance recommendations
- POST /api/v1/lab/workload/reassign: Reassign scheduled test with reason catalogue validation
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
from app.modules.scheduling.workload_schemas import (
    ApplyRebalanceRequest,
    ApplyRebalanceResponse,
    ReassignTechnicianRequest,
    ReassignTechnicianResponse,
    SectionDashboardMetricsResponse,
    TechnicianWorkloadListResponse,
    WorkloadRebalanceResponse,
)
from app.modules.scheduling.workload_service import WorkloadService

__test__ = False

workload_router = APIRouter(
    prefix="/lab/workload",
    tags=["Workload & Section Allocation (Module 6)"],
)


@workload_router.get(
    "/technicians",
    response_model=TechnicianWorkloadListResponse,
    summary="Get Technician Workload Metrics",
)
async def get_technician_workloads(
    section_id: uuid.UUID | None = Query(None, description="Optional section filter"),
    target_date: date | None = Query(
        None, description="Target evaluation date (defaults to today)"
    ),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TechnicianWorkloadListResponse:
    """Calculates active assignment count, total execution minutes, and dynamic load bands."""
    return await WorkloadService.get_technician_workloads(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        target_date=target_date,
    )


@workload_router.get(
    "/sections/{section_id}/dashboard",
    response_model=SectionDashboardMetricsResponse,
    summary="Get Section Manager Dashboard KPIs",
)
@workload_router.get(
    "/section/{section_id}/dashboard",
    response_model=SectionDashboardMetricsResponse,
    include_in_schema=False,
)
async def get_section_dashboard(
    section_id: uuid.UUID,
    target_date: date | None = Query(None, description="Evaluation date (defaults to today)"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> SectionDashboardMetricsResponse:
    """Returns scheduled today, pending, in-progress, completed, delayed, on-hold, and resource metrics."""
    return await WorkloadService.get_section_dashboard(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        user_id=user_id,
        target_date=target_date,
    )


@workload_router.get(
    "/sections/{section_id}/rebalance",
    response_model=WorkloadRebalanceResponse,
    summary="Get Workload Rebalance Recommendations",
)
@workload_router.get(
    "/sections/{section_id}/rebalance-suggestions",
    response_model=WorkloadRebalanceResponse,
    include_in_schema=False,
)
@workload_router.get(
    "/section/{section_id}/rebalance",
    response_model=WorkloadRebalanceResponse,
    include_in_schema=False,
)
@workload_router.get(
    "/section/{section_id}/rebalance-suggestions",
    response_model=WorkloadRebalanceResponse,
    include_in_schema=False,
)
async def get_rebalance_suggestions(
    section_id: uuid.UUID,
    target_date: date | None = Query(None, description="Evaluation date (defaults to today)"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> WorkloadRebalanceResponse:
    """Suggests moving tests from overloaded technicians to available underloaded section peers."""
    return await WorkloadService.get_rebalance_suggestions(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        target_date=target_date,
    )


@workload_router.post(
    "/reassign",
    response_model=ReassignTechnicianResponse,
    status_code=status.HTTP_200_OK,
    summary="Reassign Test Slot to Technician",
)
async def reassign_technician(
    payload: ReassignTechnicianRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ReassignTechnicianResponse:
    """Executes technician reassignment with mandatory reason catalogue validation and conflict check."""
    return await WorkloadService.reassign_technician(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        user_id=user_id,
    )


@workload_router.post(
    "/sections/{section_id}/rebalance-apply",
    response_model=ApplyRebalanceResponse,
    status_code=status.HTTP_200_OK,
    summary="Apply Automated Workload Rebalancing",
)
@workload_router.post(
    "/section/{section_id}/rebalance-apply",
    response_model=ApplyRebalanceResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def apply_rebalance(
    section_id: uuid.UUID,
    payload: ApplyRebalanceRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ApplyRebalanceResponse:
    """Applies recommended workload rebalancing across section technicians."""
    return await WorkloadService.apply_rebalance(
        db=db,
        tenant_id=tenant_id,
        section_id=section_id,
        payload=payload,
        user_id=user_id,
    )
