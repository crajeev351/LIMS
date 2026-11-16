"""FastAPI Dependencies for Role and Permission Authorization."""

from collections.abc import Callable
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.enums import PermissionScope
from app.modules.access_control.permission_engine import (
    EffectivePermissions,
    get_permission_engine,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)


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
        engine = get_permission_engine()
        effective = await engine.get_effective_permissions(
            db=db,
            membership_id=context.membership.id,
            tenant_id=context.membership.tenant_id,
            permission_version=context.membership.permission_version,
        )

        if not effective.has_permission(module=module, action=action, min_scope=min_scope):
            raise ForbiddenError(
                f"Permission denied: operation requires '{module}:{action}' privilege."
            )

        request.state.effective_permissions = effective
        request.state.effective_scope = effective.get_scope(module, action)
        return effective

    return _permission_dependency
