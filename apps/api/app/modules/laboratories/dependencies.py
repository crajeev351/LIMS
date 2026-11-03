"""FastAPI Authorization Dependencies and Dual-State Gatekeepers for Laboratory Portal.

Security Guarantees:
- Strict audience isolation: Only tokens issued with aud="imperium:lab" are accepted.
- Pure database tenant derivation: Ignores all client headers or query parameters for tenant identity.
- Transaction-scoped RLS context: Applies `SET LOCAL app.current_tenant_id` to enforce table isolation.
- Dual-State Gatekeeper (`require_active_tenant`): Evaluates lab and subscription status on every request.
- Background-job guard (`require_active_tenant_task`): Decorator refusing operational work for blocked tenants.
"""

import functools
import inspect
import json
import logging
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import UnauthorizedError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session, get_sync_session_factory
from app.infrastructure.db.rls import (
    reset_super_admin_context,
    set_super_admin_context,
    set_tenant_context,
)
from app.infrastructure.redis.client import get_redis_client
from app.modules.common.enums import LaboratoryStatus, SubscriptionStatus
from app.modules.laboratories.auth_service import LabAuthService, get_lab_auth_service
from app.modules.laboratories.models import Laboratory, LabUser
from app.modules.subscriptions.models import Subscription

logger = logging.getLogger("app.lab.dependencies")


class BlockedTenantTaskError(Exception):
    """Raised when a background worker task refuses execution because the tenant is blocked."""

    def __init__(self, tenant_id: str, reason: str, code: str) -> None:
        super().__init__(f"Task refused for tenant '{tenant_id}': {reason} (code: {code})")
        self.tenant_id = tenant_id
        self.reason = reason
        self.code = code


