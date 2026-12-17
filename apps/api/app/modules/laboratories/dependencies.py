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
from types import SimpleNamespace
from typing import Any

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.email import normalize_email
from app.core.exceptions import UnauthorizedError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session, get_sync_session_factory
from app.infrastructure.db.rls import (
    reset_super_admin_context,
    set_super_admin_context,
    set_tenant_context,
)
from app.infrastructure.redis.client import get_redis_client
from app.modules.access_control.models import Role, UserRole
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.common.enums import LaboratoryStatus, MembershipStatus, SubscriptionStatus
from app.modules.laboratories.auth_service import LabAuthService, get_lab_auth_service
from app.modules.laboratories.models import Laboratory, LabUser, Tenant
from app.modules.subscriptions.models import Subscription
from app.modules.users.models import User, UserTenantMembership

logger = logging.getLogger("app.lab.dependencies")


async def get_auth_service(request: Request) -> LabAuthService:
    """FastAPI dependency to get request-scoped LabAuthService."""
    return get_lab_auth_service(request)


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

    # 2. Query LabUser or multi-tenant User+Membership across tenants to derive true tenant_id
    membership_id_raw = payload.get("mid")
    token_role = payload.get("role")
    lab_user: LabUser | None = None
    membership: UserTenantMembership | None = None
    primary_role_code: str | None = None
    primary_role_name: str | None = None
    fallback_laboratory: Laboratory | None = None
    fallback_tenant: Tenant | None = None

    await set_super_admin_context(db, True)
    try:
        lab_query = (
            select(LabUser)
            .options(
                selectinload(LabUser.laboratory),
                selectinload(LabUser.tenant),
            )
            .where(LabUser.id == user_id, LabUser.is_active.is_(True))
        )
        lab_user = (await db.execute(lab_query)).scalar_one_or_none()

        # Resolve tenant membership (covers all employees in `users` + `user_tenant_memberships`)
        mem_query = (
            select(UserTenantMembership)
            .options(
                selectinload(UserTenantMembership.user),
                selectinload(UserTenantMembership.profile),
            )
            .where(UserTenantMembership.status == MembershipStatus.ACTIVE.value)
        )
        if membership_id_raw:
            try:
                mem_uuid = uuid.UUID(str(membership_id_raw))
                membership = (
                    await db.execute(
                        mem_query.where(
                            UserTenantMembership.id == mem_uuid,
                            UserTenantMembership.user_id == user_id,
                        )
                    )
                ).scalar_one_or_none()
            except (ValueError, TypeError):
                membership = None

        if membership is None and lab_user is None:
            membership = (
                (
                    await db.execute(
                        mem_query.where(UserTenantMembership.user_id == user_id).order_by(
                            UserTenantMembership.is_initial_admin.desc(),
                            UserTenantMembership.created_at.asc(),
                        )
                    )
                )
                .scalars()
                .first()
            )
        elif membership is None and lab_user is not None:
            normalized = normalize_email(lab_user.email)
            membership = (
                await db.execute(
                    mem_query.join(User, User.id == UserTenantMembership.user_id).where(
                        User.normalized_email == normalized,
                        UserTenantMembership.tenant_id == lab_user.tenant_id,
                    )
                )
            ).scalar_one_or_none()

        # Prevent a user who is a LabUser (e.g., LAB_ADMIN) in Tenant A from
        # leaking their LabUser identity/role when authenticated via membership in Tenant B.
        token_tenant_id_raw = payload.get("tid")
        if (
            lab_user is not None
            and membership is not None
            and lab_user.tenant_id != membership.tenant_id
        ) or (
            lab_user is not None
            and token_tenant_id_raw
            and str(lab_user.tenant_id) != str(token_tenant_id_raw)
        ):
            lab_user = None

        if membership is not None:
            if membership.user is None or not membership.user.is_active:
                membership = None
            else:
                role_rows = (
                    (
                        await db.execute(
                            select(Role)
                            .join(UserRole, UserRole.role_id == Role.id)
                            .where(
                                UserRole.membership_id == membership.id,
                                Role.is_active.is_(True),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                role_priority = {
                    "LAB_ADMIN": 1,
                    "LAB_DIRECTOR": 2,
                    "TECHNICAL_MGR": 3,
                    "QUALITY_MGR": 4,
                    "SECTION_HEAD": 5,
                    "SENIOR_TECH": 6,
                    "JUNIOR_TECH": 7,
                    "SAMPLE_RECEIVER": 8,
                    "BILLING_EXEC": 9,
                }
                if role_rows:
                    role_rows.sort(key=lambda r: role_priority.get(r.code, 99))
                    primary_role_code = role_rows[0].code
                    primary_role_name = role_rows[0].name
                elif membership.is_initial_admin:
                    primary_role_code = "LAB_ADMIN"
                    primary_role_name = "Laboratory Administrator"
                else:
                    primary_role_code = str(token_role) if token_role else "LAB_USER"

                if lab_user is None:
                    fallback_laboratory = (
                        await db.execute(
                            select(Laboratory).where(Laboratory.id == membership.laboratory_id)
                        )
                    ).scalar_one_or_none()
                    fallback_tenant = (
                        await db.execute(select(Tenant).where(Tenant.id == membership.tenant_id))
                    ).scalar_one_or_none()
    finally:
        await reset_super_admin_context(db)

    if lab_user is None and (
        membership is None or fallback_laboratory is None or fallback_tenant is None
    ):
        raise UnauthorizedError("User account not found or deactivated.")

    target_tenant_id = membership.tenant_id if membership is not None else lab_user.tenant_id

    # 3. Set transaction-scoped tenant context for Row-Level Security (RLS)
    # The client can never supply or tamper with this tenant_id
    await set_tenant_context(db, target_tenant_id)

    permissions_list: list[str] = []
    if membership is not None:
        try:
            eff = await get_permission_engine().get_effective_permissions(db, membership.id)
            permissions_list = sorted(
                f"{mod}:{act}"
                for mod, acts in eff.modules.items()
                for act, grant in acts.items()
                if getattr(grant, "granted", False)
            )
        except Exception:
            permissions_list = []

    if lab_user is not None:
        if primary_role_code and lab_user.role != primary_role_code:
            lab_user.role = primary_role_code
        lab_user.role_name = primary_role_name or lab_user.role.replace("_", " ").title()
        if not permissions_list and lab_user.role in ("LAB_ADMIN", "LAB_DIRECTOR"):
            permissions_list = ["*:*"]
        lab_user.permissions = permissions_list
        return lab_user

    assert membership is not None
    profile = membership.profile
    resolved_role = primary_role_code or (str(token_role) if token_role else "LAB_USER")
    return SimpleNamespace(
        id=membership.user_id,
        email=membership.user.email,
        full_name=profile.full_name if profile else membership.user.email,
        role=resolved_role,
        role_name=primary_role_name or resolved_role.replace("_", " ").title(),
        designation=profile.designation if profile else (primary_role_name or resolved_role),
        mobile_number=profile.mobile_number if profile else None,
        tenant_id=membership.tenant_id,
        laboratory_id=membership.laboratory_id,
        is_initial_admin=membership.is_initial_admin,
        permissions=permissions_list,
        laboratory=fallback_laboratory,
        tenant=fallback_tenant,
    )


async def require_active_tenant(
    user: LabUser = Depends(get_current_lab_user),
    db: AsyncSession = Depends(get_db_session),
    request: Request = Depends(),
    auth_service: LabAuthService = Depends(get_auth_service),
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
