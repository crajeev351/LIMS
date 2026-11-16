"""Service layer governing Laboratory Sections, Departmental Hierarchy, and Multi-Section Access."""

import logging
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.models import Role, UserRole
from app.modules.access_control.permission_engine import get_permission_engine
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    PermissionVersion,
    UserSectionAssignment,
    UserTenantMembership,
)
from app.modules.users.section_schemas import (
    AssignSectionUsersRequest,
    AssignUserSectionsRequest,
    CreateSectionRequest,
    SectionDetailResponse,
    SectionMemberSummary,
    SectionResponse,
    UpdateSectionRequest,
    UserSectionsResponse,
)

logger = logging.getLogger("app.modules.users.sections")

DEFAULT_SECTIONS = [
    (
        "Building Materials",
        "BUILDING_MATERIALS",
        "Mechanical and physical testing of cement, concrete, aggregates, bricks, and tiles",
    ),
    (
        "Soil Testing",
        "SOIL_TESTING",
        "Geotechnical and soil mechanics testing including CBR, shear, and grain size analysis",
    ),
    (
        "Water Chemical",
        "WATER_CHEMICAL",
        "Chemical analysis of drinking, effluent, construction, and packaged water samples",
    ),
    (
        "Metal Chemical",
        "METAL_CHEMICAL",
        "Chemical composition, spectrometry, and wet analysis of metals and alloys",
    ),
    (
        "NDT",
        "NDT",
        "Non-destructive testing including ultrasonic, magnetic particle, and dye penetrant testing",
    ),
]

ELIGIBLE_MANAGER_ROLE_CODES = {
    "LAB_ADMIN",
    "TECHNICAL_MANAGER",
    "QUALITY_MANAGER",
    "SR_TECH_OFFICER",
}


