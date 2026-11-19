"""Service layer for Session Governance, Security Policies, and Audit Trail APIs."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    NotFoundError,
)
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    AccessAuditLog,
    LabSecurityPolicy,
    PermissionVersion,
    UserActivityLog,
    UserSession,
    UserTenantMembership,
)
from app.modules.users.security_schemas import (
    AccessAuditLogListResponse,
    AccessAuditLogResponse,
    RevokeSessionsResponse,
    SecurityPolicyResponse,
    SessionListResponse,
    UpdateSecurityPolicyRequest,
    UserActivityLogListResponse,
    UserActivityLogResponse,
    UserSessionResponse,
)

logger = logging.getLogger("app.users.security")


class SecurityGovernanceService:
    """Orchestrates employee session governance, laboratory security policies, and audit trails."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # --------------------------------------------------------------------------
    # 1. List User Sessions
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_user_sessions(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        current_session_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> SessionListResponse:
        """Returns paginated device and browser sessions for an employee."""
        await set_super_admin_context(db, True)

        # Verify membership exists in this tenant
        mem = (
            await db.execute(
                select(UserTenantMembership).where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not mem:
            raise NotFoundError("Employee record not found.")

        query = select(UserSession).where(
            UserSession.tenant_id == tenant_id,
            UserSession.membership_id == membership_id,
        )
        count_query = select(func.count(UserSession.id)).where(
            UserSession.tenant_id == tenant_id,
            UserSession.membership_id == membership_id,
        )

        if is_active is not None:
            query = query.where(UserSession.is_active.is_(is_active))
            count_query = count_query.where(UserSession.is_active.is_(is_active))

        total = (await db.execute(count_query)).scalar_one()

        offset = max(0, (page - 1) * limit)
        query = query.order_by(UserSession.created_at.desc()).offset(offset).limit(limit)
        sessions = (await db.execute(query)).scalars().all()

        results = [
            UserSessionResponse(
                id=s.id,
                membership_id=s.membership_id,
                user_id=s.user_id,
                ip_address=s.ip_address,
                user_agent=s.user_agent,
                device_info=s.device_info,
                is_active=s.is_active,
                is_current=bool(current_session_id and s.id == current_session_id),
                last_activity_at=s.last_activity_at,
                expires_at=s.expires_at,
                created_at=s.created_at,
            )
            for s in sessions
        ]

        return SessionListResponse(sessions=results, total=total)

    # --------------------------------------------------------------------------
    # 2. Revoke Single Session
    # --------------------------------------------------------------------------
    @staticmethod
    async def revoke_session(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        session_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, str]:
        """Invalidates a specific active user session."""
        await set_super_admin_context(db, True)

        sess = (
            await db.execute(
                select(UserSession).where(
                    UserSession.id == session_id,
                    UserSession.tenant_id == tenant_id,
                    UserSession.membership_id == membership_id,
                )
            )
        ).scalar_one_or_none()

        if not sess:
            raise NotFoundError("Session not found.")

        sess.is_active = False

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=membership_id,
            target_user_name=actor_name,
            event_type="SESSION_REVOKED",
            details={"session_id": str(session_id)},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return {"message": "Session successfully revoked."}

    # --------------------------------------------------------------------------
    # 3. Revoke All Sessions for User
    # --------------------------------------------------------------------------
    @staticmethod
    async def revoke_all_sessions(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        keep_current: bool = False,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> RevokeSessionsResponse:
        """Revokes all active sessions for a user, increments permission_version, and evicts cache."""
        await set_super_admin_context(db, True)

        mem = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not mem:
            raise NotFoundError("Employee record not found.")

        # Query active sessions
        sess_query = select(UserSession).where(
            UserSession.tenant_id == tenant_id,
            UserSession.membership_id == membership_id,
            UserSession.is_active.is_(True),
        )
        if keep_current and actor.session_id:
            sess_query = sess_query.where(UserSession.id != actor.session_id)

        active_sessions = (await db.execute(sess_query)).scalars().all()
        revoked_count = len(active_sessions)

        for s in active_sessions:
            s.is_active = False

        # Invalidate JWTs
        mem.permission_version += 1
        await db.execute(
            update(PermissionVersion)
            .where(PermissionVersion.membership_id == membership_id)
            .values(
                version=PermissionVersion.version + 1,
                updated_at=datetime.now(UTC),
            )
        )

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=membership_id,
            target_user_name=mem.profile.full_name if mem.profile else actor_name,
            event_type="ALL_SESSIONS_REVOKED",
            details={
                "revoked_count": revoked_count,
                "keep_current": keep_current,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        await engine.invalidate_cache(membership_id)

        return RevokeSessionsResponse(
            revoked_count=revoked_count,
            message=f"Successfully revoked {revoked_count} active session(s).",
        )

    # --------------------------------------------------------------------------
    # 4. Get Laboratory Security Policy
    # --------------------------------------------------------------------------
    @staticmethod
    async def get_security_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
    ) -> SecurityPolicyResponse:
        """Returns the active security governance policy for this laboratory."""
        await set_super_admin_context(db, True)

        policy = (
            await db.execute(
                select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()

        if not policy:
            return SecurityPolicyResponse(
                id=None,
                tenant_id=tenant_id,
                laboratory_id=laboratory_id,
                mfa_enforced=False,
                mfa_enforced_roles=["LAB_ADMIN"],
                approval_required_for_new_users=False,
                invitation_ttl_hours=24,
                max_active_sessions_per_user=5,
                session_idle_timeout_minutes=0,
                updated_at=None,
            )

        return SecurityPolicyResponse(
            id=policy.id,
            tenant_id=policy.tenant_id,
            laboratory_id=policy.laboratory_id,
            mfa_enforced=policy.mfa_enforced,
            mfa_enforced_roles=policy.mfa_enforced_roles or [],
            approval_required_for_new_users=policy.approval_required_for_new_users,
            invitation_ttl_hours=policy.invitation_ttl_hours,
            max_active_sessions_per_user=policy.max_active_sessions_per_user,
            session_idle_timeout_minutes=policy.session_idle_timeout_minutes,
            updated_at=policy.updated_at,
        )

    # --------------------------------------------------------------------------
    # 5. Update Laboratory Security Policy
    # --------------------------------------------------------------------------
    @staticmethod
    async def update_security_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: UpdateSecurityPolicyRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> SecurityPolicyResponse:
        """Updates facility security policy and writes audit log."""
        await set_super_admin_context(db, True)

        policy = (
            await db.execute(
                select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()

        now = datetime.now(UTC)
        if not policy:
            policy = LabSecurityPolicy(
                tenant_id=tenant_id,
                laboratory_id=laboratory_id,
                mfa_enforced=payload.mfa_enforced if payload.mfa_enforced is not None else False,
                mfa_enforced_roles=payload.mfa_enforced_roles
                if payload.mfa_enforced_roles is not None
                else ["LAB_ADMIN"],
                approval_required_for_new_users=payload.approval_required_for_new_users
                if payload.approval_required_for_new_users is not None
                else False,
                invitation_ttl_hours=payload.invitation_ttl_hours
                if payload.invitation_ttl_hours is not None
                else 24,
                max_active_sessions_per_user=payload.max_active_sessions_per_user
                if payload.max_active_sessions_per_user is not None
                else 5,
                session_idle_timeout_minutes=payload.session_idle_timeout_minutes
                if payload.session_idle_timeout_minutes is not None
                else 0,
                created_by_user_id=actor.user.id,
                updated_by_user_id=actor.user.id,
            )
            db.add(policy)
        else:
            if payload.mfa_enforced is not None:
                policy.mfa_enforced = payload.mfa_enforced
            if payload.mfa_enforced_roles is not None:
                policy.mfa_enforced_roles = payload.mfa_enforced_roles
            if payload.approval_required_for_new_users is not None:
                policy.approval_required_for_new_users = payload.approval_required_for_new_users
            if payload.invitation_ttl_hours is not None:
                policy.invitation_ttl_hours = payload.invitation_ttl_hours
            if payload.max_active_sessions_per_user is not None:
                policy.max_active_sessions_per_user = payload.max_active_sessions_per_user
            if payload.session_idle_timeout_minutes is not None:
                policy.session_idle_timeout_minutes = payload.session_idle_timeout_minutes
            policy.updated_by_user_id = actor.user.id
            policy.updated_at = now

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name="Laboratory Security Policy",
            event_type="SECURITY_POLICY_UPDATED",
            details={
                "mfa_enforced": policy.mfa_enforced,
                "approval_required": policy.approval_required_for_new_users,
                "ttl_hours": policy.invitation_ttl_hours,
                "max_sessions": policy.max_active_sessions_per_user,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return SecurityPolicyResponse(
            id=policy.id,
            tenant_id=policy.tenant_id,
            laboratory_id=policy.laboratory_id,
            mfa_enforced=policy.mfa_enforced,
            mfa_enforced_roles=policy.mfa_enforced_roles or [],
            approval_required_for_new_users=policy.approval_required_for_new_users,
            invitation_ttl_hours=policy.invitation_ttl_hours,
            max_active_sessions_per_user=policy.max_active_sessions_per_user,
            session_idle_timeout_minutes=policy.session_idle_timeout_minutes,
            updated_at=policy.updated_at,
        )

    # --------------------------------------------------------------------------
    # 6. List Access Audit Logs
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_audit_logs(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        target_membership_id: uuid.UUID | None = None,
        event_type: str | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> AccessAuditLogListResponse:
        """Returns paginated access audit history scoped to current tenant."""
        await set_super_admin_context(db, True)

        query = select(AccessAuditLog).where(AccessAuditLog.tenant_id == tenant_id)
        count_query = select(func.count(AccessAuditLog.id)).where(
            AccessAuditLog.tenant_id == tenant_id
        )

        if actor_user_id:
            query = query.where(AccessAuditLog.actor_user_id == actor_user_id)
            count_query = count_query.where(AccessAuditLog.actor_user_id == actor_user_id)

        if target_membership_id:
            query = query.where(AccessAuditLog.target_membership_id == target_membership_id)
            count_query = count_query.where(
                AccessAuditLog.target_membership_id == target_membership_id
            )

        if event_type:
            query = query.where(AccessAuditLog.event_type == event_type.upper())
            count_query = count_query.where(AccessAuditLog.event_type == event_type.upper())

        if from_date:
            query = query.where(AccessAuditLog.created_at >= from_date)
            count_query = count_query.where(AccessAuditLog.created_at >= from_date)

        if to_date:
            query = query.where(AccessAuditLog.created_at <= to_date)
            count_query = count_query.where(AccessAuditLog.created_at <= to_date)

        total = (await db.execute(count_query)).scalar_one()

        offset = max(0, (page - 1) * limit)
        query = query.order_by(AccessAuditLog.created_at.desc()).offset(offset).limit(limit)
        logs = (await db.execute(query)).scalars().all()

        results = [
            AccessAuditLogResponse(
                id=log.id,
                tenant_id=log.tenant_id,
                actor_user_id=log.actor_user_id,
                actor_name=log.actor_name,
                target_membership_id=log.target_membership_id,
                target_user_name=log.target_user_name,
                event_type=log.event_type,
                details=log.details or {},
                ip_address=log.ip_address,
                user_agent=log.user_agent,
                created_at=log.created_at,
            )
            for log in logs
        ]

        return AccessAuditLogListResponse(logs=results, total=total, page=page, limit=limit)

    # --------------------------------------------------------------------------
    # 7. List User Activity Logs
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_activity_logs(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID | None = None,
        module: str | None = None,
        action: str | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> UserActivityLogListResponse:
        """Returns paginated operational activity logs scoped to current tenant."""
        await set_super_admin_context(db, True)

        query = select(UserActivityLog).where(UserActivityLog.tenant_id == tenant_id)
        count_query = select(func.count(UserActivityLog.id)).where(
            UserActivityLog.tenant_id == tenant_id
        )

        if membership_id:
            query = query.where(UserActivityLog.membership_id == membership_id)
            count_query = count_query.where(UserActivityLog.membership_id == membership_id)

        if module:
            query = query.where(UserActivityLog.module.ilike(f"%{module}%"))
            count_query = count_query.where(UserActivityLog.module.ilike(f"%{module}%"))

        if action:
            query = query.where(UserActivityLog.action.ilike(f"%{action}%"))
            count_query = count_query.where(UserActivityLog.action.ilike(f"%{action}%"))

        if from_date:
            query = query.where(UserActivityLog.created_at >= from_date)
            count_query = count_query.where(UserActivityLog.created_at >= from_date)

        if to_date:
            query = query.where(UserActivityLog.created_at <= to_date)
            count_query = count_query.where(UserActivityLog.created_at <= to_date)

        total = (await db.execute(count_query)).scalar_one()

        offset = max(0, (page - 1) * limit)
        query = query.order_by(UserActivityLog.created_at.desc()).offset(offset).limit(limit)
        logs = (await db.execute(query)).scalars().all()

        results = [
            UserActivityLogResponse(
                id=log.id,
                tenant_id=log.tenant_id,
                membership_id=log.membership_id,
                user_id=log.user_id,
                actor_name=log.actor_name,
                actor_employee_id=log.actor_employee_id,
                module=log.module,
                action=log.action,
                entity_type=log.entity_type,
                entity_id=log.entity_id,
                details=log.details or {},
                ip_address=log.ip_address,
                user_agent=log.user_agent,
                created_at=log.created_at,
            )
            for log in logs
        ]

        return UserActivityLogListResponse(logs=results, total=total, page=page, limit=limit)
