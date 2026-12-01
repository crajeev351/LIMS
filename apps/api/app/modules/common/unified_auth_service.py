"""Unified Authentication Service for Imperium LIMS.

Intelligently detects whether an authentication request belongs to:
1. Platform Super Administrator (routes to Platform Admin Control Center with mandatory MFA)
2. Laboratory Personnel & Multi-Tenant Employees (routes to Laboratory Diagnostic Workspace)

Guarantees:
- Strict constant-time dummy verification on unknown identities to prevent timing enumeration.
- Zero credential leakage or portal exposure.
- Unified single-entry authentication endpoint.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.core.security.password import PasswordService
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.unified_auth_schemas import (
    UnifiedLoginRequest,
    UnifiedLoginResponse,
    UnifiedSelectMembershipRequest,
)
from app.modules.customers.models import CustomerPortalAccount
from app.modules.customers.portal_service import CustomerPortalService
from app.modules.laboratories.auth_schemas import LabLoginRequest
from app.modules.laboratories.auth_service import LabAuthService
from app.modules.laboratories.models import LabUser
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.auth import SuperAdminAuthService
from app.modules.users.auth_schemas import (
    MembershipSelectionResponse,
    SelectMembershipRequest,
    UserTokenResponse,
)
from app.modules.users.auth_service import UnifiedAuthService as MultiTenantAuthService
from app.modules.users.models import User

logger = logging.getLogger("app.unified_auth")


class UnifiedAuthService:
    """Orchestrates unified credential verification and portal identity resolution."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.super_admin_auth = SuperAdminAuthService(self.settings)
        self.lab_auth = LabAuthService(self.settings)
        self.hasher = PasswordService(settings=self.settings)

    @staticmethod
    def _build_lab_unified_response(
        user_id: str,
        user_email: str,
        user_auth_res: UserTokenResponse,
    ) -> UnifiedLoginResponse:
        return UnifiedLoginResponse(
            portal="lab",
            mfa_required=False,
            access_token=user_auth_res.access_token,
            refresh_token=user_auth_res.refresh_token,
            token_type=user_auth_res.token_type,
            expires_in=user_auth_res.expires_in,
            user={
                "id": user_id,
                "email": user_email,
                "full_name": user_auth_res.membership.full_name or user_email,
                "role": user_auth_res.membership.role_code,
                "role_name": user_auth_res.membership.role_name,
                "laboratory_id": str(user_auth_res.membership.laboratory_id),
                "laboratory_name": user_auth_res.membership.laboratory_name,
                "tenant_id": str(user_auth_res.membership.tenant_id),
            },
            laboratory_status="ACTIVE",
            subscription_status="ACTIVE",
            is_active=True,
            message="Laboratory authentication successful.",
        )

    async def select_membership(
        self,
        db: AsyncSession,
        payload: UnifiedSelectMembershipRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UnifiedLoginResponse:
        """Completes multi-workspace login for users belonging to multiple laboratories."""
        multi_auth_svc = MultiTenantAuthService(self.settings)
        user_auth_res = await multi_auth_svc.complete_membership_selection(
            db=db,
            payload=SelectMembershipRequest(
                user_id=payload.user_id,
                membership_id=payload.membership_id,
                selection_token=payload.selection_token,
            ),
            client_ip=client_ip,
            user_agent=user_agent,
        )
        user_obj = (await db.execute(select(User).where(User.id == payload.user_id))).scalar_one()
        return self._build_lab_unified_response(
            user_id=str(user_obj.id),
            user_email=user_obj.email,
            user_auth_res=user_auth_res,
        )

    async def login(
        self,
        db: AsyncSession,
        payload: UnifiedLoginRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> UnifiedLoginResponse:
        """Authenticates credentials and resolves target portal automatically."""
        try:
            canonical_email = normalize_email(payload.email)
        except ValueError:
            raise UnauthorizedError("Invalid email or password.") from None

        # Allow cross-tenant lookup for authentication
        await set_super_admin_context(db, True)

        # 1. Check Platform Super Admin directory
        admin_query = (
            select(PlatformAdmin)
            .options(selectinload(PlatformAdmin.role))
            .where(PlatformAdmin.email == canonical_email)
        )
        admin_result = await db.execute(admin_query)
        admin = admin_result.scalar_one_or_none()

        if admin:
            # Delegate to SuperAdminAuthService for password check, lockout policy, and MFA issuance
            logger.info("Resolving unified login as Super Admin for email: %s", canonical_email)
            sa_res = await self.super_admin_auth.login(
                db=db,
                email=canonical_email,
                password=payload.password,
                client_ip=client_ip,
                user_agent=user_agent,
            )

            role_name = admin.role.name if admin.role else "SUPER_ADMIN"
            return UnifiedLoginResponse(
                portal="super-admin",
                mfa_required=sa_res.mfa_required,
                mfa_enrolled=sa_res.mfa_enrolled,
                mfa_token=sa_res.mfa_token,
                message=sa_res.message,
                user={
                    "id": str(admin.id),
                    "email": admin.email,
                    "full_name": admin.full_name,
                    "role": role_name,
                },
            )

        # 2. Check Multi-Tenant Laboratory Employee Directory (User)
        user_query = select(User).where(User.normalized_email == canonical_email)
        user_obj = (await db.execute(user_query)).scalar_one_or_none()

        if user_obj and self.hasher.verify(payload.password, user_obj.password_hash):
            logger.info(
                "Resolving unified login as Multi-Tenant User for email: %s", canonical_email
            )
            multi_auth_svc = MultiTenantAuthService(self.settings)
            user_auth_res = await multi_auth_svc.login(
                db=db,
                email=canonical_email,
                password=payload.password,
                client_ip=client_ip,
                user_agent=user_agent,
            )

            if isinstance(user_auth_res, MembershipSelectionResponse):
                return UnifiedLoginResponse(
                    portal="lab",
                    requires_membership_selection=True,
                    selection_token=user_auth_res.selection_token,
                    memberships=[m.model_dump(mode="json") for m in user_auth_res.memberships],
                    user={
                        "id": str(user_obj.id),
                        "email": user_obj.email,
                    },
                    message="Multiple laboratory workspaces found. Please select a workspace and role.",
                )

            if isinstance(user_auth_res, UserTokenResponse):
                # Sync password only to LabUser in the same active tenant
                lab_user_match = (
                    await db.execute(
                        select(LabUser).where(
                            LabUser.normalized_email == canonical_email,
                            LabUser.tenant_id == user_auth_res.membership.tenant_id,
                        )
                    )
                ).scalar_one_or_none()
                if lab_user_match:
                    lab_user_match.password_hash = user_obj.password_hash
                    await db.flush()

                return self._build_lab_unified_response(
                    user_id=str(user_obj.id),
                    user_email=user_obj.email,
                    user_auth_res=user_auth_res,
                )

        # 3. Check Laboratory Admin directory (LabUser)
        lab_query = (
            select(LabUser)
            .options(
                selectinload(LabUser.laboratory),
                selectinload(LabUser.tenant),
            )
            .where(LabUser.normalized_email == canonical_email)
        )
        lab_result = await db.execute(lab_query)
        lab_user = lab_result.scalar_one_or_none()

        if lab_user:
            # Delegate to LabAuthService for password check, active gatekeeper evaluation, and session issuance
            logger.info("Resolving unified login as Laboratory User for email: %s", canonical_email)
            lab_res = await self.lab_auth.login(
                db=db,
                payload=LabLoginRequest(
                    email=canonical_email,
                    password=payload.password,
                ),
                client_ip=client_ip,
                user_agent=user_agent,
            )

            # Sync password to User identity if exists
            if user_obj:
                user_obj.password_hash = lab_user.password_hash
                await db.flush()

            return UnifiedLoginResponse(
                portal="lab",
                mfa_required=lab_res.mfa_required,
                mfa_token=lab_res.mfa_challenge_token,
                access_token=lab_res.access_token,
                refresh_token=lab_res.refresh_token,
                token_type=lab_res.token_type,
                expires_in=lab_res.expires_in,
                user=lab_res.user.model_dump(),
                laboratory_status=lab_res.laboratory_status,
                subscription_status=lab_res.subscription_status,
                is_active=lab_res.is_active,
                message="Laboratory authentication successful.",
            )

        # 4. Check External Customer Portal Directory (CustomerPortalAccount)
        cust_acc = (
            (
                await db.execute(
                    select(CustomerPortalAccount)
                    .where(CustomerPortalAccount.normalized_email == canonical_email)
                    .order_by(CustomerPortalAccount.updated_at.desc())
                )
            )
            .scalars()
            .first()
        )

        if cust_acc:
            logger.info(
                "Resolving unified login as Customer Portal User for email: %s", canonical_email
            )
            cust_svc = CustomerPortalService(self.settings)
            cust_res = await cust_svc.login(
                db=db,
                email=canonical_email,
                password=payload.password,
                client_ip=client_ip,
                user_agent=user_agent,
            )
            return UnifiedLoginResponse(
                portal="customer",
                mfa_required=False,
                access_token=cust_res.access_token,
                refresh_token=cust_res.refresh_token,
                token_type=cust_res.token_type,
                expires_in=cust_res.expires_in,
                user=cust_res.user.model_dump(mode="json"),
                laboratory_status="ACTIVE",
                subscription_status="ACTIVE",
                is_active=True,
                message="Customer Portal authentication successful.",
            )

        # 5. Identity not found or credentials mismatch: constant-time dummy verification
        PasswordService.dummy_verify()
        logger.warning("Unified login failed for email: %s", canonical_email)
        raise UnauthorizedError("Invalid email or password.")
