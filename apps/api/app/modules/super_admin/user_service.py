"""Business Service Layer for Platform User and Role Management."""

import secrets
import string
import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.core.exceptions import ConflictError, NotFoundError
from app.core.security.password import PasswordService
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import ActorType
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.super_admin.user_schemas import (
    PlatformRoleResponse,
    PlatformUserCreateRequest,
    PlatformUserListResponse,
    PlatformUserResponse,
    PlatformUserUpdateRequest,
)


def _generate_temporary_password() -> str:
    """Generates a high-entropy compliant password if none provided."""
    upper = secrets.choice(string.ascii_uppercase)
    lower = secrets.choice(string.ascii_lowercase)
    digit = secrets.choice(string.digits)
    symbol = secrets.choice("!@#$%^&*()-_=+")
    remaining = [
        secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*()-_=+") for _ in range(12)
    ]
    chars = [upper, lower, digit, symbol] + remaining
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


class PlatformUserService:
    """Service handling platform administrator lifecycle, MFA resets, and role assignments."""

    async def list_platform_users(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 50,
        is_active: bool | None = None,
        role_id: uuid.UUID | None = None,
        search: str | None = None,
    ) -> PlatformUserListResponse:
        await set_super_admin_context(db, True)

        query = select(PlatformAdmin).options(selectinload(PlatformAdmin.role))

        if is_active is not None:
            query = query.where(PlatformAdmin.is_active == is_active)
        if role_id is not None:
            query = query.where(PlatformAdmin.role_id == role_id)
        if search:
            pattern = f"%{search.strip()}%"
            query = query.where(
                or_(
                    PlatformAdmin.full_name.ilike(pattern),
                    PlatformAdmin.email.ilike(pattern),
                )
            )

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total_res = await db.execute(count_query)
        total = total_res.scalar_one()

        # Paginate
        query = query.order_by(PlatformAdmin.created_at.desc())
        offset = (page - 1) * page_size
        query = query.offset(offset).limit(page_size)

        result = await db.execute(query)
        admins = result.scalars().all()

        items = [
            PlatformUserResponse(
                id=a.id,
                full_name=a.full_name,
                email=a.email,
                role_id=a.role_id,
                role_name=a.role.name if a.role else None,
                role=a.role.name if a.role else None,
                is_mfa_enabled=a.is_mfa_enabled,
                is_active=a.is_active,
                last_login_at=a.last_login_at,
                created_at=a.created_at,
                updated_at=a.updated_at,
            )
            for a in admins
        ]
        total_pages = max(1, (total + page_size - 1) // page_size)

        return PlatformUserListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def get_platform_user(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
    ) -> PlatformUserResponse:
        await set_super_admin_context(db, True)
        query = (
            select(PlatformAdmin)
            .options(selectinload(PlatformAdmin.role))
            .where(PlatformAdmin.id == user_id)
        )
        res = await db.execute(query)
        admin = res.scalar_one_or_none()
        if not admin:
            raise NotFoundError(f"Platform user with ID '{user_id}' was not found.")

        return PlatformUserResponse(
            id=admin.id,
            full_name=admin.full_name,
            email=admin.email,
            role_id=admin.role_id,
            role_name=admin.role.name if admin.role else None,
            role=admin.role.name if admin.role else None,
            is_mfa_enabled=admin.is_mfa_enabled,
            is_active=admin.is_active,
            last_login_at=admin.last_login_at,
            created_at=admin.created_at,
            updated_at=admin.updated_at,
        )

    async def create_platform_user(
        self,
        db: AsyncSession,
        payload: PlatformUserCreateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> PlatformUserResponse:
        await set_super_admin_context(db, True)

        # 1. Check email uniqueness
        existing_res = await db.execute(
            select(PlatformAdmin.id).where(PlatformAdmin.email == payload.email)
        )
        if existing_res.scalar_one_or_none():
            raise ConflictError(
                message=f"Administrator with email '{payload.email}' already exists.",
                code="ADMIN_EMAIL_EXISTS",
            )

        # 2. Check role existence
        role_res = await db.execute(select(PlatformRole).where(PlatformRole.id == payload.role_id))
        role = role_res.scalar_one_or_none()
        if not role:
            raise NotFoundError(f"Platform role '{payload.role_id}' was not found.")

        # 3. Hash password
        raw_password = payload.password or _generate_temporary_password()
        password_hash = PasswordService.hash_password(raw_password)

        new_admin = PlatformAdmin(
            role_id=payload.role_id,
            full_name=payload.full_name,
            email=payload.email,
            password_hash=password_hash,
            is_mfa_enabled=False,
            is_active=True,
        )
        db.add(new_admin)
        await db.flush()

        # 4. Audit Log
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="PLATFORM_USER_CREATED",
            entity_type="platform_admin",
            entity_id=str(new_admin.id),
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            after_state={
                "id": str(new_admin.id),
                "full_name": new_admin.full_name,
                "email": new_admin.email,
                "role_id": str(new_admin.role_id),
                "role_name": role.name,
                "is_active": True,
                "is_mfa_enabled": False,
            },
        )

        await db.commit()

        return PlatformUserResponse(
            id=new_admin.id,
            full_name=new_admin.full_name,
            email=new_admin.email,
            role_id=new_admin.role_id,
            role_name=role.name,
            role=role.name,
            is_mfa_enabled=new_admin.is_mfa_enabled,
            is_active=new_admin.is_active,
            last_login_at=new_admin.last_login_at,
            created_at=new_admin.created_at,
            updated_at=new_admin.updated_at,
        )

    async def update_platform_user(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        payload: PlatformUserUpdateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> PlatformUserResponse:
        await set_super_admin_context(db, True)

        query = (
            select(PlatformAdmin)
            .options(selectinload(PlatformAdmin.role))
            .where(PlatformAdmin.id == user_id)
        )
        res = await db.execute(query)
        admin = res.scalar_one_or_none()
        if not admin:
            raise NotFoundError(f"Platform user with ID '{user_id}' was not found.")

        before_state = {
            "full_name": admin.full_name,
            "role_id": str(admin.role_id),
            "is_active": admin.is_active,
        }

        if payload.full_name is not None:
            admin.full_name = payload.full_name

        role_name = admin.role.name if admin.role else None
        if payload.role_id is not None:
            role_res = await db.execute(
                select(PlatformRole).where(PlatformRole.id == payload.role_id)
            )
            role = role_res.scalar_one_or_none()
            if not role:
                raise NotFoundError(f"Platform role '{payload.role_id}' was not found.")
            admin.role_id = payload.role_id
            admin.role = role
            role_name = role.name

        if payload.is_active is not None:
            was_active = admin.is_active
            admin.is_active = payload.is_active

            # If user was deactivated, immediately revoke all their active sessions
            if was_active and not payload.is_active:
                await db.execute(
                    update(RefreshSession)
                    .where(
                        RefreshSession.user_id == admin.id,
                        RefreshSession.user_type == ActorType.PLATFORM_ADMIN.value,
                        RefreshSession.is_revoked.is_(False),
                    )
                    .values(
                        is_revoked=True,
                    )
                )

        after_state = {
            "full_name": admin.full_name,
            "role_id": str(admin.role_id),
            "is_active": admin.is_active,
        }

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="PLATFORM_USER_UPDATED",
            entity_type="platform_admin",
            entity_id=str(admin.id),
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            before_state=before_state,
            after_state=after_state,
        )

        resp = PlatformUserResponse(
            id=admin.id,
            full_name=admin.full_name,
            email=admin.email,
            role_id=admin.role_id,
            role_name=role_name,
            role=role_name,
            is_mfa_enabled=admin.is_mfa_enabled,
            is_active=admin.is_active,
            last_login_at=admin.last_login_at,
            created_at=admin.created_at,
            updated_at=admin.updated_at,
        )

        await db.commit()

        return resp

    async def force_mfa(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> PlatformUserResponse:
        """Forces an administrator to re-enroll MFA on next login, revoking active sessions."""
        await set_super_admin_context(db, True)

        query = (
            select(PlatformAdmin)
            .options(selectinload(PlatformAdmin.role))
            .where(PlatformAdmin.id == user_id)
        )
        res = await db.execute(query)
        admin = res.scalar_one_or_none()
        if not admin:
            raise NotFoundError(f"Platform user with ID '{user_id}' was not found.")

        admin.is_mfa_enabled = False
        admin.mfa_secret = None

        # Revoke all active sessions
        await db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == admin.id,
                RefreshSession.user_type == ActorType.PLATFORM_ADMIN.value,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
            )
        )

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="PLATFORM_USER_MFA_RESET_FORCED",
            entity_type="platform_admin",
            entity_id=str(admin.id),
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={"email": admin.email, "forced_by": str(current_admin.id)},
        )

        resp = PlatformUserResponse(
            id=admin.id,
            full_name=admin.full_name,
            email=admin.email,
            role_id=admin.role_id,
            role_name=admin.role.name if admin.role else None,
            role=admin.role.name if admin.role else None,
            is_mfa_enabled=admin.is_mfa_enabled,
            is_active=admin.is_active,
            last_login_at=admin.last_login_at,
            created_at=admin.created_at,
            updated_at=admin.updated_at,
        )

        await db.commit()

        return resp

    async def revoke_user_sessions(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, str]:
        """Revokes all active refresh sessions for an administrator."""
        await set_super_admin_context(db, True)

        query = select(PlatformAdmin).where(PlatformAdmin.id == user_id)
        res = await db.execute(query)
        admin = res.scalar_one_or_none()
        if not admin:
            raise NotFoundError(f"Platform user with ID '{user_id}' was not found.")

        result = await db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == admin.id,
                RefreshSession.user_type == ActorType.PLATFORM_ADMIN.value,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
            )
        )

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="PLATFORM_USER_SESSIONS_REVOKED",
            entity_type="platform_admin",
            entity_id=str(admin.id),
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={"sessions_revoked": result.rowcount},
        )

        await db.commit()

        return {
            "message": "All active sessions revoked successfully.",
            "user_id": str(user_id),
        }

    async def list_platform_roles(
        self,
        db: AsyncSession,
    ) -> list[PlatformRoleResponse]:
        """Returns all configured system and custom administrative roles, prioritizing system roles."""
        await set_super_admin_context(db, True)
        query = select(PlatformRole).order_by(
            PlatformRole.is_system.desc(), PlatformRole.name.asc()
        )
        res = await db.execute(query)
        roles = res.scalars().all()
        return [PlatformRoleResponse.model_validate(r) for r in roles]
