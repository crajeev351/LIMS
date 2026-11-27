"""Service layer for Customer Portal Onboarding, Cryptographic Activation, Authentication & Overview."""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from fastapi import Depends, Header, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security.jwt import AUDIENCE_CUSTOMER, JwtService, get_jwt_service
from app.core.security.password import PasswordService, validate_password_strength
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import (
    reset_super_admin_context,
    set_super_admin_context,
    set_tenant_context,
)
from app.modules.catalogues.models import LaboratoryEnabledTest
from app.modules.common.enums import CustomerPortalAccountStatus, EmailLogStatus, LaboratoryStatus
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerActivityLog,
    CustomerPortalAccount,
    CustomerPortalInvitation,
    CustomerPortalSession,
)
from app.modules.customers.portal_schemas import (
    AcceptCustomerInviteRequest,
    CustomerConsignmentSummary,
    CustomerConsignmentTestItem,
    CustomerPortalAccessStateResponse,
    CustomerPortalAccountSummary,
    CustomerPortalInvitationSummary,
    CustomerPortalInviteRequest,
    CustomerPortalInviteResponse,
    CustomerPortalMetrics,
    CustomerPortalOverviewResponse,
    CustomerPortalUserIdentity,
    CustomerTokenResponse,
    InspectCustomerInviteResponse,
)
from app.modules.inward.models import InwardEntry, InwardItem, Sample
from app.modules.laboratories.models import Laboratory
from app.modules.licenses.models import EmailLog
from app.modules.notifications.email_service import EmailService, get_email_service
from app.modules.scheduling.models import TestRecord, TestRequestItem

logger = logging.getLogger("app.customers.portal")


class CustomerAuthenticatedContext(NamedTuple):
    """Holds verified external customer portal identity bound to a single customer account."""

    account: CustomerPortalAccount
    customer: Customer
    laboratory: Laboratory
    session_id: uuid.UUID | None

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.account.tenant_id

    @property
    def customer_id(self) -> uuid.UUID:
        return self.account.customer_id


async def get_current_customer_context(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db_session),
) -> CustomerAuthenticatedContext:
    """Validates Bearer JWT strictly against 'imperium:customer' audience and sets PostgreSQL RLS."""
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError("Authentication required. Please sign in to the Customer Portal.")

    token = authorization.split("Bearer ", 1)[1].strip()
    if not token:
        raise UnauthorizedError("Bearer token cannot be empty.")

    jwt_service = get_jwt_service()
    try:
        payload = jwt_service.decode_access_token(
            token=token,
            expected_audience=AUDIENCE_CUSTOMER,
        )
    except ValueError as exc:
        raise UnauthorizedError(f"Invalid or expired Customer Portal session: {exc}") from exc

    try:
        account_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("Malformed customer subject claim.") from exc

    raw_sid = payload.get("sid")
    session_id = uuid.UUID(raw_sid) if raw_sid else None

    await set_super_admin_context(db, True)
    try:
        account = (
            await db.execute(
                select(CustomerPortalAccount).where(CustomerPortalAccount.id == account_id)
            )
        ).scalar_one_or_none()
        if not account:
            raise UnauthorizedError("Customer Portal account not found.")

        customer = (
            await db.execute(select(Customer).where(Customer.id == account.customer_id))
        ).scalar_one_or_none()
        laboratory = (
            await db.execute(select(Laboratory).where(Laboratory.id == account.laboratory_id))
        ).scalar_one_or_none()
    finally:
        await reset_super_admin_context(db)

    if not account.is_active or account.status != CustomerPortalAccountStatus.ACTIVE.value:
        raise ForbiddenError(
            f"Your Customer Portal login is currently {account.status.lower()}. Please contact the laboratory."
        )

    if not customer or not customer.is_active or customer.deleted_at is not None:
        raise ForbiddenError("Your customer organization account is inactive or archived.")

    if customer.status in ("SUSPENDED", "MERGED_INACTIVE"):
        raise ForbiddenError(f"Your customer organization account is {customer.status.lower()}.")

    if not laboratory or laboratory.status == LaboratoryStatus.SUSPENDED.value:
        raise ForbiddenError("The laboratory portal is temporarily unavailable.")

    await set_tenant_context(db, account.tenant_id)
    request.state.tenant_id = account.tenant_id
    request.state.customer_id = account.customer_id
    request.state.portal_account_id = account.id

    return CustomerAuthenticatedContext(
        account=account,
        customer=customer,
        laboratory=laboratory,
        session_id=session_id,
    )


