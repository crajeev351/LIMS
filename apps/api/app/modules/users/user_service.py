"""Service layer for Laboratory User Management, Employee Profiles, and Account Governance."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.models import Role, UserPermission, UserRole
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.common.enums import MembershipStatus
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    PermissionVersion,
    User,
    UserInvitation,
    UserSectionAssignment,
    UserSecuritySettings,
    UserSession,
    UserTenantMembership,
)
from app.modules.users.user_schemas import (
    DirectReportSummary,
    ManagerSummary,
    UpdateUserRequest,
    UserDetailResponse,
    UserListResponse,
    UserRoleSummary,
    UserSectionSummary,
    UserStatusResponse,
    UserSummaryResponse,
)

logger = logging.getLogger("app.users.management")


class UserService:
    """Orchestrates employee listing, profile governance, reporting hierarchy, and access lifecycle."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # --------------------------------------------------------------------------
    # 1. List Laboratory Employees
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_users(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        search: str | None = None,
        section_id: uuid.UUID | None = None,
        role_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        page: int = 1,
        limit: int = 50,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
    ) -> UserListResponse:
        """Returns paginated, filtered, and searchable employee roster for current laboratory."""
        await set_super_admin_context(db, True)

        query = (
            select(UserTenantMembership)
            .join(EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id)
            .join(User, User.id == UserTenantMembership.user_id)
            .options(
                selectinload(UserTenantMembership.profile).selectinload(
                    EmployeeProfile.reporting_manager
                ),
                selectinload(UserTenantMembership.user),
            )
            .where(UserTenantMembership.tenant_id == tenant_id)
        )

        count_query = (
            select(func.count(func.distinct(UserTenantMembership.id)))
            .join(EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id)
            .join(User, User.id == UserTenantMembership.user_id)
            .where(UserTenantMembership.tenant_id == tenant_id)
        )

        # Filters
        if status_filter:
            sf = status_filter.upper()
            query = query.where(UserTenantMembership.status == sf)
            count_query = count_query.where(UserTenantMembership.status == sf)

        if section_id:
            query = query.join(
                UserSectionAssignment,
                UserSectionAssignment.membership_id == UserTenantMembership.id,
            ).where(UserSectionAssignment.section_id == section_id)
            count_query = count_query.join(
                UserSectionAssignment,
                UserSectionAssignment.membership_id == UserTenantMembership.id,
            ).where(UserSectionAssignment.section_id == section_id)

        if role_id:
            query = query.join(
                UserRole,
                UserRole.membership_id == UserTenantMembership.id,
            ).where(UserRole.role_id == role_id)
            count_query = count_query.join(
                UserRole,
                UserRole.membership_id == UserTenantMembership.id,
            ).where(UserRole.role_id == role_id)

        if search:
            term = f"%{search.strip()}%"
            search_cond = (
                (EmployeeProfile.full_name.ilike(term))
                | (EmployeeProfile.official_email.ilike(term))
                | (EmployeeProfile.employee_id.ilike(term))
                | (User.email.ilike(term))
            )
            query = query.where(search_cond)
            count_query = count_query.where(search_cond)

        total = (await db.execute(count_query)).scalar_one()

        # Sorting
        sort_column = UserTenantMembership.created_at
        if sort_by == "name":
            sort_column = EmployeeProfile.full_name
        elif sort_by == "employee_id":
            sort_column = EmployeeProfile.employee_id
        elif sort_by == "joining_date":
            sort_column = EmployeeProfile.joining_date

        if sort_dir.lower() == "asc":
            query = query.order_by(sort_column.asc())
        else:
            query = query.order_by(sort_column.desc())

        offset = max(0, (page - 1) * limit)
        query = query.offset(offset).limit(limit)
        memberships = (await db.execute(query)).scalars().all()

        if not memberships:
            return UserListResponse(users=[], total=total, page=page, limit=limit)

        mem_ids = [m.id for m in memberships]

        # Batch load assigned roles
        roles_query = (
            select(UserRole.membership_id, Role.id, Role.name, Role.code)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.membership_id.in_(mem_ids))
        )
        role_rows = (await db.execute(roles_query)).all()
        roles_map: dict[uuid.UUID, list[UserRoleSummary]] = {mid: [] for mid in mem_ids}
        for mid, rid, rname, rcode in role_rows:
            roles_map[mid].append(UserRoleSummary(id=rid, name=rname, code=rcode))

        # Batch load assigned sections
        sections_query = (
            select(
                UserSectionAssignment.membership_id,
                LaboratorySection.id,
                LaboratorySection.name,
                LaboratorySection.code,
            )
            .join(LaboratorySection, LaboratorySection.id == UserSectionAssignment.section_id)
            .where(UserSectionAssignment.membership_id.in_(mem_ids))
        )
        sec_rows = (await db.execute(sections_query)).all()
        secs_map: dict[uuid.UUID, list[UserSectionSummary]] = {mid: [] for mid in mem_ids}
        for mid, sid, sname, scode in sec_rows:
            secs_map[mid].append(UserSectionSummary(id=sid, name=sname, code=scode))

        # Construct summaries
        user_summaries: list[UserSummaryResponse] = []
        for m in memberships:
            prof = m.profile
            mgr_summary = None
            if prof and prof.reporting_manager:
                mgr = prof.reporting_manager
                mgr_summary = ManagerSummary(
                    id=mgr.id,
                    employee_id=mgr.employee_id,
                    full_name=mgr.full_name,
                    designation=mgr.designation,
                )

            summary = UserSummaryResponse(
                id=prof.id if prof else m.id,
                membership_id=m.id,
                user_id=m.user_id,
                employee_id=prof.employee_id if prof else "N/A",
                full_name=prof.full_name if prof else m.user.email,
                email=prof.official_email if prof else m.user.email,
                designation=prof.designation if prof else None,
                department=prof.department if prof else None,
                status=m.status,
                employment_status=prof.employment_status if prof else "FULL_TIME",
                roles=roles_map.get(m.id, []),
                sections=secs_map.get(m.id, []),
                reporting_manager=mgr_summary,
                security_status=prof.security_status if prof else "HEALTHY",
                last_login_at=prof.last_login_at if prof else None,
                created_at=m.created_at,
            )
            user_summaries.append(summary)

        return UserListResponse(users=user_summaries, total=total, page=page, limit=limit)

    # --------------------------------------------------------------------------
    # 2. Get Employee Detail
    # --------------------------------------------------------------------------
    @staticmethod
    async def get_user(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
    ) -> UserDetailResponse:
        """Returns deep profile for a specific laboratory employee."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(
                    selectinload(UserTenantMembership.profile).selectinload(
                        EmployeeProfile.reporting_manager
                    ),
                    selectinload(UserTenantMembership.user),
                )
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        prof = membership.profile
        if not prof:
            raise NotFoundError("Employee profile record not found.")

        # Reporting manager
        mgr_summary = None
        if prof.reporting_manager:
            mgr = prof.reporting_manager
            mgr_summary = ManagerSummary(
                id=mgr.id,
                employee_id=mgr.employee_id,
                full_name=mgr.full_name,
                designation=mgr.designation,
            )

        # Direct reports
        reports_query = select(EmployeeProfile).where(
            EmployeeProfile.reporting_manager_id == prof.id,
            EmployeeProfile.tenant_id == tenant_id,
        )
        reports = (await db.execute(reports_query)).scalars().all()
        direct_reports = [
            DirectReportSummary(
                id=r.id,
                employee_id=r.employee_id,
                full_name=r.full_name,
                designation=r.designation,
                email=r.official_email,
            )
            for r in reports
        ]

        # Roles
        roles_query = (
            select(Role.id, Role.name, Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.membership_id == membership.id)
        )
        role_rows = (await db.execute(roles_query)).all()
        roles = [UserRoleSummary(id=r[0], name=r[1], code=r[2]) for r in role_rows]

        # Sections
        sections_query = (
            select(LaboratorySection.id, LaboratorySection.name, LaboratorySection.code)
            .join(
                UserSectionAssignment,
                UserSectionAssignment.section_id == LaboratorySection.id,
            )
            .where(UserSectionAssignment.membership_id == membership.id)
        )
        sec_rows = (await db.execute(sections_query)).all()
        sections = [UserSectionSummary(id=s[0], name=s[1], code=s[2]) for s in sec_rows]

        # Active sessions
        session_count = (
            await db.execute(
                select(func.count(UserSession.id)).where(
                    UserSession.membership_id == membership.id,
                    UserSession.is_active.is_(True),
                )
            )
        ).scalar_one()

        return UserDetailResponse(
            id=prof.id,
            membership_id=membership.id,
            user_id=membership.user_id,
            employee_id=prof.employee_id,
            full_name=prof.full_name,
            email=prof.official_email,
            mobile_number=prof.mobile_number,
            designation=prof.designation,
            department=prof.department,
            joining_date=prof.joining_date,
            employment_status=prof.employment_status,
            status=membership.status,
            is_initial_admin=membership.is_initial_admin,
            permission_version=membership.permission_version,
            roles=roles,
            sections=sections,
            reporting_manager=mgr_summary,
            direct_reports=direct_reports,
            profile_photo_url=prof.profile_photo_url,
            security_status=prof.security_status,
            active_session_count=session_count,
            last_login_at=prof.last_login_at,
            created_at=membership.created_at,
            updated_at=membership.updated_at,
        )

    # --------------------------------------------------------------------------
    # 3. Update Employee Record
    # --------------------------------------------------------------------------
    async def update_user(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: UpdateUserRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserDetailResponse:
        """Updates employee profile attributes, reporting hierarchy, roles, and sections."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        prof = membership.profile
        if not prof:
            raise NotFoundError("Employee profile not found.")

        # 1. Update basic profile fields
        if payload.full_name is not None:
            prof.full_name = payload.full_name.strip()
        if payload.designation is not None:
            prof.designation = payload.designation.strip()
        if payload.department is not None:
            prof.department = payload.department.strip()
        if payload.mobile_number is not None:
            prof.mobile_number = payload.mobile_number.strip()
        if payload.employment_status is not None:
            prof.employment_status = payload.employment_status.value

        # 2. Hierarchy updates with Cycle Detection
        if payload.clear_reporting_manager:
            prof.reporting_manager_id = None
        elif payload.reporting_manager_id is not None:
            if payload.reporting_manager_id == prof.id:
                raise BadRequestError("An employee cannot be their own reporting manager.")

            target_mgr = (
                await db.execute(
                    select(EmployeeProfile).where(
                        EmployeeProfile.id == payload.reporting_manager_id,
                        EmployeeProfile.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not target_mgr:
                raise BadRequestError("Designated reporting manager profile was not found.")

            # Walk manager ancestor chain to prevent cycles
            visited: set[uuid.UUID] = {prof.id}
            curr_id: uuid.UUID | None = payload.reporting_manager_id
            while curr_id:
                if curr_id in visited:
                    raise BadRequestError(
                        "Circular reporting hierarchy detected: employee cannot report to a subordinate."
                    )
                visited.add(curr_id)
                curr_mgr = (
                    await db.execute(
                        select(EmployeeProfile.reporting_manager_id).where(
                            EmployeeProfile.id == curr_id,
                            EmployeeProfile.tenant_id == tenant_id,
                        )
                    )
                ).scalar_one_or_none()
                curr_id = curr_mgr

            prof.reporting_manager_id = payload.reporting_manager_id

        roles_updated = False
        # 3. Update Roles (with Last Admin Protection)
        if payload.role_ids is not None:
            new_roles = (
                (
                    await db.execute(
                        select(Role).where(
                            Role.id.in_(payload.role_ids),
                            (Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)),
                            Role.is_active.is_(True),
                        )
                    )
                )
                .scalars()
                .all()
            )

            if len(new_roles) != len(payload.role_ids):
                raise BadRequestError("One or more assigned role IDs are invalid or inactive.")

            # Check if current user is an active admin and will lose admin role
            current_role_codes = (
                (
                    await db.execute(
                        select(Role.code)
                        .join(UserRole, UserRole.role_id == Role.id)
                        .where(UserRole.membership_id == membership.id)
                    )
                )
                .scalars()
                .all()
            )

            is_admin = any(c == "LAB_ADMIN" for c in current_role_codes)
            will_be_admin = any(r.code == "LAB_ADMIN" for r in new_roles)

            if (
                is_admin
                and not will_be_admin
                and membership.status == MembershipStatus.ACTIVE.value
            ):
                # Count other active admins in laboratory
                other_admins_count = (
                    await db.execute(
                        select(func.count(func.distinct(UserTenantMembership.id)))
                        .join(UserRole, UserRole.membership_id == UserTenantMembership.id)
                        .join(Role, Role.id == UserRole.role_id)
                        .where(
                            UserTenantMembership.tenant_id == tenant_id,
                            UserTenantMembership.status == MembershipStatus.ACTIVE.value,
                            UserTenantMembership.id != membership.id,
                            Role.code == "LAB_ADMIN",
                        )
                    )
                ).scalar_one()

                if other_admins_count == 0:
                    raise ConflictError(
                        "Cannot remove Administrator role: this user is the sole active "
                        "Laboratory Administrator in this facility."
                    )

            # Replace roles
            await db.execute(delete(UserRole).where(UserRole.membership_id == membership.id))
            for r in new_roles:
                db.add(
                    UserRole(
                        tenant_id=tenant_id,
                        membership_id=membership.id,
                        role_id=r.id,
                        assigned_by_user_id=actor.user.id,
                    )
                )

            # Invalidate JWT/permissions
            membership.permission_version += 1
            await db.execute(
                update(PermissionVersion)
                .where(PermissionVersion.membership_id == membership.id)
                .values(
                    version=PermissionVersion.version + 1,
                    updated_at=datetime.now(UTC),
                )
            )
            roles_updated = True

        # 4. Update Sections
        if payload.section_ids is not None:
            new_sections = (
                (
                    await db.execute(
                        select(LaboratorySection).where(
                            LaboratorySection.id.in_(payload.section_ids),
                            LaboratorySection.tenant_id == tenant_id,
                            LaboratorySection.is_active.is_(True),
                        )
                    )
                )
                .scalars()
                .all()
            )

            if len(new_sections) != len(payload.section_ids):
                raise BadRequestError("One or more assigned section IDs are invalid or inactive.")

            await db.execute(
                delete(UserSectionAssignment).where(
                    UserSectionAssignment.membership_id == membership.id
                )
            )
            for s in new_sections:
                db.add(
                    UserSectionAssignment(
                        tenant_id=tenant_id,
                        membership_id=membership.id,
                        section_id=s.id,
                        assigned_by_user_id=actor.user.id,
                    )
                )

        membership.updated_by_user_id = actor.user.id
        membership.updated_at = datetime.now(UTC)

        # 5. Audit Logging
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=membership.id,
            target_user_name=prof.full_name,
            event_type="USER_UPDATED",
            details={
                "membership_id": str(membership.id),
                "roles_updated": roles_updated,
                "sections_updated": payload.section_ids is not None,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        if roles_updated:
            engine = get_permission_engine()
            await engine.invalidate_cache(membership.id)

        return await self.get_user(db, tenant_id, membership.id)

    # --------------------------------------------------------------------------
    # 4. Suspend User Account
    # --------------------------------------------------------------------------
    async def suspend_user(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        reason: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserStatusResponse:
        """Temporarily suspends an employee account and immediately invalidates active sessions."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        if membership.status == MembershipStatus.DEACTIVATED.value:
            raise ConflictError("Cannot suspend an already deactivated employee account.")

        if membership.status == MembershipStatus.SUSPENDED.value:
            raise ConflictError("Employee account is already suspended.")

        # Last Admin Protection
        is_admin = (
            await db.execute(
                select(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    UserRole.membership_id == membership.id,
                    Role.code == "LAB_ADMIN",
                )
            )
        ).scalar_one_or_none()

        if is_admin:
            other_admins = (
                await db.execute(
                    select(func.count(func.distinct(UserTenantMembership.id)))
                    .join(UserRole, UserRole.membership_id == UserTenantMembership.id)
                    .join(Role, Role.id == UserRole.role_id)
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.status == MembershipStatus.ACTIVE.value,
                        UserTenantMembership.id != membership.id,
                        Role.code == "LAB_ADMIN",
                    )
                )
            ).scalar_one()

            if other_admins == 0:
                raise ConflictError("Cannot suspend the sole active Laboratory Administrator.")

        prev_status = membership.status
        membership.status = MembershipStatus.SUSPENDED.value
        membership.permission_version += 1
        membership.updated_by_user_id = actor.user.id
        membership.updated_at = datetime.now(UTC)

        # Invalidate sessions
        await db.execute(
            update(UserSession)
            .where(UserSession.membership_id == membership.id)
            .values(is_active=False)
        )

        # Bump permission version counter
        await db.execute(
            update(PermissionVersion)
            .where(PermissionVersion.membership_id == membership.id)
            .values(
                version=PermissionVersion.version + 1,
                updated_at=datetime.now(UTC),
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
            target_membership_id=membership.id,
            target_user_name=membership.profile.full_name if membership.profile else None,
            event_type="USER_SUSPENDED",
            details={"reason": reason, "previous_status": prev_status},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        await engine.invalidate_cache(membership.id)

        return UserStatusResponse(
            membership_id=membership.id,
            user_id=membership.user_id,
            status=membership.status,
            previous_status=prev_status,
            message="Employee account has been suspended.",
        )

    # --------------------------------------------------------------------------
    # 5. Reactivate Suspended Account
    # --------------------------------------------------------------------------
    async def activate_user(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserStatusResponse:
        """Restores a suspended employee account back to active status."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        if membership.status == MembershipStatus.ACTIVE.value:
            raise ConflictError("Employee account is already active.")

        prev_status = membership.status
        membership.status = MembershipStatus.ACTIVE.value
        membership.permission_version += 1
        membership.updated_by_user_id = actor.user.id
        membership.updated_at = datetime.now(UTC)

        # Bump permission version counter
        await db.execute(
            update(PermissionVersion)
            .where(PermissionVersion.membership_id == membership.id)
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
            target_membership_id=membership.id,
            target_user_name=membership.profile.full_name if membership.profile else None,
            event_type="USER_ACTIVATED",
            details={"previous_status": prev_status},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        await engine.invalidate_cache(membership.id)

        return UserStatusResponse(
            membership_id=membership.id,
            user_id=membership.user_id,
            status=membership.status,
            previous_status=prev_status,
            message="Employee account has been restored to active status.",
        )

    # --------------------------------------------------------------------------
    # 6. Deactivate User Account (Soft Deletion with Last Admin Protection)
    # --------------------------------------------------------------------------
    async def deactivate_user(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        reason: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserStatusResponse:
        """Permanently deactivates an employee account with Last Admin Protection."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        if membership.status == MembershipStatus.DEACTIVATED.value:
            raise ConflictError("Employee account is already deactivated.")

        # Last Admin Protection
        is_admin = (
            await db.execute(
                select(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    UserRole.membership_id == membership.id,
                    Role.code == "LAB_ADMIN",
                )
            )
        ).scalar_one_or_none()

        if is_admin:
            other_admins = (
                await db.execute(
                    select(func.count(func.distinct(UserTenantMembership.id)))
                    .join(UserRole, UserRole.membership_id == UserTenantMembership.id)
                    .join(Role, Role.id == UserRole.role_id)
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.status == MembershipStatus.ACTIVE.value,
                        UserTenantMembership.id != membership.id,
                        Role.code == "LAB_ADMIN",
                    )
                )
            ).scalar_one()

            if other_admins == 0:
                raise ConflictError("Cannot deactivate the sole active Laboratory Administrator.")

        prev_status = membership.status
        membership.status = MembershipStatus.DEACTIVATED.value
        membership.permission_version += 1
        membership.updated_by_user_id = actor.user.id
        membership.updated_at = datetime.now(UTC)

        # Invalidate active sessions
        await db.execute(
            update(UserSession)
            .where(UserSession.membership_id == membership.id)
            .values(is_active=False)
        )

        # Bump permission version counter
        await db.execute(
            update(PermissionVersion)
            .where(PermissionVersion.membership_id == membership.id)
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
            target_membership_id=membership.id,
            target_user_name=membership.profile.full_name if membership.profile else None,
            event_type="USER_DEACTIVATED",
            details={"reason": reason, "previous_status": prev_status},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        await engine.invalidate_cache(membership.id)

        return UserStatusResponse(
            membership_id=membership.id,
            user_id=membership.user_id,
            status=membership.status,
            previous_status=prev_status,
            message="Employee account has been deactivated.",
        )

    # --------------------------------------------------------------------------
    # 7. Permanently Delete Employee Account
    # --------------------------------------------------------------------------
    async def delete_user(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserStatusResponse:
        """Permanently deletes an employee account with Last Admin Protection."""
        await set_super_admin_context(db, True)

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Employee record not found.")

        # Last Admin Protection
        is_admin = (
            await db.execute(
                select(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    UserRole.membership_id == membership.id,
                    Role.code == "LAB_ADMIN",
                )
            )
        ).scalar_one_or_none()

        if is_admin:
            other_admins = (
                await db.execute(
                    select(func.count(func.distinct(UserTenantMembership.id)))
                    .join(UserRole, UserRole.membership_id == UserTenantMembership.id)
                    .join(Role, Role.id == UserRole.role_id)
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.status == MembershipStatus.ACTIVE.value,
                        UserTenantMembership.id != membership.id,
                        Role.code == "LAB_ADMIN",
                    )
                )
            ).scalar_one()

            if other_admins == 0:
                raise ConflictError("Cannot delete the sole active Laboratory Administrator.")

        emp_name = membership.profile.full_name if membership.profile else "Employee"
        profile_id = membership.profile.id if membership.profile else None
        user_id = membership.user_id
        prev_status = membership.status

        # 1. Clear reporting hierarchy if this employee manages others
        if profile_id:
            await db.execute(
                update(EmployeeProfile)
                .where(EmployeeProfile.reporting_manager_id == profile_id)
                .values(reporting_manager_id=None)
            )
            # 2. Clear section manager reference
            await db.execute(
                update(LaboratorySection)
                .where(LaboratorySection.section_manager_id == profile_id)
                .values(section_manager_id=None)
            )

        # 3. Clean up invitations for this membership
        await db.execute(
            delete(UserInvitation).where(UserInvitation.membership_id == membership.id)
        )

        # 4. Clean up sessions
        await db.execute(delete(UserSession).where(UserSession.membership_id == membership.id))

        # 5. Clean up roles
        await db.execute(delete(UserRole).where(UserRole.membership_id == membership.id))

        # 6. Clean up user permissions overrides
        await db.execute(
            delete(UserPermission).where(UserPermission.membership_id == membership.id)
        )

        # 7. Clean up section assignments
        await db.execute(
            delete(UserSectionAssignment).where(
                UserSectionAssignment.membership_id == membership.id
            )
        )

        # 8. Clean up security settings
        await db.execute(
            delete(UserSecuritySettings).where(UserSecuritySettings.membership_id == membership.id)
        )

        # 9. Clean up permission versions
        await db.execute(
            delete(PermissionVersion).where(PermissionVersion.membership_id == membership.id)
        )

        # 10. Delete profile and membership
        if profile_id:
            await db.execute(delete(EmployeeProfile).where(EmployeeProfile.id == profile_id))
        await db.execute(
            delete(UserTenantMembership).where(UserTenantMembership.id == membership.id)
        )

        # 12. Record audit log
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=None,
            target_user_name=emp_name,
            event_type="USER_DELETED",
            details={"deleted_employee_name": emp_name, "membership_id": str(membership_id)},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        engine = get_permission_engine()
        await engine.invalidate_cache(membership_id)

        return UserStatusResponse(
            membership_id=membership_id,
            user_id=user_id,
            status="DELETED",
            previous_status=prev_status,
            message=f"Employee {emp_name} has been permanently deleted.",
        )
