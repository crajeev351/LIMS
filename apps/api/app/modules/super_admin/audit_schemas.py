"""Pydantic v2 Schemas for Platform Audit Logs Ledger."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogItem(BaseModel):
    """Immutable audit entry capturing administrative or tenant lifecycle event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_type: str
    actor_id: uuid.UUID | None = None
    action: str
    entity_type: str
    entity_id: str
    tenant_id: uuid.UUID | None = None
    laboratory_id: uuid.UUID | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    correlation_id: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    """Paginated collection of audit log entries."""

    items: list[AuditLogItem]
    total: int
    page: int
    page_size: int
    total_pages: int
