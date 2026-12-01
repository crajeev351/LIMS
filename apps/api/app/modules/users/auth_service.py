"""Unified Multi-Tenant Identity, Authentication Core, and Session Governance Service."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security.jwt import AUDIENCE_LAB, JwtService, get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.models import Role, UserRole
from app.modules.common.enums import MembershipStatus
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.users.auth_schemas import (
    MembershipSelectionResponse,
    MembershipSummary,
    SelectMembershipRequest,
    UserProfileResponse,
    UserTokenResponse,
)
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserActivityLog,
    UserSectionAssignment,
    UserSession,
    UserTenantMembership,
)

logger = logging.getLogger("app.users.auth")

SELECTION_TOKEN_AUDIENCE = "imperium:membership-selection"  # noqa: S105


def parse_device_info(user_agent: str | None) -> str:
    """Extracts human-readable client OS and browser information from User-Agent string."""
    if not user_agent:
        return "Unknown Device / API Client"

    ua = user_agent.lower()
    os_name = "Unknown OS"
    if "windows" in ua:
        os_name = "Windows"
    elif "macintosh" in ua or "mac os" in ua:
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"
    elif "android" in ua:
        os_name = "Android"
    elif "iphone" in ua or "ipad" in ua:
        os_name = "iOS"

    browser = "Unknown Browser"
    if "edg/" in ua:
        browser = "Microsoft Edge"
    elif "chrome/" in ua and "edg/" not in ua:
        browser = "Google Chrome"
    elif "firefox/" in ua:
        browser = "Mozilla Firefox"
    elif "safari/" in ua and "chrome/" not in ua:
        browser = "Apple Safari"

    return f"{browser} on {os_name}"


class UnifiedAuthService:
    """Core Authentication service providing multi-tenant login, session rotation, and tenant switching."""

    def __init__(
        self,
        settings: Settings | None = None,
        jwt_service: JwtService | None = None,
        hasher: PasswordService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.jwt_service = jwt_service or get_jwt_service(self.settings)
        self.hasher = hasher or PasswordService(settings=self.settings)

    # --------------------------------------------------------------------------
    # 1. Unified User Login
    # --------------------------------------------------------------------------
    async def login(
        self,
        db: AsyncSession,
        email: str,
        password: str,
        target_membership_id: uuid.UUID | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserTokenResponse | MembershipSelectionResponse:
        """Authenticates user credentials against the global identity table and resolves memberships."""
        await set_super_admin_context(db, True)
        normalized_email = email.strip().lower()

        # 1. Fetch user by canonical normalized email with super-admin bypass to see global users
        user = (
            await db.execute(select(User).where(User.normalized_email == normalized_email))
        ).scalar_one_or_none()

        # 2. Timing-safe password verification
        if not user:
            self.hasher.dummy_verify()
            raise UnauthorizedError("Invalid email or password.")

        if not self.hasher.verify(password, user.password_hash):
            raise UnauthorizedError("Invalid email or password.")

        if not user.is_active:
            raise ForbiddenError("Global user account is deactivated.")

        # 3. Retrieve all memberships for this user
        stmt = (
            select(UserTenantMembership)
            .where(UserTenantMembership.user_id == user.id)
            .options(
                selectinload(UserTenantMembership.profile),
            )
        )
        memberships = (await db.execute(stmt)).scalars().all()

        if not memberships:
            raise ForbiddenError("No laboratory memberships found for this account.")

        # Check if any memberships are active vs suspended vs deactivated
        active_memberships: list[UserTenantMembership] = []
        has_suspended = False

        for m in memberships:
            if m.status == MembershipStatus.ACTIVE.value:
                active_memberships.append(m)
            elif m.status == MembershipStatus.SUSPENDED.value:
                has_suspended = True

        if not active_memberships:
            if has_suspended:
                raise ForbiddenError("Your account in this laboratory is currently suspended.")
            raise ForbiddenError("No active laboratory memberships found for this account.")

        # 4. If target_membership_id is specified, validate and directly select it
        selected_membership: UserTenantMembership | None = None
        if target_membership_id:
            for m in active_memberships:
                if m.id == target_membership_id:
                    selected_membership = m
                    break
            if not selected_membership:
                raise UnauthorizedError("Invalid or inactive laboratory membership selected.")

        # 5. If user has exactly one active membership, select it automatically
        elif len(active_memberships) == 1:
            selected_membership = active_memberships[0]

        # 6. If user has multiple active memberships and didn't specify one, return selection challenge
        else:
            summaries: list[MembershipSummary] = []
            for m in active_memberships:
                summaries.append(await self._build_membership_summary(db, m))

            selection_token = self.jwt_service.create_access_token(
                subject=str(user.id),
                audience=AUDIENCE_LAB,
                expires_delta=timedelta(minutes=5),
                additional_claims={"typ": "selection_challenge"},
            )

            return MembershipSelectionResponse(
                requires_membership_selection=True,
                user_id=user.id,
                email=user.email,
                selection_token=selection_token,
                memberships=summaries,
            )

        # 7. Complete login into selected membership
        return await self._create_user_session_and_tokens(
            db=db,
            user=user,
            membership=selected_membership,
            client_ip=client_ip,
            user_agent=user_agent,
        )

    # --------------------------------------------------------------------------
    # 2. Complete Login after Membership Selection
    # --------------------------------------------------------------------------
    async def complete_membership_selection(
        self,
        db: AsyncSession,
        payload: SelectMembershipRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserTokenResponse:
        """Validates selection token and establishes session in chosen laboratory."""
        await set_super_admin_context(db, True)
        try:
            token_claims = self.jwt_service.decode_access_token(
                token=payload.selection_token,
                expected_audience=AUDIENCE_LAB,
            )
        except Exception as exc:
            raise UnauthorizedError(
                f"Invalid or expired membership selection token: {exc}"
            ) from exc

        if token_claims.get("sub") != str(payload.user_id):
            raise UnauthorizedError("Selection token does not match user identity.")

        user = (
            await db.execute(select(User).where(User.id == payload.user_id))
        ).scalar_one_or_none()
        if not user or not user.is_active:
            raise UnauthorizedError("User identity invalid or deactivated.")

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .where(
                    UserTenantMembership.id == payload.membership_id,
                    UserTenantMembership.user_id == user.id,
                )
                .options(selectinload(UserTenantMembership.profile))
            )
        ).scalar_one_or_none()

        if not membership:
            raise UnauthorizedError("Selected membership not found.")

        if membership.status != MembershipStatus.ACTIVE.value:
            raise ForbiddenError(f"Selected membership is not active ({membership.status}).")

        return await self._create_user_session_and_tokens(
            db=db,
            user=user,
            membership=membership,
            client_ip=client_ip,
            user_agent=user_agent,
        )

    # --------------------------------------------------------------------------
    # 3. Switch Active Laboratory Membership
    # --------------------------------------------------------------------------
    async def switch_membership(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        target_membership_id: uuid.UUID,
        current_session_id: uuid.UUID | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserTokenResponse:
        """Transitions an authenticated user session into a different laboratory membership."""
        await set_super_admin_context(db, True)
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not user or not user.is_active:
            raise UnauthorizedError("User identity is inactive.")

        target_membership = (
            await db.execute(
                select(UserTenantMembership)
                .where(
                    UserTenantMembership.id == target_membership_id,
                    UserTenantMembership.user_id == user_id,
                )
                .options(selectinload(UserTenantMembership.profile))
            )
        ).scalar_one_or_none()

        if not target_membership:
            raise NotFoundError("Target laboratory membership not found.")

        if target_membership.status != MembershipStatus.ACTIVE.value:
            raise ForbiddenError(f"Target laboratory membership is {target_membership.status}.")

        # Invalidate current session if passed
        if current_session_id:
            await db.execute(
                update(UserSession)
                .where(UserSession.id == current_session_id)
                .values(is_active=False)
            )

        return await self._create_user_session_and_tokens(
            db=db,
            user=user,
            membership=target_membership,
            client_ip=client_ip,
            user_agent=user_agent,
        )

    # --------------------------------------------------------------------------
    # 4. Token Refresh & Reuse Detection
    # --------------------------------------------------------------------------
    async def refresh_access_token(
        self,
        db: AsyncSession,
        refresh_token: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserTokenResponse:
        """Rotates refresh token and issues a new access token with updated permission version."""
        await set_super_admin_context(db, True)
        if not refresh_token:
            raise UnauthorizedError("Refresh token is required.")

        token_hash = self.jwt_service.hash_refresh_token(refresh_token)

        session = (
            await db.execute(
                select(UserSession).where(UserSession.refresh_token_hash == token_hash)
            )
        ).scalar_one_or_none()

        if not session:
            raise UnauthorizedError("Invalid or unknown refresh token.")

        now = datetime.now(UTC)

        # REUSE DETECTION: If token was already revoked/rotated, compromise suspected!
        if not session.is_active:
            logger.warning(
                "Refresh token reuse detected for membership %s, user %s! Revoking all sessions.",
                session.membership_id,
                session.user_id,
            )
            # Revoke all active sessions for this membership as security countermeasure
            await db.execute(
                update(UserSession)
                .where(UserSession.membership_id == session.membership_id)
                .values(is_active=False)
            )
            await db.commit()
            raise UnauthorizedError("Compromised or revoked refresh token presented.")

        if session.expires_at < now:
            session.is_active = False
            await db.commit()
            raise UnauthorizedError("Refresh token has expired.")

        # Load membership and user
        membership = (
            await db.execute(
                select(UserTenantMembership)
                .where(UserTenantMembership.id == session.membership_id)
                .options(selectinload(UserTenantMembership.profile))
            )
        ).scalar_one_or_none()

        if not membership or membership.status != MembershipStatus.ACTIVE.value:
            session.is_active = False
            await db.commit()
            raise ForbiddenError("Laboratory membership is no longer active.")

        user = (
            await db.execute(select(User).where(User.id == session.user_id))
        ).scalar_one_or_none()
        if not user or not user.is_active:
            session.is_active = False
            await db.commit()
            raise ForbiddenError("Global user identity is deactivated.")

        # Invalidate current session (Rotation)
        session.is_active = False

        # Issue new token pair
        return await self._create_user_session_and_tokens(
            db=db,
            user=user,
            membership=membership,
            client_ip=client_ip or session.ip_address,
            user_agent=user_agent or session.user_agent,
        )

    # --------------------------------------------------------------------------
    # 5. Session Logout
    # --------------------------------------------------------------------------
    async def logout(self, db: AsyncSession, session_id: uuid.UUID) -> None:
        """Invalidates an active user session."""
        await set_super_admin_context(db, True)
        await db.execute(
            update(UserSession).where(UserSession.id == session_id).values(is_active=False)
        )
        await db.commit()

    # --------------------------------------------------------------------------
    # 6. Current User Profile
    # --------------------------------------------------------------------------
    async def get_current_user_profile(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        membership_id: uuid.UUID,
    ) -> UserProfileResponse:
        """Returns the full identity profile, membership metadata, roles, and sections."""
        await set_super_admin_context(db, True)
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not user:
            raise NotFoundError("User not found.")

        membership = (
            await db.execute(
                select(UserTenantMembership)
                .where(
                    UserTenantMembership.id == membership_id,
                    UserTenantMembership.user_id == user_id,
                )
                .options(selectinload(UserTenantMembership.profile))
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Membership not found.")

        summary = await self._build_membership_summary(db, membership)

        # Assigned roles
        role_rows = (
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

        # Assigned sections
        section_rows = (
            await db.execute(
                select(LaboratorySection.id, LaboratorySection.name, LaboratorySection.code)
                .join(
                    UserSectionAssignment,
                    UserSectionAssignment.section_id == LaboratorySection.id,
                )
                .where(UserSectionAssignment.membership_id == membership.id)
            )
        ).all()

        sections = [{"id": str(s[0]), "name": s[1], "code": s[2]} for s in section_rows]

        return UserProfileResponse(
            user_id=user.id,
            email=user.email,
            membership=summary,
            roles=list(role_rows),
            sections=sections,
            permissions=[],
        )

    # --------------------------------------------------------------------------
    # Helper: Build Session and Tokens
    # --------------------------------------------------------------------------
    async def _create_user_session_and_tokens(
        self,
        db: AsyncSession,
        user: User,
        membership: UserTenantMembership,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UserTokenResponse:
        """Creates an authenticated session record, logs user login, and returns JWT tokens."""
        raw_refresh_token = self.jwt_service.generate_refresh_token()
        refresh_hash = self.jwt_service.hash_refresh_token(raw_refresh_token)
        now = datetime.now(UTC)

        device_info = parse_device_info(user_agent)

        # 1. Create UserSession
        session = UserSession(
            tenant_id=membership.tenant_id,
            membership_id=membership.id,
            user_id=user.id,
            refresh_token_hash=refresh_hash,
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
            device_info=device_info,
            is_active=True,
            last_activity_at=now,
            expires_at=now + timedelta(days=7),
        )
        db.add(session)

        # 2. Update EmployeeProfile last_login_at
        if membership.profile:
            membership.profile.last_login_at = now

        # 3. Log Activity
        actor_name = membership.profile.full_name if membership.profile else user.email
        actor_emp_id = membership.profile.employee_id if membership.profile else None

        activity = UserActivityLog(
            tenant_id=membership.tenant_id,
            membership_id=membership.id,
            user_id=user.id,
            actor_name=actor_name,
            actor_employee_id=actor_emp_id,
            module="User Management",
            action="USER_LOGIN",
            entity_type="UserSession",
            entity_id=str(session.id),
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(activity)
        await db.commit()

        # Re-establish super-admin RLS context in the post-commit transaction before resolving roles/summary
        await set_super_admin_context(db, True)
        summary = await self._build_membership_summary(db, membership)

        # 5. Issue JWT Access Token using the resolved primary role code
        access_token = self.jwt_service.create_access_token(
            subject=str(user.id),
            audience=AUDIENCE_LAB,
            session_id=session.id,
            role=summary.role_code,
            user_type="LAB_USER",
            tenant_id=membership.tenant_id,
            membership_id=membership.id,
            permission_version=membership.permission_version,
            laboratory_id=membership.laboratory_id,
        )

        return UserTokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh_token,
            token_type="Bearer",  # noqa: S106
            expires_in=self.settings.access_token_expire_minutes * 60,
            membership=summary,
        )

    # --------------------------------------------------------------------------
    # Helper: Build MembershipSummary
    # --------------------------------------------------------------------------
    async def _build_membership_summary(
        self, db: AsyncSession, membership: UserTenantMembership
    ) -> MembershipSummary:
        """Constructs a clean summary of a tenant membership for UI consumption."""
        await set_super_admin_context(db, True)

        lab = (
            await db.execute(select(Laboratory).where(Laboratory.id == membership.laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Testing Facility"

        tenant = (
            await db.execute(select(Tenant).where(Tenant.id == membership.tenant_id))
        ).scalar_one_or_none()
        slug = tenant.slug if tenant else str(membership.tenant_id)

        # Role info ordered consistently with lab authorization dependency resolver
        role_rows = (
            (
                await db.execute(
                    select(Role)
                    .join(UserRole, UserRole.role_id == Role.id)
                    .where(
                        UserRole.membership_id == membership.id,
                        UserRole.tenant_id == membership.tenant_id,
                        Role.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        role_priority = {
            "LAB_ADMIN": 1,
            "LAB_DIRECTOR": 2,
            "TECHNICAL_MGR": 3,
            "QUALITY_MGR": 4,
            "SECTION_HEAD": 5,
            "SENIOR_TECH": 6,
            "JUNIOR_TECH": 7,
            "SAMPLE_RECEIVER": 8,
            "BILLING_EXEC": 9,
        }
        primary_role = None
        if role_rows:
            role_rows.sort(key=lambda r: role_priority.get(r.code, 99))
            primary_role = role_rows[0]

        role_name = (
            primary_role.name
            if primary_role
            else ("Administrator" if membership.is_initial_admin else "Member")
        )
        role_code = (
            primary_role.code
            if primary_role
            else ("LAB_ADMIN" if membership.is_initial_admin else "LAB_USER")
        )

        # Profile
        profile = membership.profile
        if not profile:
            profile = (
                await db.execute(
                    select(EmployeeProfile).where(EmployeeProfile.membership_id == membership.id)
                )
            ).scalar_one_or_none()

        full_name = profile.full_name if profile else "Laboratory User"
        emp_id = profile.employee_id if profile else "EMP-001"
        designation = profile.designation if profile else None
        department = profile.department if profile else None

        return MembershipSummary(
            membership_id=membership.id,
            tenant_id=membership.tenant_id,
            laboratory_id=membership.laboratory_id,
            laboratory_name=lab_name,
            facility_slug=slug,
            role_name=role_name,
            role_code=role_code,
            designation=designation,
            department=department,
            employee_id=emp_id,
            full_name=full_name,
            status=membership.status,
            is_initial_admin=membership.is_initial_admin,
            permission_version=membership.permission_version,
        )


_auth_service: UnifiedAuthService | None = None


def get_unified_auth_service() -> UnifiedAuthService:
    """Returns the UnifiedAuthService singleton."""
    global _auth_service
    if _auth_service is None:
        _auth_service = UnifiedAuthService()
    return _auth_service
