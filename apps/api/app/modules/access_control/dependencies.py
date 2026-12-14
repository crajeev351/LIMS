"""FastAPI Dependencies for Role and Permission Authorization."""

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.enums import PermissionScope
from app.modules.access_control.models import Role, UserRole
from app.modules.access_control.permission_engine import (
    EffectivePermissions,
    get_permission_engine,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)
from app.modules.users.models import UserTenantMembership


async def get_effective_permissions_context(
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> EffectivePermissions:
    """Resolves and caches the caller's effective permissions for the active request."""
    engine = get_permission_engine()
    effective = await engine.get_effective_permissions(
        db=db,
        membership_id=context.membership.id,
        tenant_id=context.membership.tenant_id,
        permission_version=context.membership.permission_version,
    )
    request.state.effective_permissions = effective
    return effective


def _attach_effective_state(
    request: Request,
    effective: EffectivePermissions,
    module: str,
    action: str,
) -> None:
    request.state.effective_permissions = effective
    request.state.effective_scope = effective.get_scope(module, action)


async def _resolve_effective_permissions(
    context: AuthenticatedContext,
    db: AsyncSession,
) -> EffectivePermissions:
    engine = get_permission_engine()
    return await engine.get_effective_permissions(
        db=db,
        membership_id=context.membership.id,
        tenant_id=context.membership.tenant_id,
        permission_version=context.membership.permission_version,
    )


def require_permission(
    module: str,
    action: str,
    min_scope: PermissionScope | str | None = None,
) -> Callable[..., Any]:
    """Dependency factory enforcing that the caller holds the specified module:action permission."""

    async def _permission_dependency(
        request: Request,
        context: AuthenticatedContext = Depends(get_current_authenticated_context),
        db: AsyncSession = Depends(get_db_session),
    ) -> EffectivePermissions:
        effective = await _resolve_effective_permissions(context, db)

        if not effective.has_permission(module=module, action=action, min_scope=min_scope):
            raise ForbiddenError(
                f"Permission denied: operation requires '{module}:{action}' privilege."
            )

        _attach_effective_state(request, effective, module, action)
        return effective

    return _permission_dependency


def require_any_permission(
    *requirements: tuple[str, str] | tuple[str, str, PermissionScope | str | None],
) -> Callable[..., Any]:
    """Dependency factory requiring the caller to hold at least one of the listed privileges."""

    async def _any_permission_dependency(
        request: Request,
        context: AuthenticatedContext = Depends(get_current_authenticated_context),
        db: AsyncSession = Depends(get_db_session),
    ) -> EffectivePermissions:
        effective = await _resolve_effective_permissions(context, db)

        for req in requirements:
            mod = req[0]
            act = req[1]
            min_scope = req[2] if len(req) > 2 else None
            if effective.has_permission(module=mod, action=act, min_scope=min_scope):
                _attach_effective_state(request, effective, mod, act)
                return effective

        labels = " or ".join(f"'{r[0]}:{r[1]}'" for r in requirements)
        raise ForbiddenError(f"Permission denied: operation requires {labels} privilege.")

    return _any_permission_dependency


async def is_tenant_lab_admin(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
) -> bool:
    """Return True only when the user is the initial tenant admin or holds an active LAB_ADMIN role."""
    if not user_id:
        return False

    membership = await db.scalar(
        select(UserTenantMembership).where(
            UserTenantMembership.tenant_id == tenant_id,
            UserTenantMembership.user_id == user_id,
            UserTenantMembership.status == "ACTIVE",
        )
    )
    if membership:
        if getattr(membership, "is_initial_admin", False):
            return True
        admin_role_id = await db.scalar(
            select(Role.id)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.membership_id == membership.id,
                Role.is_active.is_(True),
                or_(Role.code == "LAB_ADMIN", Role.code.like("LAB_ADMIN_%")),
            )
            .limit(1)
        )
        return admin_role_id is not None

    from app.modules.laboratories.models import LabUser

    lab_user = await db.scalar(
        select(LabUser).where(
            LabUser.id == user_id,
            LabUser.tenant_id == tenant_id,
            LabUser.is_active.is_(True),
        )
    )
    if lab_user:
        return bool(lab_user.is_initial_admin) or str(lab_user.role or "").upper() == "LAB_ADMIN"
    return False


async def require_lab_admin(
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> EffectivePermissions:
    """Restricts administrative operations exclusively to Lab Administrators."""
    effective = await _resolve_effective_permissions(context, db)
    if not effective.is_admin:
        raise ForbiddenError(
            "Only Lab Administrators can manage customer portal access and login settings."
        )
    request.state.effective_permissions = effective
    return effective
