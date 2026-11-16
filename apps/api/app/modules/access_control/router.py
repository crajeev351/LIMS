"""FastAPI Router for Laboratory Access Control, Effective Permissions, and Catalogue."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.dependencies import (
    get_effective_permissions_context,
)
from app.modules.access_control.models import Permission
from app.modules.access_control.permission_engine import EffectivePermissions
from app.modules.access_control.schemas import (
    EffectivePermissionsResponse,
    PermissionCatalogueItem,
    PermissionCatalogueResponse,
)
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

access_control_router = APIRouter(
    prefix="/lab/access-control", tags=["Access Control & Permissions"]
)
permissions_router = APIRouter(prefix="/lab/permissions", tags=["Access Control & Permissions"])


@access_control_router.get(
    "/effective-permissions",
    response_model=EffectivePermissionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Caller Effective Permissions",
    description="Returns the caller's effective permission matrix and capability flags for dynamic UI rendering.",
)
async def get_my_effective_permissions(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    effective: EffectivePermissions = Depends(get_effective_permissions_context),
) -> EffectivePermissionsResponse:
    # Serialize effective permissions into dict
    modules_dict: dict = {}
    for mod_name, actions in effective.modules.items():
        modules_dict[mod_name] = {}
        for act_name, grant in actions.items():
            modules_dict[mod_name][act_name] = {
                "granted": grant.granted,
                "scope": grant.scope,
                "flags": grant.flags,
            }

    return EffectivePermissionsResponse(
        membership_id=effective.membership_id,
        tenant_id=effective.tenant_id,
        permission_version=effective.permission_version,
        is_admin=effective.is_admin,
        modules=modules_dict,
        flags=effective.flags,
        assigned_sections=effective.assigned_section_ids,
    )


@permissions_router.get(
    "",
    response_model=PermissionCatalogueResponse,
    status_code=status.HTTP_200_OK,
    summary="List System Permission Catalogue",
    description="Returns the platform-governed master permission catalogue. Read-only to laboratories.",
)
async def list_permission_catalogue(
    _context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> PermissionCatalogueResponse:
    # Permissions are platform-owned (tenant_id IS NULL)
    await set_super_admin_context(db, True)
    query = (
        select(Permission)
        .where(Permission.is_active.is_(True))
        .order_by(Permission.module, Permission.action)
    )
    result = await db.execute(query)
    perms = result.scalars().all()

    items = [PermissionCatalogueItem.model_validate(p) for p in perms]
    return PermissionCatalogueResponse(permissions=items, total=len(items))
