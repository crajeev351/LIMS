"""Tenant-Aware Celery Task Context and Base Execution Wrapper.

Cross-Cutting Security Invariant:
All queries and background jobs must execute with the correct tenant context set explicitly
and safely reset afterwards; a background job must never run without a tenant context
or with an untrusted client-supplied context.
"""

import functools
import logging
import uuid
from collections.abc import Callable
from typing import Any

from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import reset_tenant_context, set_tenant_context

logger = logging.getLogger("app.celery.tenant")


def tenant_context_job(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator ensuring that background jobs execute with transaction-scoped PostgreSQL RLS tenant context.

    Security Invariants:
    1. Rejects execution immediately if tenant_id is missing or null.
    2. Binds PostgreSQL RLS transaction context via `set_tenant_context(session, tenant_id)`.
    3. Guarantees clean context reset in `finally` block to prevent session leakage.
    """

    @functools.wraps(func)
    async def async_wrapper(*args: Any, tenant_id: str | uuid.UUID, **kwargs: Any) -> Any:
        if not tenant_id:
            raise ValueError(
                "Security violation: Background tenant job invoked without mandatory tenant_id."
            )
        tid = uuid.UUID(str(tenant_id))

        factory = get_session_factory()
        async with factory() as session:
            await set_tenant_context(session, tid)
            try:
                return await func(*args, session=session, tenant_id=tid, **kwargs)
            finally:
                await reset_tenant_context(session)

    return async_wrapper
