"""FastAPI Router for Platform Audit Logs Ledger."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.audit_schemas import AuditLogListResponse
from app.modules.super_admin.audit_service import AuditLogService
from app.modules.super_admin.permissions import require_permission

audit_router = APIRouter(
    prefix="/super-admin/audit-logs",
    tags=["Super Admin Audit Trail"],
)

audit_service = AuditLogService()


@audit_router.get(
    "",
    response_model=AuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="Query Platform Audit Logs",
    description="Retrieves paginated immutable audit entries with multi-criteria filtering.",
)
async def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    actor_type: str | None = Query(None),
    actor_id: uuid.UUID | None = Query(None),
    action: str | None = Query(None),
    entity_type: str | None = Query(None),
    entity_id: str | None = Query(None),
    laboratory_id: uuid.UUID | None = Query(None),
    tenant_id: uuid.UUID | None = Query(None),
    from_date: datetime | None = Query(None),
    to_date: datetime | None = Query(None),
    search: str | None = Query(None),
    current_admin: PlatformAdmin = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db_session),
) -> AuditLogListResponse:
    return await audit_service.list_audit_logs(
        db=db,
        page=page,
        page_size=page_size,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        laboratory_id=laboratory_id,
        tenant_id=tenant_id,
        from_date=from_date,
        to_date=to_date,
        search=search,
    )
