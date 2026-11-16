"""Safety Guards for Administrative Role and Permission Governance."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.models import Role, UserRole
from app.modules.users.models import UserTenantMembership


async def validate_admin_protection(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    target_membership_id: uuid.UUID,
    removing_admin_role: bool = False,
    removing_user_management: bool = False,
) -> None:
    """Enforces safety rules protecting platform and tenant administration stability.

    Security Invariants:
    1. Self-Revocation Guard: An actor cannot remove their own Administrative access or
       User Management configure permission by accident.
    2. Last-Admin Guard: Cannot remove or deactivate the last active Laboratory Administrator
       in a tenant facility.
    """
    # 1. Self-revocation protection
    if actor_membership_id == target_membership_id:
        if removing_admin_role or removing_user_management:
            raise ForbiddenError(
                "Administrative protection violation: You cannot revoke your own administrative privileges."
            )

    # 2. Last-admin protection
    if removing_admin_role:
        await set_super_admin_context(db, True)
        admin_roles = (
            (
                await db.execute(
                    select(Role.id).where(
                        Role.code == "LAB_ADMIN",
                        (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                    )
                )
            )
            .scalars()
            .all()
        )

        role_admin_mids: set[uuid.UUID] = set()
        if admin_roles:
            role_admin_mids = set(
                (
                    await db.execute(
                        select(UserRole.membership_id)
                        .join(
                            UserTenantMembership, UserTenantMembership.id == UserRole.membership_id
                        )
                        .where(
                            UserRole.tenant_id == tenant_id,
                            UserRole.role_id.in_(admin_roles),
                            UserTenantMembership.status == "ACTIVE",
                        )
                        .distinct()
                    )
                )
                .scalars()
                .all()
            )

        initial_admin_mids = set(
            (
                await db.execute(
                    select(UserTenantMembership.id).where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.is_initial_admin.is_(True),
                        UserTenantMembership.status == "ACTIVE",
                    )
                )
            )
            .scalars()
            .all()
        )

        all_active_admin_mids = role_admin_mids | initial_admin_mids

        # If target membership is an active admin and is the ONLY active admin
        if target_membership_id in all_active_admin_mids and len(all_active_admin_mids) <= 1:
            raise ForbiddenError(
                "Administrative protection violation: Cannot remove or deactivate the last active "
                "Laboratory Administrator in this facility."
            )