async def get_current_lab_user(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db_session),
) -> LabUser:
    """Extracts, verifies, and authenticates the active laboratory user.

    Enforces:
    - Bearer authorization scheme.
    - Strict audience isolation: only 'imperium:lab' tokens accepted.
    - Tenant isolation: derives tenant_id strictly from database record and sets transaction RLS context.
    - Ignores any client-supplied tenant identifier.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError(
            "Authentication credentials required. Please provide a Bearer token."
        )

    token = authorization.split("Bearer ", 1)[1].strip()
    if not token:
        raise UnauthorizedError("Bearer token cannot be empty.")

    jwt_service = get_jwt_service()

    # 1. Decode token asserting AUDIENCE_LAB
    try:
        payload = jwt_service.decode_access_token(
            token=token,
            expected_audience=AUDIENCE_LAB,
        )
    except ValueError as exc:
        raise UnauthorizedError(f"Authentication failed: {exc}") from exc

    try:
        user_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("Malformed subject identifier in token payload.") from exc

    # 2. Query user from database across tenants to derive their true tenant_id
    await set_super_admin_context(db, True)
    try:
        query = (
            select(LabUser)
            .options(
                selectinload(LabUser.laboratory),
                selectinload(LabUser.tenant),
            )
            .where(LabUser.id == user_id, LabUser.is_active.is_(True))
        )
        user = (await db.execute(query)).scalar_one_or_none()
    finally:
        await reset_super_admin_context(db)

    if not user:
        raise UnauthorizedError("User account not found or deactivated.")

    # 3. Set transaction-scoped tenant context for Row-Level Security (RLS)
    # The client can never supply or tamper with this tenant_id
    await set_tenant_context(db, user.tenant_id)

    return user


async def require_active_tenant(
    user: LabUser = Depends(get_current_lab_user),
    db: AsyncSession = Depends(get_db_session),
    auth_service: LabAuthService = Depends(get_lab_auth_service),
) -> LabUser:
    """FastAPI dependency enforcing the Dual-State Gatekeeper on operational endpoints.

    Verifies:
    1. Laboratory status is ACTIVE (not SUSPENDED or DEACTIVATED).
    2. Associated subscription is ACTIVE and not expired.

    Returns:
        The validated LabUser instance if active.

    Raises:
        ForbiddenError with code="LAB_SUSPENDED" or "SUBSCRIPTION_EXPIRED".
    """
    await auth_service.evaluate_tenant_gatekeeper(
        db=db,
        tenant_id=user.tenant_id,
        laboratory_id=user.laboratory_id,
    )
    return user


def require_active_tenant_task(tenant_id_param: str = "tenant_id") -> Callable:
    """Decorator guarding background and worker tasks against execution for blocked tenants.

    Supports both asynchronous and synchronous task signatures.
    Checks Redis gatekeeper cache or queries the database.
    If the tenant is suspended or has an expired subscription:
        Raises BlockedTenantTaskError to abort execution.
    """

    def decorator(func: Callable) -> Callable:
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                tenant_id = kwargs.get(tenant_id_param)
                if tenant_id is None and args:
                    # Inspect function signature to find position
                    sig = inspect.signature(func)
                    param_names = list(sig.parameters.keys())
                    if tenant_id_param in param_names:
                        idx = param_names.index(tenant_id_param)
                        if idx < len(args):
                            tenant_id = args[idx]

                if tenant_id:
                    redis_client = get_redis_client(db=0)
                    cache_key = f"tenant:state:{str(tenant_id)}"
                    try:
                        cached_raw = await redis_client.get(cache_key)
                        if cached_raw:
                            state = json.loads(cached_raw)
                            if not state.get("is_active"):
                                lab_status = state.get("laboratory_status")
                                code = (
                                    "LAB_SUSPENDED"
                                    if lab_status == "SUSPENDED"
                                    else "SUBSCRIPTION_EXPIRED"
                                )
                                raise BlockedTenantTaskError(
                                    tenant_id=str(tenant_id),
                                    reason=f"Tenant blocked (lab: {lab_status}, sub: {state.get('subscription_status')})",
                                    code=code,
                                )
                    except BlockedTenantTaskError:
                        raise
                    except Exception as exc:
                        logger.warning("Cache check in task guard failed: %s", exc)

                return await func(*args, **kwargs)

            return async_wrapper
        else:

            @functools.wraps(func)
            def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                tenant_id = kwargs.get(tenant_id_param)
                if tenant_id is None and args:
                    sig = inspect.signature(func)
                    param_names = list(sig.parameters.keys())
                    if tenant_id_param in param_names:
                        idx = param_names.index(tenant_id_param)
                        if idx < len(args):
                            tenant_id = args[idx]

                if tenant_id:
                    # Database verification for sync worker tasks
                    factory = get_sync_session_factory()
                    with factory() as session:
                        tenant_uuid = uuid.UUID(str(tenant_id))
                        lab = (
                            session.execute(
                                select(Laboratory)
                                .join(Laboratory.tenant)
                                .where(Laboratory.tenant.has(id=tenant_uuid))
                            )
                            .scalars()
                            .first()
                        )

                        if lab and lab.status == LaboratoryStatus.SUSPENDED.value:
                            raise BlockedTenantTaskError(
                                tenant_id=str(tenant_id),
                                reason="Laboratory is suspended",
                                code="LAB_SUSPENDED",
                            )

                        sub = (
                            session.execute(
                                select(Subscription)
                                .where(Subscription.tenant_id == tenant_uuid)
                                .order_by(Subscription.created_at.desc())
                            )
                            .scalars()
                            .first()
                        )

                        from datetime import UTC, datetime

                        now = datetime.now(UTC)
                        if (
                            not sub
                            or sub.status != SubscriptionStatus.ACTIVE.value
                            or (sub.end_date and sub.end_date < now)
                        ):
                            raise BlockedTenantTaskError(
                                tenant_id=str(tenant_id),
                                reason="Subscription is expired or inactive",
                                code="SUBSCRIPTION_EXPIRED",
                            )

                return func(*args, **kwargs)

            return sync_wrapper

    return decorator
