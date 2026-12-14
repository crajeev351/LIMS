"""Permission Engine: Effective Permission Computation, Scopes, and Invalidation Cache."""

import json
import logging
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.modules.access_control.enums import (
    SCOPE_RANK,
    PermissionAction,
    PermissionModule,
    PermissionScope,
)
from app.modules.access_control.models import (
    Permission,
    Role,
    RolePermission,
    UserPermission,
    UserRole,
)
from app.modules.users.models import (
    UserSectionAssignment,
    UserTenantMembership,
)

logger = logging.getLogger("app.access_control.engine")

CACHE_TTL_SECONDS = 3600  # 1 hour (invalidated synchronously on version bump)


class EffectivePermissionGrant(BaseModel):
    """Details of a single action grant."""

    granted: bool = False
    scope: str = PermissionScope.OWN.value
    flags: dict[str, bool] = Field(default_factory=dict)


class EffectivePermissions(BaseModel):
    """Compiled permission matrix and capability flags for an authenticated membership."""

    membership_id: uuid.UUID
    tenant_id: uuid.UUID
    permission_version: int
    is_admin: bool = False
    modules: dict[str, dict[str, EffectivePermissionGrant]] = Field(default_factory=dict)
    flags: dict[str, bool] = Field(default_factory=dict)
    assigned_section_ids: list[str] = Field(default_factory=list)

    def has_permission(
        self,
        module: str,
        action: str,
        min_scope: PermissionScope | str | None = None,
    ) -> bool:
        """Evaluates whether the caller holds the given permission meeting minimum scope requirements."""
        mod_perms = self.modules.get(module)
        if self.is_admin:
            explicit_deny = (
                mod_perms is not None and action in mod_perms and mod_perms[action].granted is False
            )
            return not explicit_deny

        if not mod_perms:
            return False

        grant = mod_perms.get(action)
        if not grant or not grant.granted:
            return False

        if min_scope is not None:
            required_val = min_scope.value if isinstance(min_scope, PermissionScope) else min_scope
            curr_rank = SCOPE_RANK.get(grant.scope, 1)
            req_rank = SCOPE_RANK.get(required_val, 1)
            return curr_rank >= req_rank

        return True

    def get_scope(self, module: str, action: str) -> PermissionScope | None:
        """Returns the effective scope boundary for a granted permission."""
        mod_perms = self.modules.get(module)
        if not mod_perms:
            return None
        grant = mod_perms.get(action)
        if not grant or not grant.granted:
            return None
        raw_scope = grant.scope
        if raw_scope == "assigned_section":
            return PermissionScope.SECTION
        try:
            return PermissionScope(raw_scope)
        except ValueError:
            return PermissionScope.OWN


