"""Platform Audit Logging Helper with Automatic Sensitive Data Redaction.

Guarantees:
- Every state summary (before and after) is sanitized via recursive redaction before persistence.
- Captures actor identity, target entity, request correlation ID, and network telemetry.
- Strictly append-only in adherence to platform security constraints.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import REQUEST_ID_CTX, redact_sensitive_data
from app.modules.common.enums import ActorType
from app.modules.platform.models import AuditLog

logger = logging.getLogger("app.audit")


async def record_audit_log(
    session: AsyncSession,
    actor_type: ActorType | str,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID,
    actor_id: uuid.UUID | str | None = None,
    tenant_id: uuid.UUID | str | None = None,
    laboratory_id: uuid.UUID | str | None = None,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Creates and appends a sanitized, immutable audit trail record.

    All dictionary keys and values inside `before_state` and `after_state` are scanned
    and redacted (passwords, tokens, license keys, OTPs, session secrets) before serialization.

    Args:
        session: Active database session.
        actor_type: Identity category (PLATFORM_ADMIN, LAB_USER, SYSTEM).
        action: Domain verb (e.g. 'PASSWORD_RESET', 'LICENSE_REDEEMED', 'MFA_ENABLED').
        entity_type: Affected entity name (e.g. 'User', 'Laboratory', 'LicenseKey').
        entity_id: Primary key of affected entity.
        actor_id: Optional UUID of actor performing operation.
        tenant_id: Optional Tenant UUID if tenant-scoped.
        laboratory_id: Optional Laboratory UUID if laboratory-scoped.
        before_state: State of entity before modification.
        after_state: State of entity after modification.
        request_id: Distributed trace ID (defaults to REQUEST_ID_CTX).
        ip_address: Client IP address.
        user_agent: HTTP User-Agent string.

    Returns:
        The newly instantiated AuditLog database record.
    """
    actor_str = actor_type.value if isinstance(actor_type, ActorType) else str(actor_type)
    actor_uuid = uuid.UUID(str(actor_id)) if actor_id else None
    t_uuid = uuid.UUID(str(tenant_id)) if tenant_id else None
    l_uuid = uuid.UUID(str(laboratory_id)) if laboratory_id else None
    cid = request_id or REQUEST_ID_CTX.get()

    # Automatic recursive redaction of sensitive credentials and secrets
    sanitized_before = redact_sensitive_data(before_state) if before_state is not None else None
    sanitized_after = redact_sensitive_data(after_state) if after_state is not None else None

    details_payload: dict[str, Any] | None = None
    if details is not None:
        details_payload = redact_sensitive_data(details)
    elif sanitized_before is not None or sanitized_after is not None:
        details_payload = {
            "before": sanitized_before,
            "after": sanitized_after,
        }

    audit_entry = AuditLog(
        id=uuid.uuid4(),
        actor_type=actor_str,
        actor_id=actor_uuid,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        tenant_id=t_uuid,
        laboratory_id=l_uuid,
        ip_address=ip_address,
        user_agent=user_agent,
        correlation_id=cid,
        details=details_payload,
        created_at=datetime.now(UTC),
    )

    session.add(audit_entry)
    await session.flush()

    logger.info(
        "Audit recorded: %s on %s:%s by %s:%s [req_id=%s]",
        action,
        entity_type,
        entity_id,
        actor_str,
        actor_id,
        cid,
    )
    return audit_entry
