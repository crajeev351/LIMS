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
)
from app.modules.customers.models import CustomerPortalAccount
from app.modules.customers.portal_service import CustomerPortalService
from app.modules.laboratories.auth_schemas import LabLoginRequest
from app.modules.laboratories.auth_service import LabAuthService
from app.modules.laboratories.models import LabUser
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.auth import SuperAdminAuthService
from app.modules.users.auth_schemas import MembershipSelectionResponse, UserTokenResponse
from app.modules.users.auth_service import UnifiedAuthService as MultiTenantAuthService
from app.modules.users.models import User, UserTenantMembership

logger = logging.getLogger("app.unified_auth")


class UnifiedAuthService:
    """Orchestrates unified credential verification and portal identity resolution."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.super_admin_auth = SuperAdminAuthService(self.settings)
        self.lab_auth = LabAuthService(self.settings)
        self.hasher = PasswordService(settings=self.settings)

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

            # Sync password to LabUser if record exists
            lab_user_match = (
                await db.execute(select(LabUser).where(LabUser.normalized_email == canonical_email))
            ).scalar_one_or_none()
            if lab_user_match:
                lab_user_match.password_hash = user_obj.password_hash
                await db.flush()

            if isinstance(user_auth_res, MembershipSelectionResponse):
                first_mem = user_auth_res.memberships[0]
                user_auth_res = await multi_auth_svc._create_user_session_and_tokens(
                    db=db,
                    user=user_obj,
                    membership=(
                        await db.execute(
                            select(UserTenantMembership)
                            .where(UserTenantMembership.id == first_mem.membership_id)
                            .options(selectinload(UserTenantMembership.profile))
                        )
                    ).scalar_one(),
                    client_ip=client_ip,
                    user_agent=user_agent,
                )

            if isinstance(user_auth_res, UserTokenResponse):
                return UnifiedLoginResponse(
                    portal="lab",
                    mfa_required=False,
                    access_token=user_auth_res.access_token,
                    refresh_token=user_auth_res.refresh_token,
                    token_type=user_auth_res.token_type,
                    expires_in=user_auth_res.expires_in,
                    user={
                        "id": str(user_obj.id),
                        "email": user_obj.email,
                        "full_name": user_auth_res.membership.full_name or user_obj.email,
                        "role": user_auth_res.membership.role_code,
                    },
                    laboratory_status="ACTIVE",
                    subscription_status="ACTIVE",
                    is_active=True,
                    message="Laboratory authentication successful.",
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