class PermissionEngine:
    """Core authorization engine computing and caching effective permissions."""

    _local_cache: dict[tuple[str, int], tuple[float, EffectivePermissions]] = {}
    _LOCAL_TTL_SECONDS: float = 60.0
    _LOCAL_MAX_ENTRIES: int = 2048

    @staticmethod
    def _cache_key(membership_id: uuid.UUID, permission_version: int) -> str:
        return f"lims:perm:{membership_id}:{permission_version}"

    @classmethod
    def _get_local_cached(
        cls, membership_id: uuid.UUID, permission_version: int
    ) -> EffectivePermissions | None:
        import time

        key = (str(membership_id), permission_version)
        entry = cls._local_cache.get(key)
        if entry is None:
            return None
        expires_at, perm = entry
        if time.monotonic() >= expires_at:
            cls._local_cache.pop(key, None)
            return None
        return perm

    @classmethod
    def _set_local_cached(
        cls,
        membership_id: uuid.UUID,
        permission_version: int,
        effective: EffectivePermissions,
    ) -> None:
        import time

        if len(cls._local_cache) >= cls._LOCAL_MAX_ENTRIES:
            cls._local_cache.clear()
        cls._local_cache[(str(membership_id), permission_version)] = (
            time.monotonic() + cls._LOCAL_TTL_SECONDS,
            effective,
        )

    async def get_effective_permissions(
        self,
        db: AsyncSession,
        membership_id: uuid.UUID,
        tenant_id: uuid.UUID,
        permission_version: int,
        use_cache: bool = True,
    ) -> EffectivePermissions:
        """Retrieves or calculates effective permissions, utilizing fast in-process + Redis cache keyed by permission_version."""
        redis = None
        cache_key = self._cache_key(membership_id, permission_version)

        if use_cache:
            local_hit = self._get_local_cached(membership_id, permission_version)
            if local_hit is not None:
                return local_hit
            try:
                redis = get_redis_client(db=0)
                cached = await redis.get(cache_key)
                if cached:
                    data = json.loads(cached)
                    parsed = EffectivePermissions.model_validate(data)
                    self._set_local_cached(membership_id, permission_version, parsed)
                    return parsed
            except Exception as exc:
                logger.warning("Redis permission cache read error (%s): %s", cache_key, exc)

        # Calculate permissions from database with super-admin bypass to load complete access topology
        await set_super_admin_context(db, True)
        try:
            membership = (
                await db.execute(
                    select(UserTenantMembership)
                    .where(
                        UserTenantMembership.id == membership_id,
                        UserTenantMembership.tenant_id == tenant_id,
                    )
                    .options(selectinload(UserTenantMembership.profile))
                )
            ).scalar_one_or_none()

            if not membership or membership.status != "ACTIVE":
                # Return empty permissions for non-active memberships
                return EffectivePermissions(
                    membership_id=membership_id,
                    tenant_id=tenant_id,
                    permission_version=permission_version,
                    is_admin=False,
                    modules={},
                    flags={},
                    assigned_section_ids=[],
                )

            # 1. Fetch assigned roles
            roles = (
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

            is_admin = membership.is_initial_admin or any(r.code == "LAB_ADMIN" for r in roles)

            # 2. Fetch section assignments
            section_rows = (
                (
                    await db.execute(
                        select(UserSectionAssignment.section_id).where(
                            UserSectionAssignment.membership_id == membership.id
                        )
                    )
                )
                .scalars()
                .all()
            )
            assigned_sections = [str(sid) for sid in section_rows]

            # 3. Compile role flags
            flags: dict[str, bool] = {
                "can_approve": any(r.can_approve_work for r in roles) or is_admin,
                "can_access_sensitive": any(r.can_access_sensitive for r in roles) or is_admin,
                "restricted_financial": False,
                "restricted_employee": False,
                "is_read_only": False,
            }

            # 4. Compile role permissions
            compiled_grants: dict[str, dict[str, EffectivePermissionGrant]] = {}

            if roles:
                role_ids = [r.id for r in roles]
                role_perms = (
                    (
                        await db.execute(
                            select(Permission)
                            .join(RolePermission, RolePermission.permission_id == Permission.id)
                            .where(
                                RolePermission.role_id.in_(role_ids),
                                Permission.is_active.is_(True),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )

                for perm in role_perms:
                    mod = perm.module
                    act = perm.action
                    scope = (
                        PermissionScope.SECTION.value
                        if perm.scope == "assigned_section"
                        else perm.scope
                    )

                    if mod not in compiled_grants:
                        compiled_grants[mod] = {}

                    if act not in compiled_grants[mod]:
                        compiled_grants[mod][act] = EffectivePermissionGrant(
                            granted=True,
                            scope=scope,
                            flags={"can_approve": act == PermissionAction.APPROVE.value},
                        )
                    else:
                        existing = compiled_grants[mod][act]
                        # Broadest scope wins
                        if SCOPE_RANK.get(scope, 1) > SCOPE_RANK.get(existing.scope, 1):
                            existing.scope = scope

            # 5. Apply UserPermission overrides (extra grants or explicit denies)
            user_overrides = (
                await db.execute(
                    select(UserPermission, Permission)
                    .join(Permission, Permission.id == UserPermission.permission_id)
                    .where(
                        UserPermission.membership_id == membership.id,
                        Permission.is_active.is_(True),
                    )
                )
            ).all()

            for u_perm, perm in user_overrides:
                mod = perm.module
                act = perm.action
                scope = (
                    PermissionScope.SECTION.value
                    if perm.scope == "assigned_section"
                    else perm.scope
                )

                if mod not in compiled_grants:
                    compiled_grants[mod] = {}

                if not u_perm.is_granted:
                    # EXPLICIT DENY: Deny overrides role grant
                    compiled_grants[mod][act] = EffectivePermissionGrant(
                        granted=False,
                        scope=PermissionScope.OWN.value,
                    )
                else:
                    # Extra grant: Add or expand scope
                    if act not in compiled_grants[mod] or not compiled_grants[mod][act].granted:
                        compiled_grants[mod][act] = EffectivePermissionGrant(
                            granted=True,
                            scope=scope,
                        )
                    else:
                        existing = compiled_grants[mod][act]
                        if SCOPE_RANK.get(scope, 1) > SCOPE_RANK.get(existing.scope, 1):
                            existing.scope = scope

            # 6. If user is Lab Admin, grant all modules and actions with scope ALL by default
            if is_admin:
                for mod_name in PermissionModule:
                    m_val = mod_name.value
                    if m_val not in compiled_grants:
                        compiled_grants[m_val] = {}
                    for act_name in PermissionAction:
                        a_val = act_name.value
                        # Only grant if not explicitly denied by UserPermission
                        existing = compiled_grants[m_val].get(a_val)
                        if existing is None or existing.granted is not False:
                            compiled_grants[m_val][a_val] = EffectivePermissionGrant(
                                granted=True,
                                scope=PermissionScope.ALL.value,
                                flags={"can_approve": True},
                            )

            effective = EffectivePermissions(
                membership_id=membership_id,
                tenant_id=tenant_id,
                permission_version=permission_version,
                is_admin=is_admin,
                modules=compiled_grants,
                flags=flags,
                assigned_section_ids=assigned_sections,
            )

            # Store in fast in-process cache and Redis
            if use_cache:
                self._set_local_cached(membership_id, permission_version, effective)
            if redis is not None:
                try:
                    await redis.set(
                        cache_key,
                        json.dumps(effective.model_dump(mode="json")),
                        ex=CACHE_TTL_SECONDS,
                    )
                except Exception as exc:
                    logger.warning("Redis permission cache write error: %s", exc)

            return effective
        finally:
            # Context is managed outside or reset
            pass

    async def invalidate_cache(
        self,
        membership_id: uuid.UUID,
        permission_version: int | None = None,
    ) -> None:
        """Invalidates cached permissions in local process memory and Redis."""
        mem_str = str(membership_id)
        if permission_version is not None:
            self._local_cache.pop((mem_str, permission_version), None)
        else:
            for k in [key for key in self._local_cache if key[0] == mem_str]:
                self._local_cache.pop(k, None)
        try:
            redis = get_redis_client(db=0)
            if permission_version is not None:
                await redis.delete(self._cache_key(membership_id, permission_version))
            else:
                pattern = f"lims:perm:{membership_id}:*"
                keys = await redis.keys(pattern)
                if keys:
                    await redis.delete(*keys)
        except Exception as exc:
            logger.warning("Failed to invalidate Redis permission cache: %s", exc)


_engine: PermissionEngine | None = None


def get_permission_engine() -> PermissionEngine:
    """Returns the singleton instance of the PermissionEngine."""
    global _engine
    if _engine is None:
        _engine = PermissionEngine()
    return _engine
