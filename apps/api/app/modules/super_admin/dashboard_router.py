"""FastAPI Route Handlers for Super Admin Dashboard Metrics & Observability."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.dashboard_schemas import SuperAdminDashboardResponse
from app.modules.super_admin.dashboard_service import get_dashboard_service
from app.modules.super_admin.permissions import require_permission

dashboard_router = APIRouter(prefix="/super-admin", tags=["Super Admin Dashboard"])


@dashboard_router.get(
    "/dashboard",
    response_model=SuperAdminDashboardResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin Dashboard Aggregates",
    description="Returns aggregate counts (total labs, active licenses, expiring subscriptions, pending balances) and recent platform activity.",
)
async def get_dashboard(
    bypass_cache: bool = Query(
        default=False,
        description="When true, forces recomputation from PostgreSQL and refreshes Redis cache",
    ),
    admin: PlatformAdmin = Depends(require_permission("system:view")),
    db: AsyncSession = Depends(get_db_session),
) -> SuperAdminDashboardResponse:
    service = get_dashboard_service()
    return await service.get_dashboard_metrics(db=db, bypass_cache=bypass_cache)
