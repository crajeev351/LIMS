"""Resource-Level Authorization Policies and Scoped Query Helper."""

import uuid
from typing import Any

from sqlalchemy import Select, text

from app.core.exceptions import ForbiddenError, NotFoundError
from app.modules.access_control.enums import PermissionScope
from app.modules.access_control.permission_engine import EffectivePermissions
from app.modules.users.dependencies import AuthenticatedContext


def authorize(
    resource: Any,
    action: str,
    context: AuthenticatedContext,
    effective_perms: EffectivePermissions,
    module: str,
) -> bool:
    """Evaluates granular resource-level ownership and scope policies.

    Security Invariants:
    1. Cross-Tenant Barrier: Denies access immediately if resource.tenant_id != caller tenant_id.
    2. Deny-by-Default: Permission must be explicitly granted for (module, action).
    3. Operational Scopes:
       - ALL: Unrestricted within caller's tenant.
       - SECTION: Resource's section_id must match caller's assigned sections.
       - ASSIGNED: Resource must be assigned to caller's membership or user.
       - OWN: Resource must have been created by or belong to caller.
    """
    # 1. Tenant ownership boundary
    if hasattr(resource, "tenant_id") and resource.tenant_id != context.membership.tenant_id:
        raise NotFoundError("Resource not found.")

    # 2. Permission grant check
    if not effective_perms.has_permission(module, action):
        raise ForbiddenError(f"Permission denied: {module}:{action} is required.")

    # 3. Scope boundary evaluation
    effective_scope = effective_perms.get_scope(module, action)
    if effective_scope == PermissionScope.ALL:
        return True

    if effective_scope == PermissionScope.SECTION:
        if not hasattr(resource, "section_id") or resource.section_id is None:
            raise ForbiddenError("Resource does not belong to an assigned section.")
        res_sec = str(resource.section_id)
        if res_sec not in effective_perms.assigned_section_ids:
            raise ForbiddenError("Access denied: You are not assigned to this section.")
        return True

    if effective_scope == PermissionScope.ASSIGNED:
        assigned_id = getattr(
            resource,
            "assigned_to_membership_id",
            getattr(resource, "assigned_to_user_id", None),
        )
        if assigned_id not in (context.membership.id, context.user.id):
            raise ForbiddenError("Access denied: This record is not assigned to you.")
        return True

    if effective_scope == PermissionScope.OWN:
        creator_id = getattr(
            resource,
            "created_by_user_id",
            getattr(resource, "user_id", None),
        )
        if creator_id != context.user.id:
            raise ForbiddenError("Access denied: You may only operate on your own records.")
        return True

    raise ForbiddenError("Access denied: Scope requirements not satisfied.")


def apply_scope_filter(
    query: Select,
    model: Any,
    context: AuthenticatedContext,
    effective_perms: EffectivePermissions,
    module: str,
    action: str,
) -> Select:
    """Decorates a SQLAlchemy query with scope-aware filtering.

    Prevents any out-of-scope rows from being returned from database queries.
    """
    if not effective_perms.has_permission(module, action):
        return query.where(text("1 = 0"))

    scope = effective_perms.get_scope(module, action)

    if scope == PermissionScope.ALL:
        return query

    if scope == PermissionScope.SECTION:
        if hasattr(model, "section_id") and effective_perms.assigned_section_ids:
            section_uuids = [
                uuid.UUID(sid) if isinstance(sid, str) else sid
                for sid in effective_perms.assigned_section_ids
            ]
            return query.where(model.section_id.in_(section_uuids))
        return query.where(text("1 = 0"))

    if scope == PermissionScope.ASSIGNED:
        if hasattr(model, "assigned_to_membership_id"):
            return query.where(model.assigned_to_membership_id == context.membership.id)
        if hasattr(model, "assigned_to_user_id"):
            return query.where(model.assigned_to_user_id == context.user.id)
        return query.where(text("1 = 0"))

    if scope == PermissionScope.OWN:
        if hasattr(model, "created_by_user_id"):
            return query.where(model.created_by_user_id == context.user.id)
        if hasattr(model, "user_id"):
            return query.where(model.user_id == context.user.id)
        return query.where(text("1 = 0"))

    return query.where(text("1 = 0"))
