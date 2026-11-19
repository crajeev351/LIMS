"""Service for logging changes to append-only Configuration Audit Logs."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.configuration.models import ConfigurationAuditLog


class ConfigurationAuditService:
    """Helper to record immutable, append-only configuration audit entries."""

    @staticmethod
    async def log_change(
        db: AsyncSession,
        entity_type: str,
        entity_id: uuid.UUID,
        action: str,
        tenant_id: uuid.UUID | None = None,
        changed_by_user_id: uuid.UUID | None = None,
        before_state: dict[str, Any] | None = None,
        after_state: dict[str, Any] | None = None,
        change_reason: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ConfigurationAuditLog:
        """Appends an immutable audit entry for a technical or laboratory configuration change."""
        entry = ConfigurationAuditLog(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            changed_by_user_id=changed_by_user_id,
            before_state=before_state,
            after_state=after_state,
            change_reason=change_reason,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(entry)
        await db.flush()
        return entry
