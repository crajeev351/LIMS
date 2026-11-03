"""Business Service Layer for Platform Audit Log Queries."""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.rls import set_super_admin_context
from app.modules.platform.models import AuditLog
from app.modules.super_admin.audit_schemas import AuditLogItem, AuditLogListResponse


class AuditLogService:
    """Provides querying and filtering across immutable platform audit logs."""

    async def list_audit_logs(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 50,
        actor_type: str | None = None,
        actor_id: uuid.UUID | None = None,
        action: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        laboratory_id: uuid.UUID | None = None,
        tenant_id: uuid.UUID | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        search: str | None = None,
    ) -> AuditLogListResponse:
        await set_super_admin_context(db, True)

        query = select(AuditLog)

        if actor_type:
            query = query.where(AuditLog.actor_type == actor_type.strip().upper())
        if actor_id:
            query = query.where(AuditLog.actor_id == actor_id)
        if action:
            query = query.where(AuditLog.action == action.strip().upper())
        if entity_type:
            query = query.where(AuditLog.entity_type == entity_type.strip().lower())
        if entity_id:
            query = query.where(AuditLog.entity_id == entity_id.strip())
        if laboratory_id:
            query = query.where(AuditLog.laboratory_id == laboratory_id)
        if tenant_id:
            query = query.where(AuditLog.tenant_id == tenant_id)
        if from_date:
            query = query.where(AuditLog.created_at >= from_date)
        if to_date:
            query = query.where(AuditLog.created_at <= to_date)
        if search:
            pattern = f"%{search.strip()}%"
            query = query.where(
                or_(
                    AuditLog.action.ilike(pattern),
                    AuditLog.entity_type.ilike(pattern),
                    AuditLog.entity_id.ilike(pattern),
                )
            )

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total_res = await db.execute(count_query)
        total = total_res.scalar_one()

        # Order by newest first
        query = query.order_by(AuditLog.created_at.desc())
        offset = (page - 1) * page_size
        query = query.offset(offset).limit(page_size)

        result = await db.execute(query)
        rows = result.scalars().all()

        items = [AuditLogItem.model_validate(r) for r in rows]
        total_pages = max(1, (total + page_size - 1) // page_size)

        return AuditLogListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
