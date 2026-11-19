"""Service implementing Employee Onboarding Invitations and Account Lifecycle."""

import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from app.core.security.password import PasswordService, validate_password_strength
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.access_control.models import Role, UserRole
from app.modules.common.enums import InvitationStatus, MembershipStatus
from app.modules.laboratories.models import Laboratory, LabUser
from app.modules.notifications.email_service import EmailService
from app.modules.users.auth_service import UnifiedAuthService
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.invitation_schemas import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    CreateInvitationRequest,
    InspectInvitationResponse,
    InvitationListResponse,
    InvitationResponse,
)
from app.modules.users.models import (
    AccessAuditLog,
    EmployeeProfile,
    LaboratorySection,
    LabSecurityPolicy,
    PermissionVersion,
    User,
    UserActivityLog,
    UserInvitation,
    UserSectionAssignment,
    UserTenantMembership,
)

logger = logging.getLogger("app.users.invitations")


class InvitationService:
    """Orchestrates employee invitation dispatch, token lifecycle, and onboarding activation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.email_service = EmailService(self.settings)
        self.hasher = PasswordService(settings=self.settings)

    # --------------------------------------------------------------------------
    # 1. List Laboratory Invitations
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_invitations(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status_filter: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> InvitationListResponse:
        """Returns paginated invitations for the current laboratory tenant."""
        await set_super_admin_context(db, True)

        query = (
            select(UserInvitation)
            .options(
                selectinload(UserInvitation.role),
                selectinload(UserInvitation.invited_by),
            )
            .where(UserInvitation.tenant_id == tenant_id)
        )

        if status_filter:
            query = query.where(UserInvitation.status == status_filter.upper())

        # Total count
        count_query = select(func.count(UserInvitation.id)).where(
            UserInvitation.tenant_id == tenant_id
        )
        if status_filter:
            count_query = count_query.where(UserInvitation.status == status_filter.upper())
        total = (await db.execute(count_query)).scalar_one()

        offset = max(0, (page - 1) * limit)
        query = query.order_by(UserInvitation.created_at.desc()).offset(offset).limit(limit)
        invitations = (await db.execute(query)).scalars().all()

        results = [
            InvitationResponse(
                id=inv.id,
                tenant_id=inv.tenant_id,
                laboratory_id=inv.laboratory_id,
                membership_id=inv.membership_id,
                email=inv.email,
                status=inv.status,
                role_id=inv.role_id,
                role_name=inv.role.name if inv.role else None,
                expires_at=inv.expires_at,
                accepted_at=inv.accepted_at,
                invited_by_user_id=inv.invited_by_user_id,
                invited_by_name=inv.invited_by.email if inv.invited_by else None,
                personal_message=inv.personal_message,
                invitation_metadata=inv.invitation_metadata or {},
                raw_invitation_url=None,
                created_at=inv.created_at,
                updated_at=inv.updated_at,
            )
            for inv in invitations
        ]

        return InvitationListResponse(invitations=results, total=total)

    # --------------------------------------------------------------------------
    # 2. Get Single Invitation Detail
    # --------------------------------------------------------------------------
    @staticmethod
    async def get_invitation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invitation_id: uuid.UUID,
    ) -> InvitationResponse:
        """Fetches invitation details by ID within tenant boundary."""
        await set_super_admin_context(db, True)

        inv = (
            await db.execute(
                select(UserInvitation)
                .options(
                    selectinload(UserInvitation.role),
                    selectinload(UserInvitation.invited_by),
                )
                .where(
                    UserInvitation.id == invitation_id,
                    UserInvitation.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not inv:
            raise NotFoundError("Invitation not found.")

        return InvitationResponse(
            id=inv.id,
            tenant_id=inv.tenant_id,
            laboratory_id=inv.laboratory_id,
            membership_id=inv.membership_id,
            email=inv.email,
            status=inv.status,
            role_id=inv.role_id,
            role_name=inv.role.name if inv.role else None,
            expires_at=inv.expires_at,
            accepted_at=inv.accepted_at,
            invited_by_user_id=inv.invited_by_user_id,
            invited_by_name=inv.invited_by.email if inv.invited_by else None,
            personal_message=inv.personal_message,
            invitation_metadata=inv.invitation_metadata or {},
            raw_invitation_url=None,
            created_at=inv.created_at,
            updated_at=inv.updated_at,
        )

    # --------------------------------------------------------------------------
    # 3. Create & Dispatch Employee Invitation
    # --------------------------------------------------------------------------
    async def create_invitation(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        actor: AuthenticatedContext,
        payload: CreateInvitationRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> InvitationResponse:
        """Creates user identity shell, tenant membership, assignments, and sends invitation email."""
        await set_super_admin_context(db, True)
        canonical_email = normalize_email(payload.email)

        # 1. Verify no active/invited membership in this tenant for this email
        existing_mem = (
            await db.execute(
                select(UserTenantMembership)
                .join(User, User.id == UserTenantMembership.user_id)
                .where(
                    UserTenantMembership.tenant_id == tenant_id,
                    User.normalized_email == canonical_email,
                    UserTenantMembership.status.in_(
                        [
                            MembershipStatus.INVITED.value,
                            MembershipStatus.PENDING_VERIFICATION.value,
                            MembershipStatus.PENDING_APPROVAL.value,
                            MembershipStatus.ACTIVE.value,
                            MembershipStatus.SUSPENDED.value,
                        ]
                    ),
                )
            )
        ).scalar_one_or_none()

        if existing_mem:
            raise ConflictError(
                f"An active or pending membership already exists for '{payload.email}' in this laboratory."
            )

        # 2. Verify no pending invitation in this tenant
        existing_invite = (
            await db.execute(
                select(UserInvitation).where(
                    UserInvitation.tenant_id == tenant_id,
                    UserInvitation.normalized_email == canonical_email,
                    UserInvitation.status == InvitationStatus.PENDING.value,
                )
            )
        ).scalar_one_or_none()

        if existing_invite:
            raise ConflictError(
                f"A pending invitation already exists for '{payload.email}'. Please resend or revoke the existing invite."
            )

        # 3. Validate Role IDs
        roles = (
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

        if len(roles) != len(payload.role_ids):
            raise BadRequestError("One or more assigned roles are invalid or inactive.")

        primary_role = roles[0]

        # 4. Validate Section IDs
        if payload.section_ids:
            sections = (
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
            if len(sections) != len(payload.section_ids):
                raise BadRequestError("One or more assigned section IDs are invalid or inactive.")

        # 5. Validate Reporting Manager ID
        resolved_manager_id: uuid.UUID | None = None
        if payload.reporting_manager_id:
            manager = (
                await db.execute(
                    select(EmployeeProfile).where(
                        (EmployeeProfile.id == payload.reporting_manager_id)
                        | (EmployeeProfile.membership_id == payload.reporting_manager_id),
                        EmployeeProfile.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not manager:
                raise BadRequestError("Reporting manager profile was not found in this laboratory.")
            resolved_manager_id = manager.id

        # 6. Resolve TTL from policy or request
        ttl_hours = payload.expires_in_hours
        if not ttl_hours:
            policy = (
                await db.execute(
                    select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == tenant_id)
                )
            ).scalar_one_or_none()
            ttl_hours = policy.invitation_ttl_hours if policy else 24

        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=ttl_hours)

        # 7. Find or Create User Identity (Multi-tenant global user)
        user = (
            await db.execute(select(User).where(User.normalized_email == canonical_email))
        ).scalar_one_or_none()

        if not user:
            # Create inactive user shell with strong random placeholder password
            user = User(
                email=payload.email.strip(),
                normalized_email=canonical_email,
                password_hash=self.hasher.hash(secrets.token_urlsafe(32)),
                is_active=False,
                is_global_admin=False,
            )
            db.add(user)
            await db.flush()

        # 8. Create UserTenantMembership
        membership = UserTenantMembership(
            user_id=user.id,
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            status=MembershipStatus.INVITED.value,
            is_initial_admin=False,
            created_by_user_id=actor.user.id,
            updated_by_user_id=actor.user.id,
        )
        db.add(membership)
        await db.flush()

        # 9. Create EmployeeProfile
        # Generate unique employee ID code
        emp_count = (
            await db.execute(
                select(func.count(EmployeeProfile.id)).where(EmployeeProfile.tenant_id == tenant_id)
            )
        ).scalar_one()
        emp_code = f"EMP-{(emp_count + 1):04d}"

        # Default placeholder name from email local-part or supplied full_name
        default_name = (
            payload.full_name.strip()
            if payload.full_name and payload.full_name.strip()
            else payload.email.split("@")[0].replace(".", " ").title()
        )

        profile = EmployeeProfile(
            tenant_id=tenant_id,
            membership_id=membership.id,
            employee_id=emp_code,
            full_name=default_name,
            official_email=payload.email.strip(),
            mobile_number="N/A",
            designation=payload.designation,
            employment_status=payload.employment_status.value,
            reporting_manager_id=resolved_manager_id,
        )
        db.add(profile)

        # 10. Assign Roles
        for role in roles:
            db.add(
                UserRole(
                    tenant_id=tenant_id,
                    membership_id=membership.id,
                    role_id=role.id,
                    assigned_by_user_id=actor.user.id,
                )
            )

        # 11. Assign Sections
        for sec_id in payload.section_ids:
            db.add(
                UserSectionAssignment(
                    tenant_id=tenant_id,
                    membership_id=membership.id,
                    section_id=sec_id,
                    assigned_by_user_id=actor.user.id,
                )
            )

        # 12. Generate Cryptographic Single-Use Token
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

        invitation_meta = {
            "role_ids": [str(r.id) for r in roles],
            "role_names": [r.name for r in roles],
            "section_ids": [str(s) for s in payload.section_ids],
            "designation": payload.designation,
            "full_name": default_name,
        }

        invitation = UserInvitation(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            membership_id=membership.id,
            email=payload.email.strip(),
            normalized_email=canonical_email,
            token_hash=token_hash,
            status=InvitationStatus.PENDING.value,
            role_id=primary_role.id,
            expires_at=expires_at,
            invited_by_user_id=actor.user.id,
            personal_message=payload.personal_message,
            invitation_metadata=invitation_meta,
        )
        db.add(invitation)
        await db.flush()

        # 13. Audit Log
        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=membership.id,
            target_user_name=payload.email,
            event_type="INVITATION_CREATED",
            details={
                "invitation_id": str(invitation.id),
                "email": payload.email,
                "role_names": [r.name for r in roles],
                "expires_at": expires_at.isoformat(),
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        # 14. Dispatch Email
        lab = (
            await db.execute(select(Laboratory).where(Laboratory.id == laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

        invitation_url = f"{self.settings.lab_portal_url}/invitations/accept?token={raw_token}"
        expires_str = expires_at.strftime("%Y-%m-%d %H:%M UTC")

        try:
            subject, html_body, text_body = self.email_service.render_employee_invitation_email(
                laboratory_name=lab_name,
                invitation_url=invitation_url,
                expires_at=expires_str,
                designation=payload.designation,
                personal_message=payload.personal_message,
            )
            self.email_service.send_smtp_email(
                recipient_email=payload.email.strip(),
                subject=subject,
                html_content=html_body,
                text_content=text_body,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to dispatch invitation email to %s: %s", payload.email, exc)

        return InvitationResponse(
            id=invitation.id,
            tenant_id=invitation.tenant_id,
            laboratory_id=invitation.laboratory_id,
            membership_id=invitation.membership_id,
            email=invitation.email,
            status=invitation.status,
            role_id=invitation.role_id,
            role_name=primary_role.name,
            expires_at=invitation.expires_at,
            accepted_at=invitation.accepted_at,
            invited_by_user_id=invitation.invited_by_user_id,
            invited_by_name=actor.user.email,
            personal_message=invitation.personal_message,
            invitation_metadata=invitation.invitation_metadata or {},
            raw_invitation_url=invitation_url,
            created_at=invitation.created_at,
            updated_at=invitation.updated_at,
        )

    # --------------------------------------------------------------------------
    # 4. Public Inspection of Invitation Token
    # --------------------------------------------------------------------------
    @staticmethod
    async def inspect_invitation(db: AsyncSession, token: str) -> InspectInvitationResponse:
        """Inspects invitation token validity and renders onboarding metadata."""
        await set_super_admin_context(db, True)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

        inv = (
            await db.execute(
                select(UserInvitation)
                .options(selectinload(UserInvitation.role))
                .where(UserInvitation.token_hash == token_hash)
            )
        ).scalar_one_or_none()

        if not inv:
            raise NotFoundError("Invalid or expired invitation token.")

        if inv.status != InvitationStatus.PENDING.value:
            raise ConflictError(f"This invitation has already been {inv.status.lower()}.")

        now = datetime.now(UTC)
        if inv.expires_at < now:
            inv.status = InvitationStatus.EXPIRED.value
            await db.commit()
            raise BadRequestError("This invitation has expired.")

        lab = (
            await db.execute(select(Laboratory).where(Laboratory.id == inv.laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

        user = (
            await db.execute(select(User).where(User.normalized_email == inv.normalized_email))
        ).scalar_one_or_none()
        is_existing_user = bool(user and user.is_active)

        policy = (
            await db.execute(
                select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == inv.tenant_id)
            )
        ).scalar_one_or_none()
        mfa_required = bool(
            policy
            and (
                getattr(policy, "mfa_enforced", False) or getattr(policy, "enforce_mfa_all", False)
            )
        )

        meta = inv.invitation_metadata or {}
        role_names = meta.get("role_names", [inv.role.name] if inv.role else [])

        sec_ids = meta.get("section_ids", [])
        sec_names: list[str] = []
        if sec_ids:
            secs = (
                (
                    await db.execute(
                        select(LaboratorySection.name).where(
                            LaboratorySection.id.in_([uuid.UUID(s) for s in sec_ids])
                        )
                    )
                )
                .scalars()
                .all()
            )
            sec_names = list(secs)

        prof_name = meta.get("full_name")
        if not prof_name and inv.membership_id:
            prof = (
                await db.execute(
                    select(EmployeeProfile.full_name).where(
                        EmployeeProfile.membership_id == inv.membership_id
                    )
                )
            ).scalar_one_or_none()
            prof_name = prof

        return InspectInvitationResponse(
            invitation_id=inv.id,
            email=inv.email,
            full_name=prof_name,
            laboratory_name=lab_name,
            designation=meta.get("designation"),
            role_names=role_names,
            section_names=sec_names,
            personal_message=inv.personal_message,
            expires_at=inv.expires_at,
            is_existing_user=is_existing_user,
            mfa_required=mfa_required,
        )

    # --------------------------------------------------------------------------
    # 5. Accept Invitation and Redeem Membership
    # --------------------------------------------------------------------------
    async def accept_invitation(
        self,
        db: AsyncSession,
        payload: AcceptInvitationRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> AcceptInvitationResponse:
        """Atomically redeems single-use invitation token, activates user, and creates session."""
        await set_super_admin_context(db, True)
        token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()

        # Atomic row lock prevents concurrent race consumption
        query = (
            select(UserInvitation).where(UserInvitation.token_hash == token_hash).with_for_update()
        )
        invitation = (await db.execute(query)).scalar_one_or_none()

        if not invitation:
            raise NotFoundError("Invalid or expired invitation token.")

        if invitation.status == InvitationStatus.EXPIRED.value:
            raise BadRequestError("This invitation has expired.")

        now = datetime.now(UTC)
        if invitation.expires_at < now:
            invitation.status = InvitationStatus.EXPIRED.value
            await db.commit()
            raise BadRequestError("This invitation has expired.")

        if invitation.status != InvitationStatus.PENDING.value:
            raise ConflictError(f"Invitation has already been {invitation.status.lower()}.")

        # Fetch Membership and Profile
        membership = (
            await db.execute(
                select(UserTenantMembership)
                .options(selectinload(UserTenantMembership.profile))
                .where(UserTenantMembership.id == invitation.membership_id)
            )
        ).scalar_one_or_none()

        if not membership:
            raise NotFoundError("Associated laboratory membership was not found.")

        # Fetch User
        user = (
            await db.execute(select(User).where(User.id == membership.user_id))
        ).scalar_one_or_none()

        if not user:
            raise NotFoundError("Associated user identity was not found.")

        is_new_user = not user.is_active

        if payload.password:
            val_res = validate_password_strength(payload.password)
            if not val_res.is_valid:
                raise BadRequestError(
                    f"Password does not meet security criteria: {'; '.join(val_res.errors)}"
                )
            user.password_hash = self.hasher.hash(payload.password)
            user.is_active = True

            # Synchronize LabUser password hash if a record exists for this email
            lab_user_match = (
                await db.execute(
                    select(LabUser).where(LabUser.normalized_email == user.normalized_email)
                )
            ).scalar_one_or_none()
            if lab_user_match:
                lab_user_match.password_hash = user.password_hash
        elif is_new_user:
            raise BadRequestError("Password is required to activate a new user account.")

        if payload.full_name and membership.profile:
            membership.profile.full_name = payload.full_name.strip()

        # Check approval requirement
        policy = (
            await db.execute(
                select(LabSecurityPolicy).where(LabSecurityPolicy.tenant_id == invitation.tenant_id)
            )
        ).scalar_one_or_none()

        if policy and policy.approval_required_for_new_users:
            membership.status = MembershipStatus.PENDING_APPROVAL.value
        else:
            membership.status = MembershipStatus.ACTIVE.value

        # Invalidate invitation
        invitation.status = InvitationStatus.ACCEPTED.value
        invitation.accepted_at = now

        # Ensure PermissionVersion counter exists
        perm_ver = (
            await db.execute(
                select(PermissionVersion).where(PermissionVersion.membership_id == membership.id)
            )
        ).scalar_one_or_none()
        if not perm_ver:
            perm_ver = PermissionVersion(
                tenant_id=membership.tenant_id,
                membership_id=membership.id,
                version=1,
            )
            db.add(perm_ver)

        # Audit Logs
        actor_name = membership.profile.full_name if membership.profile else user.email
        audit = AccessAuditLog(
            tenant_id=invitation.tenant_id,
            actor_user_id=user.id,
            actor_name=actor_name,
            target_membership_id=membership.id,
            target_user_name=user.email,
            event_type="INVITATION_ACCEPTED",
            details={
                "invitation_id": str(invitation.id),
                "is_new_user": is_new_user,
                "membership_status": membership.status,
            },
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)

        activity = UserActivityLog(
            tenant_id=membership.tenant_id,
            membership_id=membership.id,
            user_id=user.id,
            actor_name=actor_name,
            actor_employee_id=membership.profile.employee_id if membership.profile else None,
            module="User Management",
            action="INVITATION_ACCEPTED",
            entity_type="UserInvitation",
            entity_id=str(invitation.id),
            details={"email": user.email, "status": membership.status},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(activity)

        # Establish session & tokens if ACTIVE
        access_tok = None
        refresh_tok = None
        if membership.status == MembershipStatus.ACTIVE.value:
            auth_svc = UnifiedAuthService(self.settings)
            token_bundle = await auth_svc._create_user_session_and_tokens(
                db=db,
                user=user,
                membership=membership,
                client_ip=client_ip,
                user_agent=user_agent,
            )
            access_tok = token_bundle.access_token
            refresh_tok = token_bundle.refresh_token
        else:
            await db.commit()

        return AcceptInvitationResponse(
            membership_id=membership.id,
            user_id=user.id,
            tenant_id=membership.tenant_id,
            laboratory_id=membership.laboratory_id,
            email=user.email,
            full_name=membership.profile.full_name if membership.profile else user.email,
            status=membership.status,
            is_new_user=is_new_user,
            access_token=access_tok,
            refresh_token=refresh_tok,
        )

    # --------------------------------------------------------------------------
    # 6. Resend Invitation
    # --------------------------------------------------------------------------
    async def resend_invitation(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invitation_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> InvitationResponse:
        """Rotates token hash, refreshes expiration cutoff, and re-dispatches email."""
        await set_super_admin_context(db, True)

        inv = (
            await db.execute(
                select(UserInvitation)
                .options(selectinload(UserInvitation.role))
                .where(
                    UserInvitation.id == invitation_id,
                    UserInvitation.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not inv:
            raise NotFoundError("Invitation not found.")

        if inv.status == InvitationStatus.ACCEPTED.value:
            raise ConflictError("Cannot resend an already accepted invitation.")

        # Generate fresh token
        raw_token = secrets.token_urlsafe(32)
        inv.token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        inv.status = InvitationStatus.PENDING.value
        inv.expires_at = datetime.now(UTC) + timedelta(hours=168)
        inv.invited_by_user_id = actor.user.id

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=inv.membership_id,
            target_user_name=inv.email,
            event_type="INVITATION_RESENT",
            details={"invitation_id": str(inv.id), "new_expires_at": inv.expires_at.isoformat()},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        # Re-dispatch email
        lab = (
            await db.execute(select(Laboratory).where(Laboratory.id == inv.laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

        invitation_url = f"{self.settings.lab_portal_url}/invitations/accept?token={raw_token}"
        expires_str = inv.expires_at.strftime("%Y-%m-%d %H:%M UTC")

        try:
            meta = inv.invitation_metadata or {}
            subject, html_body, text_body = self.email_service.render_employee_invitation_email(
                laboratory_name=lab_name,
                invitation_url=invitation_url,
                expires_at=expires_str,
                designation=meta.get("designation"),
                personal_message=inv.personal_message,
            )
            self.email_service.send_smtp_email(
                recipient_email=inv.email,
                subject=subject,
                html_content=html_body,
                text_content=text_body,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to resend invitation email to %s: %s", inv.email, exc)

        return InvitationResponse(
            id=inv.id,
            tenant_id=inv.tenant_id,
            laboratory_id=inv.laboratory_id,
            membership_id=inv.membership_id,
            email=inv.email,
            status=inv.status,
            role_id=inv.role_id,
            role_name=inv.role.name if inv.role else None,
            expires_at=inv.expires_at,
            accepted_at=inv.accepted_at,
            invited_by_user_id=inv.invited_by_user_id,
            invited_by_name=actor.user.email,
            personal_message=inv.personal_message,
            invitation_metadata=inv.invitation_metadata or {},
            raw_invitation_url=invitation_url,
            created_at=inv.created_at,
            updated_at=inv.updated_at,
        )

    # --------------------------------------------------------------------------
    # 7. Revoke Invitation
    # --------------------------------------------------------------------------
    @staticmethod
    async def revoke_invitation(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        invitation_id: uuid.UUID,
        actor: AuthenticatedContext,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> InvitationResponse:
        """Revokes a pending invitation and deactivates the associated membership."""
        await set_super_admin_context(db, True)

        inv = (
            await db.execute(
                select(UserInvitation)
                .options(selectinload(UserInvitation.role))
                .where(
                    UserInvitation.id == invitation_id,
                    UserInvitation.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

        if not inv:
            raise NotFoundError("Invitation not found.")

        if inv.status == InvitationStatus.ACCEPTED.value:
            raise ConflictError("Cannot revoke an already accepted invitation.")

        inv.status = InvitationStatus.REVOKED.value

        mem = (
            await db.execute(
                select(UserTenantMembership).where(UserTenantMembership.id == inv.membership_id)
            )
        ).scalar_one_or_none()
        if mem:
            mem.status = MembershipStatus.DEACTIVATED.value

        actor_name = (
            actor.membership.profile.full_name if actor.membership.profile else actor.user.email
        )
        audit = AccessAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            actor_name=actor_name,
            target_membership_id=inv.membership_id,
            target_user_name=inv.email,
            event_type="INVITATION_REVOKED",
            details={"invitation_id": str(inv.id), "status": inv.status},
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(audit)
        await db.commit()

        return InvitationResponse(
            id=inv.id,
            tenant_id=inv.tenant_id,
            laboratory_id=inv.laboratory_id,
            membership_id=inv.membership_id,
            email=inv.email,
            status=inv.status,
            role_id=inv.role_id,
            role_name=inv.role.name if inv.role else None,
            expires_at=inv.expires_at,
            accepted_at=inv.accepted_at,
            invited_by_user_id=inv.invited_by_user_id,
            invited_by_name=actor.user.email,
            personal_message=inv.personal_message,
            invitation_metadata=inv.invitation_metadata or {},
            raw_invitation_url=None,
            created_at=inv.created_at,
            updated_at=inv.updated_at,
        )
