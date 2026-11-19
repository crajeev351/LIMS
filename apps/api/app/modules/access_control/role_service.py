"""Domain Service for Laboratory Role Governance, Permissions Matrix, and Template Cloning."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.enums import PermissionModule
from app.modules.access_control.models import (
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.access_control.role_schemas import (
    BulkModuleAccessRequest,
    CloneRoleRequest,
    CreateRoleRequest,
    ModuleAccessOverviewItem,
    ModuleAccessOverviewResponse,
    RoleDetailResponse,
    RoleListResponse,
    RoleResponse,
    UpdateRolePermissionsRequest,
    UpdateRoleRequest,
)
from app.modules.access_control.schemas import PermissionCatalogueItem
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    AccessAuditLog,
    UserTenantMembership,
)

logger = logging.getLogger("app.access_control.roles")


class RoleService:
    """Governs laboratory role lifecycle, permission customization, and audit generation."""

    # --------------------------------------------------------------------------
    # 1. List Roles
    # --------------------------------------------------------------------------
    async def list_roles(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        include_templates: bool = True,
    ) -> RoleListResponse:
        """Returns roles available to the laboratory, including system templates."""
        await set_super_admin_context(db, True)

        filter_clause = Role.tenant_id == tenant_id
        if include_templates:
            filter_clause = (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None))

        roles_query = (
            select(Role)
            .where(filter_clause)
            .options(selectinload(Role.role_permissions).selectinload(RolePermission.permission))
            .order_by(Role.is_system_template.desc(), Role.name)
        )
        roles = (await db.execute(roles_query)).scalars().all()

        # Aggregate members_count and permissions_count
        role_ids = [r.id for r in roles]
        perm_counts: dict[uuid.UUID, int] = {}
        member_counts: dict[uuid.UUID, int] = {}

        if role_ids:
            perm_count_query = (
                select(RolePermission.role_id, func.count(RolePermission.id))
                .where(RolePermission.role_id.in_(role_ids))
                .group_by(RolePermission.role_id)
            )
            for r_id, count in (await db.execute(perm_count_query)).all():
                perm_counts[r_id] = count

            member_count_query = (
                select(UserRole.role_id, func.count(UserRole.id))
                .where(UserRole.role_id.in_(role_ids), UserRole.tenant_id == tenant_id)
                .group_by(UserRole.role_id)
            )
            for r_id, count in (await db.execute(member_count_query)).all():
                member_counts[r_id] = count

        items = [
            RoleResponse(
                id=r.id,
                tenant_id=r.tenant_id,
                name=r.name,
                code=r.code,
                description=r.description,
                is_system_template=r.is_system_template,
                is_active=r.is_active,
                can_approve_work=r.can_approve_work,
                can_access_sensitive=r.can_access_sensitive,
                members_count=member_counts.get(r.id, 0),
                permissions_count=perm_counts.get(r.id, len(r.role_permissions)),
                permissions=[
                    PermissionCatalogueItem.model_validate(rp.permission)
                    for rp in r.role_permissions
                    if rp.permission and rp.permission.is_active
                ],
            )
            for r in roles
        ]

        return RoleListResponse(roles=items, total=len(items))

    # --------------------------------------------------------------------------
    # 2. Get Role Details
    # --------------------------------------------------------------------------
    async def get_role(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        role_id: uuid.UUID,
    ) -> RoleDetailResponse:
        """Retrieves single role with assigned permissions."""
        await set_super_admin_context(db, True)

        role = (
            await db.execute(
                select(Role)
                .where(
                    Role.id == role_id,
                    (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                )
                .options(
                    selectinload(Role.role_permissions).selectinload(RolePermission.permission)
                )
            )
        ).scalar_one_or_none()

        if not role:
            raise NotFoundError("Role not found.")

        perms = [
            PermissionCatalogueItem.model_validate(rp.permission)
            for rp in role.role_permissions
            if rp.permission and rp.permission.is_active
        ]

        # Member count
        member_count = (
            await db.execute(
                select(func.count(UserRole.id)).where(
                    UserRole.role_id == role.id, UserRole.tenant_id == tenant_id
                )
            )
        ).scalar() or 0

        return RoleDetailResponse(
            id=role.id,
            tenant_id=role.tenant_id,
            name=role.name,
            code=role.code,
            description=role.description,
            is_system_template=role.is_system_template,
            is_active=role.is_active,
            can_approve_work=role.can_approve_work,
            can_access_sensitive=role.can_access_sensitive,
            members_count=member_count,
            permissions_count=len(perms),
            permissions=perms,
        )

    # --------------------------------------------------------------------------
    # 3. Create Custom Role
    # --------------------------------------------------------------------------
    async def create_role(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: CreateRoleRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> RoleDetailResponse:
        """Creates a new laboratory custom role."""
        await set_super_admin_context(db, True)

        # Unique name per tenant
        existing_name = (
            await db.execute(
                select(Role).where(
                    Role.tenant_id == tenant_id,
                    func.lower(Role.name) == payload.name.strip().lower(),
                )
            )
        ).scalar_one_or_none()
        if existing_name:
            raise ConflictError(f"A role named '{payload.name}' already exists in your facility.")

        code = (
            payload.code.strip().upper() if payload.code else f"ROLE_{uuid.uuid4().hex[:6].upper()}"
        )

        role = Role(
            tenant_id=tenant_id,
            name=payload.name.strip(),
            code=code,
            description=payload.description.strip() if payload.description else None,
            is_system_template=False,
            is_active=True,
            can_approve_work=payload.can_approve_work,
            can_access_sensitive=payload.can_access_sensitive,
            created_by_user_id=actor.user.id,
            updated_by_user_id=actor.user.id,
        )
        db.add(role)
        await db.flush()

        # Add initial permissions
        if payload.permission_ids:
            for pid in set(payload.permission_ids):
                db.add(
                    RolePermission(
                        tenant_id=tenant_id,
                        role_id=role.id,
                        permission_id=pid,
                        granted_by_user_id=actor.user.id,
                    )
                )

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=role.name,
            event_type="ROLE_CREATED",
            details={
                "role_id": str(role.id),
                "role_name": role.name,
                "role_code": role.code,
                "permission_count": len(payload.permission_ids),
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return await self.get_role(db, tenant_id, role.id)

    # --------------------------------------------------------------------------
    # 4. Clone Role from Template or Custom Role
    # --------------------------------------------------------------------------
    async def clone_role(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        source_role_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: CloneRoleRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> RoleDetailResponse:
        """Clones permissions and configuration of an existing role into a new custom tenant role."""
        await set_super_admin_context(db, True)

        source_role = (
            await db.execute(
                select(Role)
                .where(
                    Role.id == source_role_id,
                    (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                )
                .options(selectinload(Role.role_permissions))
            )
        ).scalar_one_or_none()

        if not source_role:
            raise NotFoundError("Source role to clone from not found.")

        # Check unique name in tenant
        existing = (
            await db.execute(
                select(Role).where(
                    Role.tenant_id == tenant_id,
                    func.lower(Role.name) == payload.name.strip().lower(),
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise ConflictError(f"A role named '{payload.name}' already exists in your facility.")

        code = (
            payload.code.strip().upper()
            if payload.code
            else f"CLONE_{uuid.uuid4().hex[:6].upper()}"
        )

        new_role = Role(
            tenant_id=tenant_id,
            name=payload.name.strip(),
            code=code,
            description=payload.description.strip()
            if payload.description
            else f"Cloned from {source_role.name}",
            is_system_template=False,
            is_active=True,
            can_approve_work=source_role.can_approve_work,
            can_access_sensitive=source_role.can_access_sensitive,
            created_by_user_id=actor.user.id,
            updated_by_user_id=actor.user.id,
        )
        db.add(new_role)
        await db.flush()

        # Copy permissions
        for rp in source_role.role_permissions:
            db.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=new_role.id,
                    permission_id=rp.permission_id,
                    granted_by_user_id=actor.user.id,
                )
            )

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=new_role.name,
            event_type="ROLE_CLONED",
            details={
                "source_role_id": str(source_role.id),
                "source_role_name": source_role.name,
                "new_role_id": str(new_role.id),
                "new_role_name": new_role.name,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return await self.get_role(db, tenant_id, new_role.id)

    # --------------------------------------------------------------------------
    # 5. Update Role Metadata
    # --------------------------------------------------------------------------
    async def update_role(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        role_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: UpdateRoleRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> RoleDetailResponse:
        """Modifies role display name, description, and capability flags."""
        await set_super_admin_context(db, True)

        role = (
            await db.execute(
                select(Role).where(
                    Role.id == role_id,
                    (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                )
            )
        ).scalar_one_or_none()

        if not role:
            raise NotFoundError("Role not found.")

        if role.is_system_template or role.tenant_id is None:
            raise ForbiddenError("Platform system templates cannot be modified directly.")

        # Protected LAB_ADMIN role
        if role.code == "LAB_ADMIN" and payload.is_active is False:
            raise ForbiddenError(
                "The built-in Laboratory Administrator role cannot be deactivated."
            )

        if payload.name and payload.name.strip().lower() != role.name.lower():
            dup = (
                await db.execute(
                    select(Role).where(
                        Role.tenant_id == tenant_id,
                        Role.id != role.id,
                        func.lower(Role.name) == payload.name.strip().lower(),
                    )
                )
            ).scalar_one_or_none()
            if dup:
                raise ConflictError(f"A role named '{payload.name}' already exists.")
            role.name = payload.name.strip()

        if payload.description is not None:
            role.description = payload.description.strip()
        if payload.can_approve_work is not None:
            role.can_approve_work = payload.can_approve_work
        if payload.can_access_sensitive is not None:
            role.can_access_sensitive = payload.can_access_sensitive
        if payload.is_active is not None:
            role.is_active = payload.is_active

        role.updated_by_user_id = actor.user.id
        role.updated_at = datetime.now(UTC)

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=role.name,
            event_type="ROLE_METADATA_UPDATED",
            details={"role_id": str(role.id), "name": role.name, "is_active": role.is_active},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return await self.get_role(db, tenant_id, role.id)

    # --------------------------------------------------------------------------
    # 6. Update Role Permissions
    # --------------------------------------------------------------------------
    async def update_role_permissions(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        role_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: UpdateRolePermissionsRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> RoleDetailResponse:
        """Updates the permission matrix of a role. Bumps permission_version for affected members."""
        await set_super_admin_context(db, True)

        role = (
            await db.execute(
                select(Role)
                .where(Role.id == role_id, Role.tenant_id == tenant_id)
                .options(selectinload(Role.role_permissions))
            )
        ).scalar_one_or_none()

        if not role:
            raise NotFoundError("Custom role not found.")

        if role.is_system_template:
            raise ForbiddenError("Platform system templates cannot be modified directly.")

        # PROTECT LAB_ADMIN CORE PERMISSIONS
        if role.code == "LAB_ADMIN":
            # Ensure User Management configure permission is included
            admin_perm = (
                await db.execute(
                    select(Permission.id).where(
                        Permission.module == "User Management",
                        Permission.action == "configure",
                    )
                )
            ).scalar_one_or_none()
            if admin_perm and admin_perm not in payload.permission_ids:
                raise ForbiddenError(
                    "Administrative safety guard: Laboratory Administrator must retain "
                    "'User Management:configure' privileges."
                )

        current_perm_ids = {rp.permission_id for rp in role.role_permissions}
        new_perm_ids = set(payload.permission_ids)

        removed_ids = current_perm_ids - new_perm_ids
        added_ids = new_perm_ids - current_perm_ids

        # Delete removed
        if removed_ids:
            await db.execute(
                delete(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id.in_(removed_ids),
                )
            )

        # Insert added
        if added_ids:
            for pid in added_ids:
                db.add(
                    RolePermission(
                        tenant_id=tenant_id,
                        role_id=role.id,
                        permission_id=pid,
                        granted_by_user_id=actor.user.id,
                    )
                )

        role.updated_by_user_id = actor.user.id
        role.updated_at = datetime.now(UTC)

        # BUMP PERMISSION_VERSION FOR ALL ACTIVE MEMBERS OF THIS ROLE
        member_ids_query = select(UserRole.membership_id).where(
            UserRole.role_id == role.id,
            UserRole.tenant_id == tenant_id,
        )
        affected_members = (await db.execute(member_ids_query)).scalars().all()

        if affected_members:
            await db.execute(
                update(UserTenantMembership)
                .where(UserTenantMembership.id.in_(affected_members))
                .values(permission_version=UserTenantMembership.permission_version + 1)
            )

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=role.name,
            event_type="ROLE_PERMISSIONS_UPDATED",
            details={
                "role_id": str(role.id),
                "role_name": role.name,
                "added_permissions_count": len(added_ids),
                "removed_permissions_count": len(removed_ids),
                "affected_members_count": len(affected_members),
                "reason": payload.reason,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        # Invalidate Redis permission caches for all affected members
        engine = get_permission_engine()
        for mid in affected_members:
            await engine.invalidate_cache(mid)

        return await self.get_role(db, tenant_id, role.id)

    # --------------------------------------------------------------------------
    # 7. Retire / Deactivate Role
    # --------------------------------------------------------------------------
    async def deactivate_or_delete_role(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        role_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Deactivates a role if referenced by users, or purges it if unassigned."""
        await set_super_admin_context(db, True)

        role = (
            await db.execute(
                select(Role).where(
                    Role.id == role_id,
                    (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                )
            )
        ).scalar_one_or_none()

        if not role:
            raise NotFoundError("Role not found.")

        if role.is_system_template or role.tenant_id is None:
            raise ForbiddenError("Platform system templates cannot be deleted.")

        if role.code == "LAB_ADMIN":
            raise ForbiddenError(
                "The primary Laboratory Administrator role cannot be deleted or retired."
            )

        # Check assigned members
        assigned_count = (
            await db.execute(
                select(func.count(UserRole.id)).where(
                    UserRole.role_id == role.id, UserRole.tenant_id == tenant_id
                )
            )
        ).scalar() or 0

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )

        if assigned_count > 0:
            # Soft-deactivate to preserve historical integrity
            role.is_active = False
            role.updated_by_user_id = actor.user.id
            role.updated_at = datetime.now(UTC)

            # Bump version for members so deactivated status takes immediate effect
            affected_members = (
                (
                    await db.execute(
                        select(UserRole.membership_id).where(UserRole.role_id == role.id)
                    )
                )
                .scalars()
                .all()
            )
            if affected_members:
                await db.execute(
                    update(UserTenantMembership)
                    .where(UserTenantMembership.id.in_(affected_members))
                    .values(permission_version=UserTenantMembership.permission_version + 1)
                )

            audit = AccessAuditLog(
                tenant_id=tenant_id,
                actor_user_id=actor.user.id,
                actor_name=actor_name,
                target_user_name=role.name,
                event_type="ROLE_DEACTIVATED",
                details={
                    "role_id": str(role.id),
                    "role_name": role.name,
                    "assigned_members_count": assigned_count,
                    "action": "soft_deactivated_due_to_active_assignments",
                },
                ip_address=client_ip,
                user_agent=user_agent[:500] if user_agent else None,
            )
            db.add(audit)
            await db.commit()

            engine = get_permission_engine()
            for mid in affected_members:
                await engine.invalidate_cache(mid)

            return {
                "message": f"Role '{role.name}' is assigned to {assigned_count} member(s) and has been deactivated.",
                "action": "deactivated",
                "role_id": str(role.id),
            }

        # Unassigned: Delete role and role_permissions
        await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        await db.delete(role)

        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=role.name,
            event_type="ROLE_DELETED",
            details={"role_id": str(role.id), "role_name": role.name},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return {
            "message": f"Role '{role.name}' has been permanently deleted.",
            "action": "deleted",
            "role_id": str(role.id),
        }

    # --------------------------------------------------------------------------
    # 8. Module Access Overview
    # --------------------------------------------------------------------------
    async def get_module_access_overview(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> ModuleAccessOverviewResponse:
        """Returns matrix overview of all LIMS modules and role grant states."""
        await set_super_admin_context(db, True)

        roles = (
            (
                await db.execute(
                    select(Role)
                    .where(
                        (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                        Role.is_active.is_(True),
                    )
                    .options(
                        selectinload(Role.role_permissions).selectinload(RolePermission.permission)
                    )
                    .order_by(Role.name)
                )
            )
            .scalars()
            .all()
        )

        modules_list: list[ModuleAccessOverviewItem] = []

        for mod_enum in PermissionModule:
            mod_name = mod_enum.value
            actions = ["view", "create", "edit", "delete", "approve", "export", "configure"]
            role_summaries: list[dict[str, Any]] = []

            for r in roles:
                role_grants: dict[str, bool] = {}
                for rp in r.role_permissions:
                    if rp.permission and rp.permission.module == mod_name:
                        role_grants[rp.permission.action] = True

                role_summaries.append(
                    {
                        "role_id": str(r.id),
                        "role_name": r.name,
                        "role_code": r.code,
                        "grants": role_grants,
                    }
                )

            modules_list.append(
                ModuleAccessOverviewItem(
                    module=mod_name,
                    actions=actions,
                    roles=role_summaries,
                )
            )

        return ModuleAccessOverviewResponse(modules=modules_list)

    # --------------------------------------------------------------------------
    # 9. Bulk Update Module Access
    # --------------------------------------------------------------------------
    async def bulk_update_module_access(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: BulkModuleAccessRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Enables or disables all permissions of a given module for a role."""
        await set_super_admin_context(db, True)

        role = (
            await db.execute(
                select(Role).where(Role.id == payload.role_id, Role.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()

        if not role:
            raise NotFoundError("Role not found.")

        if role.is_system_template:
            raise ForbiddenError("Platform system templates cannot be modified directly.")

        # Find all permissions for this module with matching scope
        target_perms = (
            (
                await db.execute(
                    select(Permission).where(
                        Permission.module == payload.module,
                        Permission.scope.in_([payload.scope, "all", "assigned_section"]),
                        Permission.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )

        perm_ids = [p.id for p in target_perms]

        if not payload.enabled:
            # Disable: remove role_permissions for this module
            if perm_ids:
                await db.execute(
                    delete(RolePermission).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id.in_(perm_ids),
                    )
                )
        else:
            # Enable: add role_permissions
            existing_pids = set(
                (
                    await db.execute(
                        select(RolePermission.permission_id).where(
                            RolePermission.role_id == role.id,
                            RolePermission.permission_id.in_(perm_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )

            for pid in perm_ids:
                if pid not in existing_pids:
                    db.add(
                        RolePermission(
                            tenant_id=tenant_id,
                            role_id=role.id,
                            permission_id=pid,
                            granted_by_user_id=actor.user.id,
                        )
                    )

        role.updated_by_user_id = actor.user.id
        role.updated_at = datetime.now(UTC)

        # Bump permission_version for affected members
        affected_members = (
            (await db.execute(select(UserRole.membership_id).where(UserRole.role_id == role.id)))
            .scalars()
            .all()
        )
        if affected_members:
            await db.execute(
                update(UserTenantMembership)
                .where(UserTenantMembership.id.in_(affected_members))
                .values(permission_version=UserTenantMembership.permission_version + 1)
            )

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=role.name,
            event_type="BULK_MODULE_ACCESS_UPDATED",
            details={
                "role_id": str(role.id),
                "module": payload.module,
                "enabled": payload.enabled,
                "affected_members": len(affected_members),
                "reason": payload.reason,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        for mid in affected_members:
            await engine.invalidate_cache(mid)

        return {
            "message": f"Module '{payload.module}' access {'enabled' if payload.enabled else 'disabled'} for role '{role.name}'.",
            "role_id": str(role.id),
            "module": payload.module,
            "enabled": payload.enabled,
        }


_role_service: RoleService | None = None


def get_role_service() -> RoleService:
    """Returns singleton instance of RoleService."""
    global _role_service
    if _role_service is None:
        _role_service = RoleService()
    return _role_service