class SectionService:
    """Provides business logic for section CRUD, assignment reconciliation, and permission invalidation."""

    # --------------------------------------------------------------------------
    # Default Sections Seeder
    # --------------------------------------------------------------------------
    @staticmethod
    async def seed_default_sections(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        created_by_user_id: uuid.UUID | None = None,
    ) -> list[LaboratorySection]:
        """Seeds standard default testing sections for a newly onboarded or activated laboratory."""
        await set_super_admin_context(db, True)
        sections: list[LaboratorySection] = []
        for name, code, desc in DEFAULT_SECTIONS:
            existing = (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.tenant_id == tenant_id,
                        LaboratorySection.code == code,
                    )
                )
            ).scalar_one_or_none()
            if not existing:
                sec = LaboratorySection(
                    tenant_id=tenant_id,
                    laboratory_id=laboratory_id,
                    name=name,
                    code=code,
                    description=desc,
                    is_active=True,
                    access_rules={},
                    created_by_user_id=created_by_user_id,
                )
                db.add(sec)
                sections.append(sec)
        await db.flush()
        return sections

    # --------------------------------------------------------------------------
    # Section Querying & Listing
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_sections(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> list[SectionResponse]:
        """Lists laboratory sections with manager info and member counts."""
        await set_super_admin_context(db, True)

        query = select(LaboratorySection).where(LaboratorySection.tenant_id == tenant_id)
        if not include_inactive:
            query = query.where(LaboratorySection.is_active.is_(True))
        query = query.order_by(LaboratorySection.name.asc())

        sections = (await db.execute(query)).scalars().all()
        if not sections:
            return []

        # Count assigned users per section
        sec_ids = [s.id for s in sections]
        count_query = (
            select(
                UserSectionAssignment.section_id,
                func.count(UserSectionAssignment.id).label("cnt"),
            )
            .where(
                UserSectionAssignment.tenant_id == tenant_id,
                UserSectionAssignment.section_id.in_(sec_ids),
            )
            .group_by(UserSectionAssignment.section_id)
        )
        count_map = dict((await db.execute(count_query)).all())

        # Resolve manager names
        mgr_ids = [s.section_manager_id for s in sections if s.section_manager_id]
        mgr_map: dict[uuid.UUID, str] = {}
        if mgr_ids:
            mgr_query = select(EmployeeProfile).where(EmployeeProfile.id.in_(mgr_ids))
            mgr_profiles = (await db.execute(mgr_query)).scalars().all()
            mgr_map = {p.id: p.full_name for p in mgr_profiles}

        return [
            SectionResponse(
                id=s.id,
                tenant_id=s.tenant_id,
                laboratory_id=s.laboratory_id,
                name=s.name,
                code=s.code,
                description=s.description,
                section_manager_id=s.section_manager_id,
                section_manager_name=mgr_map.get(s.section_manager_id)
                if s.section_manager_id
                else None,
                is_active=s.is_active,
                access_rules=s.access_rules or {},
                assigned_user_count=count_map.get(s.id, 0),
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
            for s in sections
        ]

    @staticmethod
    async def get_section(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
    ) -> SectionDetailResponse:
        """Retrieves details of a specific section along with its active members."""
        await set_super_admin_context(db, True)

        section = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.id == section_id,
                    LaboratorySection.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not section:
            raise NotFoundError("Laboratory section not found.")

        # Resolve manager name
        mgr_name: str | None = None
        if section.section_manager_id:
            mgr = (
                await db.execute(
                    select(EmployeeProfile).where(EmployeeProfile.id == section.section_manager_id)
                )
            ).scalar_one_or_none()
            if mgr:
                mgr_name = mgr.full_name

        # Fetch assigned members with profiles and roles
        members = await SectionService.get_section_users(db, tenant_id, section_id)

        return SectionDetailResponse(
            id=section.id,
            tenant_id=section.tenant_id,
            laboratory_id=section.laboratory_id,
            name=section.name,
            code=section.code,
            description=section.description,
            section_manager_id=section.section_manager_id,
            section_manager_name=mgr_name,
            is_active=section.is_active,
            access_rules=section.access_rules or {},
            assigned_user_count=len(members),
            created_at=section.created_at,
            updated_at=section.updated_at,
            assigned_members=members,
        )

    # --------------------------------------------------------------------------
    # Section Manager Validation Helper
    # --------------------------------------------------------------------------
    @staticmethod
    async def _validate_section_manager(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        manager_profile_id: uuid.UUID,
    ) -> EmployeeProfile:
        """Validates that a designated section manager exists in this tenant and holds an eligible role."""
        profile = (
            await db.execute(
                select(EmployeeProfile)
                .options(selectinload(EmployeeProfile.membership))
                .where(
                    EmployeeProfile.id == manager_profile_id,
                    EmployeeProfile.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not profile or not profile.membership:
            raise BadRequestError(
                "Designated section manager profile not found in this laboratory."
            )

        # Check roles of membership
        roles_query = (
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.membership_id == profile.membership.id,
                UserRole.tenant_id == tenant_id,
            )
        )
        roles = (await db.execute(roles_query)).scalars().all()

        is_eligible = profile.membership.is_initial_admin or any(
            r.code in ELIGIBLE_MANAGER_ROLE_CODES or r.can_approve_work for r in roles
        )

        if not is_eligible:
            raise BadRequestError(
                "Designated section manager must hold an eligible supervisory/technical role "
                "(e.g., Technical Manager, Quality Manager, Senior Technical Officer, or Lab Admin)."
            )

        return profile

    # --------------------------------------------------------------------------
    # Section Mutation (Create, Update, Deactivate)
    # --------------------------------------------------------------------------
    @staticmethod
    async def create_section(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: CreateSectionRequest,
        ip: str | None = None,
        ua: str | None = None,
    ) -> SectionResponse:
        """Creates a new laboratory testing section."""
        await set_super_admin_context(db, True)

        # 1. Uniqueness check for name and code
        existing = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.tenant_id == tenant_id,
                    (LaboratorySection.name == payload.name)
                    | (LaboratorySection.code == payload.code),
                )
            )
        ).scalar_one_or_none()

        if existing:
            if existing.code == payload.code:
                raise ConflictError(
                    f"A section with code '{payload.code}' already exists in this laboratory."
                )
            raise ConflictError(
                f"A section named '{payload.name}' already exists in this laboratory."
            )

        # 2. Section Manager Validation
        mgr_profile: EmployeeProfile | None = None
        if payload.section_manager_id:
            mgr_profile = await SectionService._validate_section_manager(
                db, tenant_id, payload.section_manager_id
            )

        # 3. Create Section
        section = LaboratorySection(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            name=payload.name,
            code=payload.code,
            description=payload.description,
            section_manager_id=payload.section_manager_id,
            is_active=True,
            access_rules=payload.access_rules.model_dump() if payload.access_rules else {},
            created_by_user_id=actor.user.id,
            updated_by_user_id=actor.user.id,
        )
        db.add(section)
        await db.flush()

        # 4. Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=section.name,
            event_type="SECTION_CREATED",
            details={
                "section_id": str(section.id),
                "name": section.name,
                "code": section.code,
                "section_manager_id": str(section.section_manager_id)
                if section.section_manager_id
                else None,
            },
            ip_address=ip,
            user_agent=ua[:500] if ua else None,
        )
        db.add(audit)
        await db.commit()

        return SectionResponse(
            id=section.id,
            tenant_id=section.tenant_id,
            laboratory_id=section.laboratory_id,
            name=section.name,
            code=section.code,
            description=section.description,
            section_manager_id=section.section_manager_id,
            section_manager_name=mgr_profile.full_name if mgr_profile else None,
            is_active=section.is_active,
            access_rules=section.access_rules or {},
            assigned_user_count=0,
            created_at=section.created_at,
            updated_at=section.updated_at,
        )

    @staticmethod
    async def update_section(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: UpdateSectionRequest,
        ip: str | None = None,
        ua: str | None = None,
    ) -> SectionResponse:
        """Modifies metadata, operational status, or access rules of a section."""
        await set_super_admin_context(db, True)

        section = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.id == section_id,
                    LaboratorySection.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not section:
            raise NotFoundError("Laboratory section not found.")

        # 1. Uniqueness check if name updated
        if payload.name and payload.name != section.name:
            dup = (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.tenant_id == tenant_id,
                        LaboratorySection.name == payload.name,
                        LaboratorySection.id != section.id,
                    )
                )
            ).scalar_one_or_none()
            if dup:
                raise ConflictError(
                    f"A section named '{payload.name}' already exists in this laboratory."
                )
            section.name = payload.name

        if payload.description is not None:
            section.description = payload.description

        # 2. Section Manager update & validation
        mgr_profile: EmployeeProfile | None = None
        if payload.section_manager_id is not None:
            if payload.section_manager_id != section.section_manager_id:
                mgr_profile = await SectionService._validate_section_manager(
                    db, tenant_id, payload.section_manager_id
                )
                section.section_manager_id = payload.section_manager_id
            else:
                mgr_profile = (
                    await db.execute(
                        select(EmployeeProfile).where(
                            EmployeeProfile.id == section.section_manager_id
                        )
                    )
                ).scalar_one_or_none()

        # 3. Status
        if payload.is_active is not None:
            section.is_active = payload.is_active

        # 4. Access Rules
        if payload.access_rules is not None:
            section.access_rules = payload.access_rules.model_dump()

        section.updated_by_user_id = actor.user.id
        await db.flush()

        # Count assigned users
        assigned_cnt = (
            await db.execute(
                select(func.count(UserSectionAssignment.id)).where(
                    UserSectionAssignment.tenant_id == tenant_id,
                    UserSectionAssignment.section_id == section.id,
                )
            )
        ).scalar() or 0

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=section.name,
            event_type="SECTION_UPDATED",
            details={
                "section_id": str(section.id),
                "name": section.name,
                "is_active": section.is_active,
                "section_manager_id": str(section.section_manager_id)
                if section.section_manager_id
                else None,
            },
            ip_address=ip,
            user_agent=ua[:500] if ua else None,
        )
        db.add(audit)
        await db.commit()

        return SectionResponse(
            id=section.id,
            tenant_id=section.tenant_id,
            laboratory_id=section.laboratory_id,
            name=section.name,
            code=section.code,
            description=section.description,
            section_manager_id=section.section_manager_id,
            section_manager_name=mgr_profile.full_name if mgr_profile else None,
            is_active=section.is_active,
            access_rules=section.access_rules or {},
            assigned_user_count=assigned_cnt,
            created_at=section.created_at,
            updated_at=section.updated_at,
        )

    @staticmethod
    async def deactivate_section(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        actor: AuthenticatedContext,
        ip: str | None = None,
        ua: str | None = None,
    ) -> SectionResponse:
        """Soft-deactivates an operational section. Preserves historical records and assignments."""
        await set_super_admin_context(db, True)

        section = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.id == section_id,
                    LaboratorySection.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not section:
            raise NotFoundError("Laboratory section not found.")

        section.is_active = False
        section.updated_by_user_id = actor.user.id
        await db.flush()

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=section.name,
            event_type="SECTION_DEACTIVATED",
            details={
                "section_id": str(section.id),
                "name": section.name,
                "action": "soft_deactivated_preserving_historical_records",
            },
            ip_address=ip,
            user_agent=ua[:500] if ua else None,
        )
        db.add(audit)
        await db.commit()

        return SectionResponse(
            id=section.id,
            tenant_id=section.tenant_id,
            laboratory_id=section.laboratory_id,
            name=section.name,
            code=section.code,
            description=section.description,
            section_manager_id=section.section_manager_id,
            is_active=section.is_active,
            access_rules=section.access_rules or {},
            assigned_user_count=0,
            created_at=section.created_at,
            updated_at=section.updated_at,
        )

    # --------------------------------------------------------------------------
    # Multi-Section Assignment Reconciliation
    # --------------------------------------------------------------------------
    @staticmethod
    async def get_section_users(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
    ) -> list[SectionMemberSummary]:
        """Lists all employees currently assigned to a given laboratory section."""
        await set_super_admin_context(db, True)

        # Verify section
        section = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.id == section_id,
                    LaboratorySection.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not section:
            raise NotFoundError("Laboratory section not found.")

        assignments = (
            (
                await db.execute(
                    select(UserSectionAssignment)
                    .options(
                        selectinload(UserSectionAssignment.membership).selectinload(
                            UserTenantMembership.profile
                        ),
                        selectinload(UserSectionAssignment.membership).selectinload(
                            UserTenantMembership.user
                        ),
                    )
                    .where(
                        UserSectionAssignment.tenant_id == tenant_id,
                        UserSectionAssignment.section_id == section_id,
                    )
                    .order_by(UserSectionAssignment.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

        results: list[SectionMemberSummary] = []
        for asgn in assignments:
            mem = asgn.membership
            if not mem:
                continue

            # Fetch role names
            roles = (
                (
                    await db.execute(
                        select(Role.name)
                        .join(UserRole, UserRole.role_id == Role.id)
                        .where(
                            UserRole.membership_id == mem.id,
                            UserRole.tenant_id == tenant_id,
                        )
                    )
                )
                .scalars()
                .all()
            )

            p = mem.profile
            results.append(
                SectionMemberSummary(
                    membership_id=mem.id,
                    user_id=mem.user_id,
                    email=mem.user.email if mem.user else "",
                    full_name=p.full_name if p else (mem.user.email if mem.user else ""),
                    employee_id=p.employee_id if p else None,
                    designation=p.designation if p else None,
                    role_names=list(roles),
                    assigned_at=asgn.created_at,
                )
            )

        return results

    @staticmethod
    async def assign_section_users(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: AssignSectionUsersRequest,
        ip: str | None = None,
        ua: str | None = None,
    ) -> list[SectionMemberSummary]:
        """Reconciles employees assigned to a section. Bumps permission_version and invalidates Redis cache."""
        await set_super_admin_context(db, True)

        section = (
            await db.execute(
                select(LaboratorySection).where(
                    LaboratorySection.id == section_id,
                    LaboratorySection.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not section:
            raise NotFoundError("Laboratory section not found.")

        # Validate target memberships belong to tenant
        target_mids = list(set(payload.membership_ids))
        if target_mids:
            found_members = (
                (
                    await db.execute(
                        select(UserTenantMembership.id).where(
                            UserTenantMembership.tenant_id == tenant_id,
                            UserTenantMembership.id.in_(target_mids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if len(found_members) != len(target_mids):
                raise BadRequestError(
                    "One or more membership IDs do not belong to this laboratory."
                )

        # Existing assignments
        existing_rows = (
            (
                await db.execute(
                    select(UserSectionAssignment).where(
                        UserSectionAssignment.tenant_id == tenant_id,
                        UserSectionAssignment.section_id == section_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        existing_map = {row.membership_id: row for row in existing_rows}

        to_add = [mid for mid in target_mids if mid not in existing_map]
        to_remove = [mid for mid in existing_map if mid not in target_mids]

        # Add new assignments
        for mid in to_add:
            asgn = UserSectionAssignment(
                tenant_id=tenant_id,
                membership_id=mid,
                section_id=section_id,
                assigned_by_user_id=actor.user.id,
            )
            db.add(asgn)

        # Remove deleted assignments
        for mid in to_remove:
            await db.delete(existing_map[mid])

        affected_mids = list(set(to_add + to_remove))
        if affected_mids:
            # 1. Bump permission_version in DB
            await db.execute(
                update(UserTenantMembership)
                .where(UserTenantMembership.id.in_(affected_mids))
                .values(permission_version=UserTenantMembership.permission_version + 1)
            )
            # Update PermissionVersion records if they exist
            await db.execute(
                update(PermissionVersion)
                .where(PermissionVersion.membership_id.in_(affected_mids))
                .values(version=PermissionVersion.version + 1)
            )

            # 2. Invalidate Redis permission cache synchronously
            engine = get_permission_engine()
            for mid in affected_mids:
                await engine.invalidate_cache(mid)

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_user_name=section.name,
            event_type="SECTION_USERS_UPDATED",
            details={
                "section_id": str(section.id),
                "section_name": section.name,
                "added_membership_count": len(to_add),
                "removed_membership_count": len(to_remove),
                "total_assigned": len(target_mids),
            },
            ip_address=ip,
            user_agent=ua[:500] if ua else None,
        )
        db.add(audit)
        await db.commit()

        return await SectionService.get_section_users(db, tenant_id, section_id)

    # --------------------------------------------------------------------------
    # User Section Governance & Multi-Section Reassignment
    # --------------------------------------------------------------------------
    @staticmethod
    async def get_user_sections(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        target_identifier: uuid.UUID,
    ) -> UserSectionsResponse:
        """Returns all sections assigned to an employee membership or user."""
        await set_super_admin_context(db, True)

        # Target identifier may be membership_id or user_id
        mem = (
            await db.execute(
                select(UserTenantMembership)
                .options(
                    selectinload(UserTenantMembership.profile),
                    selectinload(UserTenantMembership.user),
                )
                .where(
                    UserTenantMembership.tenant_id == tenant_id,
                    (UserTenantMembership.id == target_identifier)
                    | (UserTenantMembership.user_id == target_identifier),
                )
            )
        ).scalar_one_or_none()

        if not mem:
            raise NotFoundError("Employee membership not found in this laboratory.")

        # Fetch assigned sections
        query = (
            select(LaboratorySection)
            .join(
                UserSectionAssignment,
                UserSectionAssignment.section_id == LaboratorySection.id,
            )
            .where(
                UserSectionAssignment.membership_id == mem.id,
                UserSectionAssignment.tenant_id == tenant_id,
            )
            .order_by(LaboratorySection.name.asc())
        )
        sections = (await db.execute(query)).scalars().all()

        p_name = (
            mem.profile.full_name if mem.profile else (mem.user.email if mem.user else "Employee")
        )

        return UserSectionsResponse(
            membership_id=mem.id,
            user_id=mem.user_id,
            full_name=p_name,
            sections=[
                SectionResponse(
                    id=s.id,
                    tenant_id=s.tenant_id,
                    laboratory_id=s.laboratory_id,
                    name=s.name,
                    code=s.code,
                    description=s.description,
                    section_manager_id=s.section_manager_id,
                    is_active=s.is_active,
                    access_rules=s.access_rules or {},
                    assigned_user_count=0,
                    created_at=s.created_at,
                    updated_at=s.updated_at,
                )
                for s in sections
            ],
        )

    @staticmethod
    async def assign_user_sections(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        target_identifier: uuid.UUID,
        actor: AuthenticatedContext,
        payload: AssignUserSectionsRequest,
        ip: str | None = None,
        ua: str | None = None,
    ) -> UserSectionsResponse:
        """Assigns multiple sections to an employee. Supports 'assign_all_technical_sections' helper."""
        await set_super_admin_context(db, True)

        mem = (
            await db.execute(
                select(UserTenantMembership)
                .options(
                    selectinload(UserTenantMembership.profile),
                    selectinload(UserTenantMembership.user),
                )
                .where(
                    UserTenantMembership.tenant_id == tenant_id,
                    (UserTenantMembership.id == target_identifier)
                    | (UserTenantMembership.user_id == target_identifier),
                )
            )
        ).scalar_one_or_none()

        if not mem:
            raise NotFoundError("Employee membership not found in this laboratory.")

        # Determine target sections
        if payload.assign_all_technical_sections:
            all_sec = (
                (
                    await db.execute(
                        select(LaboratorySection.id).where(
                            LaboratorySection.tenant_id == tenant_id,
                            LaboratorySection.is_active.is_(True),
                        )
                    )
                )
                .scalars()
                .all()
            )
            target_sec_ids = list(all_sec)
        else:
            target_sec_ids = list(set(payload.section_ids))
            if target_sec_ids:
                found_secs = (
                    (
                        await db.execute(
                            select(LaboratorySection.id).where(
                                LaboratorySection.tenant_id == tenant_id,
                                LaboratorySection.id.in_(target_sec_ids),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                if len(found_secs) != len(target_sec_ids):
                    raise BadRequestError("One or more sections do not belong to this laboratory.")

        # Existing assignments for this member
        existing_rows = (
            (
                await db.execute(
                    select(UserSectionAssignment).where(
                        UserSectionAssignment.tenant_id == tenant_id,
                        UserSectionAssignment.membership_id == mem.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        existing_map = {row.section_id: row for row in existing_rows}

        to_add = [sid for sid in target_sec_ids if sid not in existing_map]
        to_remove = [sid for sid in existing_map if sid not in target_sec_ids]

        for sid in to_add:
            asgn = UserSectionAssignment(
                tenant_id=tenant_id,
                membership_id=mem.id,
                section_id=sid,
                assigned_by_user_id=actor.user.id,
            )
            db.add(asgn)

        for sid in to_remove:
            await db.delete(existing_map[sid])

        # BUMP PERMISSION VERSION & INVALIDATE CACHE
        if to_add or to_remove:
            await db.execute(
                update(UserTenantMembership)
                .where(UserTenantMembership.id == mem.id)
                .values(permission_version=UserTenantMembership.permission_version + 1)
            )
            await db.execute(
                update(PermissionVersion)
                .where(PermissionVersion.membership_id == mem.id)
                .values(version=PermissionVersion.version + 1)
            )

            # Invalidate Redis cache synchronously
            engine = get_permission_engine()
            await engine.invalidate_cache(mem.id)

        # Audit
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        target_name = (
            mem.profile.full_name if mem.profile else (mem.user.email if mem.user else "Employee")
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=mem.id,
            target_user_name=target_name,
            event_type="USER_SECTIONS_UPDATED",
            details={
                "membership_id": str(mem.id),
                "added_sections": [str(s) for s in to_add],
                "removed_sections": [str(s) for s in to_remove],
                "all_technical_sections": payload.assign_all_technical_sections,
                "total_assigned": len(target_sec_ids),
            },
            ip_address=ip,
            user_agent=ua[:500] if ua else None,
        )
        db.add(audit)
        await db.commit()

        return await SectionService.get_user_sections(db, tenant_id, mem.id)