class CustomerPortalService:
    """Orchestrates customer portal invitations, password creation, and isolated client access."""

    def __init__(
        self,
        settings: Settings | None = None,
        jwt_service: JwtService | None = None,
        hasher: PasswordService | None = None,
        email_service: EmailService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.jwt_service = jwt_service or get_jwt_service(self.settings)
        self.hasher = hasher or PasswordService(settings=self.settings)
        self.email_service = email_service or get_email_service()

    @staticmethod
    def _build_user_identity(
        account: CustomerPortalAccount,
        customer: Customer,
        laboratory: Laboratory,
    ) -> CustomerPortalUserIdentity:
        return CustomerPortalUserIdentity(
            id=account.id,
            email=account.email,
            contact_name=account.contact_name,
            role="CUSTOMER",
            customer_id=customer.id,
            customer_code=customer.customer_code,
            customer_name=customer.name,
            organization_name=customer.organization_name,
            tenant_id=account.tenant_id,
            laboratory_id=laboratory.id,
            laboratory_name=laboratory.name,
        )

    async def _create_session_and_tokens(
        self,
        db: AsyncSession,
        account: CustomerPortalAccount,
        customer: Customer,
        laboratory: Laboratory,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerTokenResponse:
        raw_refresh = JwtService.generate_refresh_token()
        refresh_hash = JwtService.hash_refresh_token(raw_refresh)
        now = datetime.now(UTC)

        session = CustomerPortalSession(
            tenant_id=account.tenant_id,
            portal_account_id=account.id,
            refresh_token_hash=refresh_hash,
            is_revoked=False,
            expires_at=now + timedelta(days=self.settings.refresh_token_expire_days),
            last_used_at=now,
            client_ip=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(session)
        await db.flush()

        access_token = self.jwt_service.create_access_token(
            subject=str(account.id),
            audience=AUDIENCE_CUSTOMER,
            session_id=session.id,
            role="CUSTOMER",
            user_type="CUSTOMER_USER",
            tenant_id=account.tenant_id,
            laboratory_id=laboratory.id,
            additional_claims={
                "cid": str(customer.id),
            },
        )

        return CustomerTokenResponse(
            portal="customer",
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self.settings.access_token_expire_minutes * 60,
            user=self._build_user_identity(account, customer, laboratory),
        )

    # =========================================================================
    # 1. Lab Admin Portal Management Actions
    # =========================================================================
    @classmethod
    async def get_customer_portal_access(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> CustomerPortalAccessStateResponse:
        """Returns portal access accounts, invite statuses, and default contact suggestion."""
        await set_tenant_context(db, tenant_id)
        customer = (
            await db.execute(
                select(Customer)
                .where(
                    Customer.tenant_id == tenant_id,
                    Customer.id == customer_id,
                    Customer.deleted_at.is_(None),
                )
                .options(
                    selectinload(Customer.contacts),
                    selectinload(Customer.portal_accounts).selectinload(
                        CustomerPortalAccount.invitations
                    ),
                )
            )
        ).scalar_one_or_none()
        if not customer:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        # Resolve suggested email/contact name from decrypted customer or primary contact
        suggested_email = CustomerCrypto.decrypt_field(customer.encrypted_email)
        suggested_contact_name = customer.name
        if not suggested_email and customer.contacts:
            primary_contacts = [c for c in customer.contacts if c.is_active]
            primary_contacts.sort(key=lambda c: (not c.is_primary, not c.is_billing_contact))
            for contact in primary_contacts:
                c_email = CustomerCrypto.decrypt_field(contact.encrypted_email)
                if c_email:
                    suggested_email = c_email
                    suggested_contact_name = contact.name or customer.name
                    break

        accounts: list[CustomerPortalAccountSummary] = []
        for acc in sorted(
            customer.portal_accounts,
            key=lambda a: a.updated_at or a.created_at,
            reverse=True,
        ):
            latest_inv = acc.invitations[0] if acc.invitations else None
            accounts.append(
                CustomerPortalAccountSummary(
                    id=acc.id,
                    customer_id=acc.customer_id,
                    email=acc.email,
                    contact_name=acc.contact_name,
                    status=acc.status,
                    is_active=acc.is_active,
                    activated_at=acc.activated_at,
                    last_login_at=acc.last_login_at,
                    created_at=acc.created_at,
                    updated_at=acc.updated_at,
                    latest_invitation=CustomerPortalInvitationSummary.model_validate(latest_inv)
                    if latest_inv
                    else None,
                )
            )

        if accounts and not suggested_email:
            suggested_email = accounts[0].email
            suggested_contact_name = accounts[0].contact_name

        return CustomerPortalAccessStateResponse(
            customer_id=customer.id,
            customer_code=customer.customer_code,
            customer_name=customer.name,
            suggested_email=suggested_email,
            suggested_contact_name=suggested_contact_name,
            accounts=accounts,
        )

    async def send_customer_portal_invite(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        customer_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: CustomerPortalInviteRequest,
        client_ip: str | None = None,
    ) -> CustomerPortalInviteResponse:
        """Creates/updates customer portal login shell and emails single-use setup link."""
        await set_tenant_context(db, tenant_id)
        canonical_email = normalize_email(payload.email)

        customer = (
            await db.execute(
                select(Customer).where(
                    Customer.tenant_id == tenant_id,
                    Customer.id == customer_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not customer:
            raise NotFoundError(f"Customer '{customer_id}' not found.")
        if not customer.is_active or customer.status != "ACTIVE":
            raise BadRequestError(
                f"Cannot send login invite while customer account is '{customer.status}'."
            )

        # Prevent same email from crossing two different customer orgs in the same lab tenant
        existing_account = (
            await db.execute(
                select(CustomerPortalAccount).where(
                    CustomerPortalAccount.tenant_id == tenant_id,
                    CustomerPortalAccount.normalized_email == canonical_email,
                )
            )
        ).scalar_one_or_none()

        if existing_account and existing_account.customer_id != customer_id:
            raise ConflictError(
                f"Email '{payload.email}' is already registered to another customer in this laboratory."
            )

        contact_name = (
            payload.contact_name.strip()
            if payload.contact_name and payload.contact_name.strip()
            else customer.name
        )

        if not existing_account:
            account = CustomerPortalAccount(
                tenant_id=tenant_id,
                laboratory_id=laboratory_id,
                customer_id=customer.id,
                email=payload.email.strip(),
                normalized_email=canonical_email,
                contact_name=contact_name,
                password_hash=self.hasher.hash(secrets.token_urlsafe(32)),
                status=CustomerPortalAccountStatus.INVITED.value,
                is_active=False,
                invited_by_user_id=actor_user_id,
            )
            db.add(account)
            await db.flush()
            effective_type = payload.invitation_type
        else:
            account = existing_account
            account.email = payload.email.strip()
            account.contact_name = contact_name
            account.invited_by_user_id = actor_user_id
            if account.status == CustomerPortalAccountStatus.ACTIVE.value and account.is_active:
                effective_type = "PASSWORD_RESET"
            else:
                account.status = CustomerPortalAccountStatus.INVITED.value
                account.is_active = False
                effective_type = "ONBOARDING"

        # Supersede any prior PENDING links so only the latest link remains redeemable
        await db.execute(
            update(CustomerPortalInvitation)
            .where(
                CustomerPortalInvitation.portal_account_id == account.id,
                CustomerPortalInvitation.status == "PENDING",
            )
            .values(status="REVOKED")
        )

        # Generate 256-bit cryptographic single-use setup token
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=payload.expires_in_hours)

        invitation = CustomerPortalInvitation(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            customer_id=customer.id,
            portal_account_id=account.id,
            email=payload.email.strip(),
            normalized_email=canonical_email,
            invitation_type=effective_type,
            token_hash=token_hash,
            status="PENDING",
            expires_at=expires_at,
            invited_by_user_id=actor_user_id,
            personal_message=payload.personal_message.strip() if payload.personal_message else None,
        )
        db.add(invitation)
        await db.flush()

        # Append Customer Activity Audit Log
        db.add(
            CustomerActivityLog(
                tenant_id=tenant_id,
                customer_id=customer.id,
                actor_id=actor_user_id,
                action="PORTAL_INVITE_SENT",
                details={
                    "invitation_id": str(invitation.id),
                    "portal_account_id": str(account.id),
                    "email": account.email,
                    "invitation_type": effective_type,
                    "expires_at": expires_at.isoformat(),
                },
                ip_address=client_ip,
            )
        )

        lab = (
            await db.execute(select(Laboratory).where(Laboratory.id == laboratory_id))
        ).scalar_one_or_none()
        lab_name = lab.name if lab else "Imperium Diagnostic Laboratory"

        activation_url = (
            f"{self.settings.lab_portal_url.rstrip('/')}/customer/activate?token={raw_token}"
        )
        expires_str = expires_at.strftime("%Y-%m-%d %H:%M UTC")

        subject, html_body, text_body = self.email_service.render_customer_portal_invitation_email(
            laboratory_name=lab_name,
            customer_name=customer.name,
            customer_code=customer.customer_code,
            contact_name=contact_name,
            activation_url=activation_url,
            expires_at=expires_str,
            invitation_type=effective_type,
            personal_message=invitation.personal_message,
        )

        email_log = EmailLog(
            recipient_email=account.email,
            template_name="customer_portal_invitation",
            subject=subject,
            laboratory_id=laboratory_id,
            tenant_id=tenant_id,
            status=EmailLogStatus.QUEUED.value,
            retry_count=0,
        )
        db.add(email_log)
        await db.commit()

        email_sent = False
        email_error: str | None = None
        try:
            provider_id = self.email_service.send_smtp_email(
                recipient_email=account.email,
                subject=subject,
                html_content=html_body,
                text_content=text_body,
            )
            await self.email_service.mark_email_sent(db, email_log.id, provider_id)
            email_sent = True
        except Exception as exc:  # noqa: BLE001
            email_error = str(exc)[:300]
            logger.warning(
                "SMTP dispatch failed for customer portal invitation %s: %s",
                invitation.id,
                email_error,
            )
            try:
                await self.email_service.mark_email_failed(db, email_log.id, email_error)
            except Exception:  # noqa: S110
                pass

        logger.info(
            "Issued customer portal invitation %s for customer %s (email_sent=%s)",
            invitation.id,
            customer.id,
            email_sent,
        )

        return CustomerPortalInviteResponse(
            invitation_id=invitation.id,
            portal_account_id=account.id,
            customer_id=customer.id,
            email=account.email,
            contact_name=account.contact_name,
            invitation_type=effective_type,
            status=invitation.status,
            expires_at=expires_at,
            activation_url=activation_url,
            email_sent=email_sent,
            email_error=email_error,
        )

    @classmethod
    async def update_portal_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        target_status: str,
        reason: str | None = None,
        client_ip: str | None = None,
    ) -> CustomerPortalAccessStateResponse:
        """Suspends, revokes, or reactivates customer portal login accounts."""
        await set_tenant_context(db, tenant_id)
        accounts = (
            (
                await db.execute(
                    select(CustomerPortalAccount).where(
                        CustomerPortalAccount.tenant_id == tenant_id,
                        CustomerPortalAccount.customer_id == customer_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        if not accounts:
            raise NotFoundError("No portal login account found for this customer.")

        for acc in accounts:
            if target_status == CustomerPortalAccountStatus.ACTIVE.value:
                if not acc.activated_at:
                    raise BadRequestError(
                        "Cannot activate portal access before customer completes password setup. Resend invite instead."
                    )
                acc.status = CustomerPortalAccountStatus.ACTIVE.value
                acc.is_active = True
            else:
                acc.status = target_status
                acc.is_active = False
                # Revoke all refresh sessions and pending links on suspend/revoke
                await db.execute(
                    update(CustomerPortalSession)
                    .where(CustomerPortalSession.portal_account_id == acc.id)
                    .values(is_revoked=True)
                )
                if target_status == CustomerPortalAccountStatus.REVOKED.value:
                    await db.execute(
                        update(CustomerPortalInvitation)
                        .where(
                            CustomerPortalInvitation.portal_account_id == acc.id,
                            CustomerPortalInvitation.status == "PENDING",
                        )
                        .values(status="REVOKED")
                    )

        db.add(
            CustomerActivityLog(
                tenant_id=tenant_id,
                customer_id=customer_id,
                actor_id=actor_user_id,
                action=f"PORTAL_{target_status}",
                details={"reason": reason or ""},
                ip_address=client_ip,
            )
        )
        await db.commit()
        return await cls.get_customer_portal_access(db, tenant_id, customer_id)

    # =========================================================================
    # 2. Public Onboarding & Single-Use Password Creation
    # =========================================================================
    @staticmethod
    async def inspect_invitation(db: AsyncSession, token: str) -> InspectCustomerInviteResponse:
        """Publicly inspects a customer setup link without exposing secrets."""
        await set_super_admin_context(db, True)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

        try:
            inv = (
                await db.execute(
                    select(CustomerPortalInvitation).where(
                        CustomerPortalInvitation.token_hash == token_hash
                    )
                )
            ).scalar_one_or_none()
            if not inv:
                raise NotFoundError("Invalid or expired customer setup link.")

            if inv.status != "PENDING":
                raise ConflictError(f"This setup link has already been {inv.status.lower()}.")

            now = datetime.now(UTC)
            if inv.expires_at < now:
                inv.status = "EXPIRED"
                await db.commit()
                raise BadRequestError(
                    "This setup link has expired. Please request a new link from your laboratory."
                )

            customer = (
                await db.execute(select(Customer).where(Customer.id == inv.customer_id))
            ).scalar_one_or_none()
            account = (
                await db.execute(
                    select(CustomerPortalAccount).where(
                        CustomerPortalAccount.id == inv.portal_account_id
                    )
                )
            ).scalar_one_or_none()
            lab = (
                await db.execute(select(Laboratory).where(Laboratory.id == inv.laboratory_id))
            ).scalar_one_or_none()

            return InspectCustomerInviteResponse(
                invitation_id=inv.id,
                email=inv.email,
                contact_name=account.contact_name
                if account
                else (customer.name if customer else "Client"),
                customer_name=customer.name if customer else "Customer Organization",
                customer_code=customer.customer_code if customer else "",
                laboratory_name=lab.name if lab else "Imperium Diagnostic Laboratory",
                invitation_type=inv.invitation_type,
                personal_message=inv.personal_message,
                expires_at=inv.expires_at,
            )
        finally:
            await reset_super_admin_context(db)

    async def accept_invitation(
        self,
        db: AsyncSession,
        payload: AcceptCustomerInviteRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerTokenResponse:
        """Atomically redeems single-use link, sets Argon2id password, and returns customer JWT."""
        await set_super_admin_context(db, True)
        token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()

        try:
            inv = (
                await db.execute(
                    select(CustomerPortalInvitation)
                    .where(CustomerPortalInvitation.token_hash == token_hash)
                    .with_for_update()
                )
            ).scalar_one_or_none()

            if not inv:
                raise NotFoundError("Invalid or expired customer setup link.")
            if inv.status != "PENDING":
                raise ConflictError(f"This setup link has already been {inv.status.lower()}.")

            now = datetime.now(UTC)
            if inv.expires_at < now:
                inv.status = "EXPIRED"
                await db.commit()
                raise BadRequestError("This setup link has expired. Please request a new link.")

            val_res = validate_password_strength(payload.password)
            if not val_res.is_valid:
                raise BadRequestError(
                    f"Password does not meet security policy: {'; '.join(val_res.errors)}"
                )

            account = (
                await db.execute(
                    select(CustomerPortalAccount).where(
                        CustomerPortalAccount.id == inv.portal_account_id
                    )
                )
            ).scalar_one_or_none()
            customer = (
                await db.execute(select(Customer).where(Customer.id == inv.customer_id))
            ).scalar_one_or_none()
            lab = (
                await db.execute(select(Laboratory).where(Laboratory.id == inv.laboratory_id))
            ).scalar_one_or_none()

            if not account or not customer or not lab:
                raise NotFoundError("Associated customer or laboratory record not found.")

            if not customer.is_active or customer.deleted_at is not None:
                raise ForbiddenError(
                    "Customer account is inactive; portal login cannot be activated."
                )

            # Hash password with Argon2id and activate account
            account.password_hash = self.hasher.hash(payload.password)
            if payload.contact_name and payload.contact_name.strip():
                account.contact_name = payload.contact_name.strip()
            account.status = CustomerPortalAccountStatus.ACTIVE.value
            account.is_active = True
            account.activated_at = account.activated_at or now
            account.last_login_at = now

            inv.status = "ACCEPTED"
            inv.accepted_at = now

            # On password reset, revoke any prior active sessions
            if inv.invitation_type == "PASSWORD_RESET":
                await db.execute(
                    update(CustomerPortalSession)
                    .where(CustomerPortalSession.portal_account_id == account.id)
                    .values(is_revoked=True)
                )

            db.add(
                CustomerActivityLog(
                    tenant_id=account.tenant_id,
                    customer_id=customer.id,
                    actor_id=None,
                    action="PORTAL_ACTIVATED",
                    details={
                        "portal_account_id": str(account.id),
                        "email": account.email,
                        "invitation_type": inv.invitation_type,
                    },
                    ip_address=client_ip,
                )
            )

            token_resp = await self._create_session_and_tokens(
                db=db,
                account=account,
                customer=customer,
                laboratory=lab,
                client_ip=client_ip,
                user_agent=user_agent,
            )
            await db.commit()
            return token_resp
        finally:
            await reset_super_admin_context(db)

    # =========================================================================
    # 3. Customer Portal Authentication (Login, Refresh, Logout)
    # =========================================================================
    async def login(
        self,
        db: AsyncSession,
        email: str,
        password: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerTokenResponse:
        """Authenticates a customer portal account with timing-safe Argon2id verification."""
        canonical_email = normalize_email(email)
        await set_super_admin_context(db, True)

        try:
            accounts = (
                (
                    await db.execute(
                        select(CustomerPortalAccount)
                        .where(CustomerPortalAccount.normalized_email == canonical_email)
                        .order_by(CustomerPortalAccount.updated_at.desc())
                    )
                )
                .scalars()
                .all()
            )
            if not accounts:
                PasswordService.dummy_verify()
                raise UnauthorizedError("Invalid email or password.")

            matched_account: CustomerPortalAccount | None = None
            for candidate in accounts:
                if self.hasher.verify(password, candidate.password_hash):
                    matched_account = candidate
                    break

            if not matched_account:
                raise UnauthorizedError("Invalid email or password.")

            if (
                not matched_account.is_active
                or matched_account.status != CustomerPortalAccountStatus.ACTIVE.value
            ):
                if matched_account.status == CustomerPortalAccountStatus.INVITED.value:
                    raise ForbiddenError(
                        "Please click the setup link sent to your email to create your password first."
                    )
                raise ForbiddenError(
                    f"Customer Portal access is currently {matched_account.status.lower()}."
                )

            customer = (
                await db.execute(select(Customer).where(Customer.id == matched_account.customer_id))
            ).scalar_one_or_none()
            lab = (
                await db.execute(
                    select(Laboratory).where(Laboratory.id == matched_account.laboratory_id)
                )
            ).scalar_one_or_none()

            if not customer or not customer.is_active or customer.deleted_at is not None:
                raise ForbiddenError("Your customer account has been deactivated.")
            if not lab or lab.status == LaboratoryStatus.SUSPENDED.value:
                raise ForbiddenError("This laboratory facility is currently unavailable.")

            matched_account.last_login_at = datetime.now(UTC)
            token_resp = await self._create_session_and_tokens(
                db=db,
                account=matched_account,
                customer=customer,
                laboratory=lab,
                client_ip=client_ip,
                user_agent=user_agent,
            )
            await db.commit()
            return token_resp
        finally:
            await reset_super_admin_context(db)

    async def refresh_token(
        self,
        db: AsyncSession,
        refresh_token: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> CustomerTokenResponse:
        """Rotates opaque customer portal refresh token."""
        token_hash = JwtService.hash_refresh_token(refresh_token)
        await set_super_admin_context(db, True)
        try:
            session = (
                await db.execute(
                    select(CustomerPortalSession)
                    .where(CustomerPortalSession.refresh_token_hash == token_hash)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if not session or session.is_revoked:
                raise UnauthorizedError("Invalid or revoked refresh session.")

            now = datetime.now(UTC)
            if session.expires_at < now:
                session.is_revoked = True
                await db.commit()
                raise UnauthorizedError("Refresh session has expired. Please sign in again.")

            account = (
                await db.execute(
                    select(CustomerPortalAccount).where(
                        CustomerPortalAccount.id == session.portal_account_id
                    )
                )
            ).scalar_one_or_none()
            if (
                not account
                or not account.is_active
                or account.status != CustomerPortalAccountStatus.ACTIVE.value
            ):
                session.is_revoked = True
                await db.commit()
                raise ForbiddenError("Customer Portal account is not active.")

            customer = (
                await db.execute(select(Customer).where(Customer.id == account.customer_id))
            ).scalar_one_or_none()
            lab = (
                await db.execute(select(Laboratory).where(Laboratory.id == account.laboratory_id))
            ).scalar_one_or_none()
            if not customer or not lab:
                raise UnauthorizedError("Associated customer or laboratory missing.")

            new_raw_refresh = JwtService.generate_refresh_token()
            session.refresh_token_hash = JwtService.hash_refresh_token(new_raw_refresh)
            session.last_used_at = now
            session.client_ip = client_ip
            session.user_agent = user_agent[:500] if user_agent else session.user_agent

            access_token = self.jwt_service.create_access_token(
                subject=str(account.id),
                audience=AUDIENCE_CUSTOMER,
                session_id=session.id,
                role="CUSTOMER",
                user_type="CUSTOMER_USER",
                tenant_id=account.tenant_id,
                laboratory_id=lab.id,
                additional_claims={"cid": str(customer.id)},
            )
            await db.commit()

            return CustomerTokenResponse(
                portal="customer",
                access_token=access_token,
                refresh_token=new_raw_refresh,
                expires_in=self.settings.access_token_expire_minutes * 60,
                user=self._build_user_identity(account, customer, lab),
            )
        finally:
            await reset_super_admin_context(db)

    @staticmethod
    async def logout(
        db: AsyncSession,
        session_id: uuid.UUID | None = None,
        refresh_token: str | None = None,
    ) -> None:
        """Revokes customer portal refresh session(s)."""
        await set_super_admin_context(db, True)
        try:
            if session_id:
                await db.execute(
                    update(CustomerPortalSession)
                    .where(CustomerPortalSession.id == session_id)
                    .values(is_revoked=True)
                )
            elif refresh_token:
                token_hash = JwtService.hash_refresh_token(refresh_token)
                await db.execute(
                    update(CustomerPortalSession)
                    .where(CustomerPortalSession.refresh_token_hash == token_hash)
                    .values(is_revoked=True)
                )
            await db.commit()
        finally:
            await reset_super_admin_context(db)

    # =========================================================================
    # 4. Customer Portal Client Workspace Overview (Tenant + Customer RLS)
    # =========================================================================
    @classmethod
    async def get_customer_overview(
        cls,
        db: AsyncSession,
        ctx: CustomerAuthenticatedContext,
    ) -> CustomerPortalOverviewResponse:
        """Returns real consignment, sample, and test progress strictly for the authenticated customer."""
        await set_tenant_context(db, ctx.tenant_id)

        entries = (
            (
                await db.execute(
                    select(InwardEntry)
                    .where(
                        InwardEntry.tenant_id == ctx.tenant_id,
                        InwardEntry.customer_id == ctx.customer_id,
                        InwardEntry.deleted_at.is_(None),
                    )
                    .options(
                        selectinload(InwardEntry.items)
                        .selectinload(InwardItem.samples)
                        .selectinload(Sample.requested_tests)
                    )
                    .order_by(InwardEntry.received_date.desc())
                    .limit(25)
                )
            )
            .scalars()
            .all()
        )

        entry_ids = [e.id for e in entries]
        test_records_by_inward: dict[uuid.UUID, list[tuple[TestRecord, str, str]]] = {}
        enabled_test_names: dict[uuid.UUID, str] = {}

        if entry_ids:
            # Resolve enabled test names
            lab_test_ids: set[uuid.UUID] = set()
            for e in entries:
                for it in e.items:
                    for smp in it.samples:
                        for rt in smp.requested_tests:
                            lab_test_ids.add(rt.lab_test_id)

            tr_rows = (
                await db.execute(
                    select(TestRecord, Sample.sample_number)
                    .join(TestRequestItem, TestRequestItem.id == TestRecord.test_request_item_id)
                    .join(Sample, Sample.id == TestRequestItem.sample_id)
                    .where(
                        TestRecord.tenant_id == ctx.tenant_id,
                        TestRecord.inward_entry_id.in_(entry_ids),
                    )
                )
            ).all()
            for tr, _ in tr_rows:
                lab_test_ids.add(tr.lab_test_id)

            if lab_test_ids:
                lt_rows = (
                    (
                        await db.execute(
                            select(LaboratoryEnabledTest)
                            .where(LaboratoryEnabledTest.id.in_(lab_test_ids))
                            .options(selectinload(LaboratoryEnabledTest.master_test))
                        )
                    )
                    .scalars()
                    .all()
                )
                for lt in lt_rows:
                    enabled_test_names[lt.id] = (
                        lt.master_test.name if lt.master_test else "Laboratory Test"
                    )

            for tr, smp_num in tr_rows:
                test_records_by_inward.setdefault(tr.inward_entry_id, []).append(
                    (
                        tr,
                        enabled_test_names.get(tr.lab_test_id, "Laboratory Test"),
                        smp_num,
                    )
                )

        consignments: list[CustomerConsignmentSummary] = []
        total_samples = 0
        tests_in_progress = 0
        tests_completed = 0

        for e in entries:
            total_samples += e.total_samples_count or 0
            materials = (
                ", ".join(it.sample_name for it in e.items if it.sample_name) or "Material Sample"
            )
            test_items: list[CustomerConsignmentTestItem] = []

            if e.id in test_records_by_inward:
                for tr, t_name, smp_num in test_records_by_inward[e.id]:
                    if tr.status in ("COMPLETED", "APPROVED", "REPORT_PUBLISHED"):
                        tests_completed += 1
                    elif tr.status != "CANCELLED":
                        tests_in_progress += 1
                    test_items.append(
                        CustomerConsignmentTestItem(
                            test_record_id=tr.id,
                            test_id_number=tr.test_id_number,
                            test_name=t_name,
                            sample_number=smp_num,
                            status=tr.status,
                        )
                    )
            else:
                for it in e.items:
                    for smp in it.samples:
                        for rt in smp.requested_tests:
                            if rt.status == "COMPLETED":
                                tests_completed += 1
                            elif rt.status != "CANCELLED":
                                tests_in_progress += 1
                            test_items.append(
                                CustomerConsignmentTestItem(
                                    test_record_id=None,
                                    test_id_number=None,
                                    test_name=enabled_test_names.get(
                                        rt.lab_test_id, "Laboratory Test"
                                    ),
                                    sample_number=smp.sample_number,
                                    status=rt.status,
                                )
                            )

            consignments.append(
                CustomerConsignmentSummary(
                    inward_id=e.id,
                    inward_number=e.inward_number,
                    received_date=e.received_date,
                    status=e.status,
                    delivery_mode=e.delivery_mode,
                    customer_ref_number=e.customer_ref_number,
                    total_items_count=e.total_items_count,
                    total_samples_count=e.total_samples_count,
                    materials_summary=materials,
                    tests=test_items,
                )
            )

        return CustomerPortalOverviewResponse(
            user=cls._build_user_identity(ctx.account, ctx.customer, ctx.laboratory),
            metrics=CustomerPortalMetrics(
                total_consignments=len(consignments),
                total_samples=total_samples,
                tests_in_progress=tests_in_progress,
                tests_completed=tests_completed,
            ),
            consignments=consignments,
        )
